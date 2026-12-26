#!/bin/sh
# Backups of the database and of the stored pictures and documents.
#   run      keep making backups (the pg_backup container does this)
#   now      make one backup right away
#   test     practise a restore right away
#   health   exit 0 while backups are fresh
#   list     show what can be restored
#   restore <file>   replace the database and add the stored files back (ops/restore.ps1 calls it)
#   undo     go back to the database from before the last restore
set -u
export LC_ALL=C PGCONNECT_TIMEOUT=10
B=${BACKUP_DIR:-/backups}; COPY=${COPY_DIR:-/copy}; DATA=${DATA_DIR:-/data}
EVERY=${BACKUP_EVERY_MINUTES:-10}; DAYS=${BACKUP_RETENTION_DAYS:-14}
DB=$PGDATABASE; S=$B/.state
RECENT=12; HOURLY=24
KEEP=""  # set: clear nothing away
umask 077
mkdir -p "$S"

say() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*"; }
put() { printf '%s' "$2" > "$S/$1.tmp" && mv "$S/$1.tmp" "$S/$1"; }
get() { cat "$S/$1" 2>/dev/null; }
utc() { date -u '+%Y-%m-%dT%H:%M:%SZ'; }
sql() { PGOPTIONS='-c client_min_messages=warning' psql -X -At -v ON_ERROR_STOP=1 "$@"; }
adm() { sql -d postgres "$@"; }

# What the back office shows and warns about. Every value here is written by this script, so it needs no escaping.
write_status() {
  {
    printf '{"started_at":"%s","last_ok_at":"%s","last_file":"%s","error":"%s",' "$(get started_at)" "$(get last_ok_at)" "$(get last_file)" "$(get error)"
    printf '"copy_ok_at":"%s","copy_error":"%s",' "$(get copy_ok_at)" "$(get copy_error)"
    printf '"test_ok_at":"%s","test_error":"%s","test_seconds":%s,"test_orders":%s,' "$(get test_ok_at)" "$(get test_error)" "$(get test_seconds | grep . || echo 0)" "$(get test_orders | grep . || echo 0)"
    printf '"every_minutes":%s,"retention_days":%s}\n' "$EVERY" "$DAYS"
  } > "$B/status.json.tmp" && chmod 644 "$B/status.json.tmp" && mv "$B/status.json.tmp" "$B/status.json"
}

# Keeps the newest files, then the last one of each hour, then the last one of each day.
prune() { # folder prefix recent hours days
  ls "$1" | grep -E "^$2_[0-9]{8}_[0-9]{6}\." | sort -r | awk -v r="$3" -v h="$4" -v d="$5" -v p="$2" '
    { t = substr($0, length(p) + 2); day = substr(t, 1, 8); hour = substr(t, 1, 11); keep = NR <= r
      if (!(hour in hs) && nh < h) { hs[hour]; nh++; keep = 1 }
      if (!(day in ds) && nd < d) { ds[day]; nd++; keep = 1 }
      if (!keep) print }' | while read -r old; do rm -f "${1:?}/${old:?}"; done
}

newest() { ls "$1" 2>/dev/null | grep -E "^$2_[0-9]{8}_[0-9]{6}\." | sort | tail -1; }

# Everything that can be restored, also from an earlier database server
every() { find "$B" "$COPY" -maxdepth 2 -type f -name "$1" 2>/dev/null; }

# A new, empty database server must never push out the backups of the one that was lost: they move aside and stay for good.
keep_earlier() { # folder
  id=$(sql -c 'select system_identifier from pg_control_system()') || return 1
  [ "$(cat "$1/.server" 2>/dev/null)" != "$id" ] || return 0
  if [ -n "$(newest "$1" cfms)$(newest "$1" files)" ]; then
    aside="$1/earlier_$(date '+%Y%m%d_%H%M%S')"; mkdir -p "$aside" || return 1
    for g in "$1"/cfms_*.dump "$1"/files_*.tar.gz; do [ ! -f "$g" ] || mv "$g" "$aside/" || return 1; done
    say "another database server made the backups in $1, moved to $aside"
  fi
  { printf '%s' "$id" > "$1/.server"; } 2>/dev/null
}

# A dump counts only when it can be read and holds the tables of the system.
dump_ok() {
  pg_restore -l "$1" > /tmp/toc 2>/dev/null && grep -q 'TABLE DATA public alembic_version ' /tmp/toc && grep -q 'TABLE DATA public orders ' /tmp/toc
}

fail() { say "FAILED: $1"; put error "$1"; write_status; return 1; }

file_dirs() { (cd "$DATA" 2>/dev/null && ls -d "minio/$BUCKET" storage 2>/dev/null); }

copy_newest() {
  [ -d "$COPY" ] || { put copy_error "The backup folder is not connected."; return 1; }
  keep_earlier "$COPY" || { say "FAILED: the backup folder cannot be written"; put copy_error "The copy to the backup folder failed. Check that the disk is connected and has free space."; return 1; }
  for p in cfms files; do
    f=$(newest "$B" $p); [ -n "$f" ] || continue
    [ -f "$COPY/$f" ] && [ "$(stat -c %s "$COPY/$f")" = "$(stat -c %s "$B/$f")" ] && continue
    if cp "$B/$f" "$COPY/$f.part" && cmp -s "$B/$f" "$COPY/$f.part" && mv "$COPY/$f.part" "$COPY/$f"; then :; else
      rm -f "${COPY:?}/${f:?}.part"; say "FAILED: copy of $f"; put copy_error "The copy to the backup folder failed. Check that the disk is connected and has free space."; return 1
    fi
  done
  [ -n "$KEEP" ] || { prune "$COPY" cfms 3 6 "$DAYS"; prune "$COPY" files 2 0 7; }
  put copy_ok_at "$(utc)"; put copy_error ""
}

backup_once() { # force?
  ready=$(sql -c "select to_regclass('public.alembic_version') is not null and to_regclass('public.orders') is not null" 2>/dev/null) || { fail "The database does not answer."; return 1; }
  [ "$ready" = t ] || { say "The database has no tables yet, waiting."; return 2; }

  keep_earlier "$B" || { fail "The earlier backups could not be kept apart."; return 1; }

  # Rows written since the last backup; nothing written means nothing new to save
  sig=$(sql -c "select datid, stats_reset, tup_inserted + tup_updated + tup_deleted from pg_stat_database where datname = current_database()")
  last=$(newest "$B" cfms); ts=$(date '+%Y%m%d_%H%M%S')
  if [ "${1:-}" = force ] || [ -z "$last" ] || [ "$sig" != "$(get db_sig)" ]; then
    need=$(( ( $( [ -n "$last" ] && stat -c %s "$B/$last" || echo 0 ) / 1024 ) * 2 + 51200 ))
    [ "$(df -Pk "$B" | awk 'NR==2{print $4}')" -gt "$need" ] || { fail "The disk is almost full."; return 1; }
    pg_dump -Fc -f "$B/new.part" 2> /tmp/dump.err || { cat /tmp/dump.err; rm -f "${B:?}/new.part"; fail "The database could not be saved."; return 1; }
    dump_ok "$B/new.part" || { rm -f "${B:?}/new.part"; fail "The saved file is not complete."; return 1; }
    mv "$B/new.part" "$B/cfms_$ts.dump"; put db_sig "$sig"; put last_file "cfms_$ts.dump"
    say "saved cfms_$ts.dump ($(du -h "$B/cfms_$ts.dump" | cut -f1))"
  fi

  # Pictures and documents, after the database so that every file it names is included
  dirs=$(file_dirs)
  if [ -n "$dirs" ]; then
    # shellcheck disable=SC2086
    fsig=$(cd "$DATA" && find $dirs -type f -exec stat -c '%n %s %Y' {} + | sort | sha256sum | cut -c1-64)
    if [ -z "$(newest "$B" files)" ] || [ "$fsig" != "$(get files_sig)" ]; then
      # shellcheck disable=SC2086
      if tar -C "$DATA" -czf "$B/files.part" $dirs && tar -tzf "$B/files.part" > /dev/null; then
        mv "$B/files.part" "$B/files_$ts.tar.gz"; put files_sig "$fsig"; say "saved files_$ts.tar.gz ($(du -h "$B/files_$ts.tar.gz" | cut -f1))"
      else rm -f "${B:?}/files.part"; fail "The pictures and documents could not be saved."; return 1; fi
    fi
  fi

  [ -n "$KEEP" ] || { prune "$B" cfms $RECENT $HOURLY "$DAYS"; prune "$B" files 2 0 7; }
  put last_ok_at "$(utc)"; put error ""
  copy_newest; write_status
}

# Restores the newest backup into a throwaway server inside this container. It has no network and no application,
# so nothing can reach guests, the kitchen or a payment provider (SEC-30).
restore_test() {
  f=$(newest "$B" cfms); [ -n "$f" ] || return 0
  T=/tmp/restore_test; start=$(date +%s)
  rm -rf /tmp/restore_test; mkdir -p $T/sock; cp "$B/$f" $T/in.dump; chown -R postgres $T
  asp() { su-exec postgres env -u PGPASSWORD PGHOST=$T/sock PGUSER=postgres PGDATABASE=t "$@"; }
  orders=""
  if asp initdb -D $T/data -A trust -U postgres > $T/log 2>&1 \
    && asp pg_ctl -D $T/data -w -l $T/server.log -o "-c listen_addresses= -k $T/sock -c fsync=off -c shared_buffers=64MB" start >> $T/log 2>&1 \
    && asp createdb t >> $T/log 2>&1 \
    && asp pg_restore --no-owner --no-acl --exit-on-error -d t $T/in.dump >> $T/log 2>&1; then
    orders=$(asp psql -X -At -c "select count(*) from orders" 2>> $T/log)
  fi
  files=$(newest "$B" files); [ -z "$files" ] || tar -tzf "$B/$files" > /dev/null 2>&1 || orders=""
  if [ -n "$orders" ]; then
    put test_ok_at "$(utc)"; put test_error ""; put test_seconds $(( $(date +%s) - start )); put test_orders "$orders"; put test_day "$(date +%Y%m%d)"
    say "practice restore of $f worked: $orders orders in $(get test_seconds) s"
  else
    tail -5 $T/log; put test_error "The practice restore failed."; say "FAILED: practice restore of $f"
  fi
  asp pg_ctl -D $T/data -m immediate stop > /dev/null 2>&1; rm -rf /tmp/restore_test
  write_status; [ -n "$orders" ]
}

locked() { exec 9> "$B/.lock"; flock 9; }

case "${1:-run}" in
  run)
    trap 'exit 0' TERM INT
    put started_at "$(utc)"; write_status; say "a backup every $EVERY minutes, kept for $DAYS days"
    while :; do
      begin=$(date +%s); wait_for=$((EVERY * 60))
      ( locked; backup_once ); r=$?
      [ $r -eq 0 ] && [ "$(get test_day)" != "$(date +%Y%m%d)" ] && ( locked; restore_test )
      [ $r -eq 0 ] || wait_for=30
      rest=$((wait_for - $(date +%s) + begin)); [ $rest -gt 5 ] || rest=5
      sleep $rest & wait $!
    done ;;
  now) KEEP=1; locked; backup_once force ;;  # before a restore: the chosen backup may be the oldest one
  test) locked; restore_test ;;
  health) [ -n "$(find "$S/last_ok_at" -mmin -60 2>/dev/null)" ] ;;
  list) every 'cfms_*.dump' | sed 's|.*/||' | grep -E '^cfms_[0-9]{8}_[0-9]{6}\.dump$' | sort -ru ;;
  restore)
    f=$(basename "${2:-none}"); src=$(every "$f" | head -1)
    [ -n "$src" ] || { say "There is no backup named '$f'."; exit 1; }
    locked
    dump_ok "$src" || { say "This file is not a complete backup. Nothing was changed."; exit 1; }
    say "reading $f into a new database"
    adm -q -c "drop database if exists ${DB}_restoring" -c "create database ${DB}_restoring" || exit 1
    if ! pg_restore --no-owner --no-acl --exit-on-error -j 2 -d "${DB}_restoring" "$src"; then
      adm -q -c "drop database ${DB}_restoring"; say "The restore failed. Nothing was changed."; exit 1
    fi
    # A sign-in that was ended after this backup must not come back to life
    sql -q -d "${DB}_restoring" -c "update auth_sessions set revoked_at = now() where revoked_at is null" -c analyze || { say "The restore failed. Nothing was changed."; exit 1; }
    adm -c "select pg_terminate_backend(pid) from pg_stat_activity where datname in ('$DB', '${DB}_before_restore')" > /dev/null
    adm -q -c "drop database if exists ${DB}_before_restore" || exit 1
    # Both names change together or not at all
    if ! adm -q -1 -c "alter database $DB rename to ${DB}_before_restore" -c "alter database ${DB}_restoring rename to $DB"; then
      say "The database is still in use. Nothing was changed."; exit 1
    fi
    say "database restored: $(sql -c 'select count(*) from orders') orders"
    # Every archive in turn, oldest first: a picture has its own name for good, so none can replace another. No file is removed.
    for a in $(every 'files_*.tar.gz' | sed 's|.*/||' | sort -u); do
      tar -xzf "$(every "$a" | head -1)" -C "$DATA" || { say "The database is restored, but the pictures and documents in $a are not."; exit 1; }
    done
    say "pictures and documents restored" ;;
  undo)
    locked
    [ "$(adm -c "select count(*) from pg_database where datname = '${DB}_before_restore'")" = 1 ] || { say "There is no earlier database to go back to."; exit 1; }
    adm -c "select pg_terminate_backend(pid) from pg_stat_activity where datname in ('$DB', '${DB}_before_restore')" > /dev/null
    adm -q -1 -c "alter database $DB rename to ${DB}_swap" -c "alter database ${DB}_before_restore rename to $DB" -c "alter database ${DB}_swap rename to ${DB}_before_restore" || { say "Nothing was changed."; exit 1; }
    say "back to the database from before the restore: $(sql -c 'select count(*) from orders') orders" ;;
  *) echo "use: run | now | test | health | list | restore <file> | undo"; exit 2 ;;
esac
