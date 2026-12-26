'use client';

import { AlertOctagon, Ban, Bell, BellOff, CheckCheck, ChefHat, Utensils } from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { handOver } from '../lib/actions';
import { api, post, readStore, writeStore } from '../lib/api';
import { useApp } from '../lib/app';
import { useI18n } from '../lib/i18n';
import { orderName, quantityText, readyToServe, since } from '../lib/orders';
import { useSession } from '../lib/session';
import type { Ticket, TicketItem } from '../lib/types';
import { Spinner, useBusy } from '../lib/useBusy';
import { Button, Choice, Empty, iconButton } from './ui/kit';

const POLL_MS = 5000;
/** Colour of a ticket's head: how far along it is, and how much of its time is used up. */
const HEADS = {
  waiting: 'bg-[#3f3f46] text-white',
  soon: 'bg-yellow-400 text-black',
  late: 'bg-red-600 text-white',
  ready: 'bg-emerald-700 text-white',
  done: 'bg-[#27272a] text-white',
};
/** From this part of the station's target time a ticket turns yellow. */
const SOON = 0.6;
const LABELS: Record<string, { label: string }> = {
  queued: { label: 'Queued' },
  preparing: { label: 'Preparing' },
  ready: { label: 'Ready' },
  handed_over: { label: 'Served' },
  cancelled: { label: 'Cancelled' },
};
/** "Seen" by the station is still waiting to be started. */
const stageOf = (tk: Ticket) => (tk.status === 'acknowledged' ? 'queued' : tk.status);

function chime() {
  try {
    const ctx = new AudioContext();
    [660, 880].forEach((hz, i) => {
      const tone = ctx.createOscillator();
      const volume = ctx.createGain();
      const at = ctx.currentTime + i * 0.18;
      tone.frequency.value = hz;
      volume.gain.setValueAtTime(0.25, at);
      volume.gain.exponentialRampToValueAtTime(0.001, at + 0.35);
      tone.connect(volume).connect(ctx.destination);
      tone.start(at);
      tone.stop(at + 0.36);
    });
    setTimeout(() => void ctx.close(), 1000);
  } catch {
    // No sound on this device
  }
}

export function KitchenView() {
  const { board, act, openSoldOut } = useApp();
  const { t, pick } = useI18n();
  const { can } = useSession();
  const [tab, setTab] = useState<'active' | 'done'>('active');
  const [station, setStation] = useState('all');
  const [stage, setStage] = useState('all');
  const [tickets, setTickets] = useState<Ticket[] | null>(null);
  const [sound, setSound] = useState(true);
  const soundRef = useRef(true);
  const known = useRef<Set<string> | null>(null);
  const asked = useRef(0);

  useEffect(() => {
    const on = readStore('cfms_fo_sound') !== 'off';
    setSound(on);
    soundRef.current = on;
  }, []);

  const load = useCallback(async () => {
    const mine = ++asked.current;
    const status = tab === 'active' ? 'queued,acknowledged,preparing,ready&page_size=200' : 'handed_over,cancelled&page_size=60';
    const list = await api<Ticket[]>(`/tickets?status=${status}`);
    if (mine !== asked.current) return;
    if (tab === 'active') {
      const fresh = list.some((tk) => tk.status === 'queued' && known.current && !known.current.has(tk.id));
      if (fresh && soundRef.current) chime();
      known.current = new Set(list.map((tk) => tk.id));
      // The oldest ticket first; those that only wait for the server come last
      list.reverse().sort((a, b) => Number(a.status === 'ready') - Number(b.status === 'ready'));
    }
    setTickets(list);
  }, [tab]);

  useEffect(() => {
    setTickets(null);
    const tick = () => void load().catch(() => {}); // the red bar at the top already says when the server is away
    tick();
    const timer = setInterval(tick, POLL_MS);
    return () => clearInterval(timer);
  }, [load]);

  const work = async (fn: () => Promise<unknown>, done?: string) => {
    await act(fn, done);
    await load().catch(() => {});
  };

  const atStation = (tickets ?? []).filter((tk) => station === 'all' || tk.station_id === station);
  const shown = atStation.filter((tk) => tab === 'done' || stage === 'all' || stageOf(tk) === stage);
  const count = (s: string) => atStation.filter((tk) => stageOf(tk) === s).length;

  // What the station still has to make, added up over all tickets
  const toMake = new Map<string, number>();
  if (tab === 'active') {
    for (const item of atStation.flatMap((tk) => tk.items)) {
      if (item.state_code !== 'queued' && item.state_code !== 'preparing') continue;
      const name = `${pick(item.item_display.label_en, item.item_display.label_km)} ${item.item_display.size_code ?? ''}`.trim();
      toMake.set(name, (toMake.get(name) ?? 0) + item.quantity);
    }
  }

  return (
    <main className="fo-dark min-h-[calc(100dvh-61px)] px-3 sm:px-4 py-3 space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <div className="flex gap-2 overflow-x-auto no-scrollbar" role="group" aria-label={t('Stage')}>
          {['all', 'queued', 'preparing', 'ready', 'done'].map((s) => {
            const on = s === 'done' ? tab === 'done' : tab === 'active' && s === stage;
            return (
              <button
                key={s}
                type="button"
                aria-pressed={on}
                onClick={() => {
                  setTab(s === 'done' ? 'done' : 'active');
                  if (s !== 'done') setStage(s);
                }}
                className={`min-h-[48px] px-4 rounded-xl text-base font-bold whitespace-nowrap inline-flex items-center gap-2 ${on ? 'bg-zinc-950 text-black' : 'bg-zinc-100 text-zinc-600'}`}
              >
                {t(s === 'all' ? 'In progress' : s === 'done' ? 'Finished' : LABELS[s].label)}
                {tab === 'active' && s !== 'done' && <span className="tabular-nums opacity-70">{s === 'all' ? atStation.length : count(s)}</span>}
              </button>
            );
          })}
        </div>
        {board.stations.length > 1 && (
          <Choice
            label={t('Station')}
            value={station}
            onChange={setStation}
            options={[{ value: 'all', label: t('All stations') }, ...board.stations.map((s) => ({ value: s.id, label: pick(s.name, s.name_km) }))]}
          />
        )}
        {(can('KDS', 'execute') || can('ORD', 'execute')) && (
          <button type="button" onClick={openSoldOut} title={t('Mark sold out items')} aria-label={t('Mark sold out items')} className={`${iconButton} !min-h-[48px] !px-4 ml-auto text-base font-bold`}>
            <Ban className="w-5 h-5 text-red-700" />
            {t('Sold out')}
          </button>
        )}
        <button
          type="button"
          aria-pressed={sound}
          title={t(sound ? 'Sound on' : 'Sound off')}
          aria-label={t(sound ? 'Sound on' : 'Sound off')}
          className={`${iconButton} !min-h-[48px] !min-w-[48px]`}
          onClick={() => {
            const next = !sound;
            setSound(next);
            soundRef.current = next;
            writeStore('cfms_fo_sound', next ? 'on' : 'off');
            if (next) chime();
          }}
        >
          {sound ? <Bell className="w-5 h-5" /> : <BellOff className="w-5 h-5 text-red-700" />}
        </button>
      </div>

      {toMake.size > 0 && (
        <section aria-label={t('Still to make')} className="flex items-center gap-2 overflow-x-auto no-scrollbar text-base whitespace-nowrap">
          <span className="text-sm font-semibold text-zinc-500 mr-1">{t('Still to make')}</span>
          {[...toMake]
            .sort((a, b) => b[1] - a[1])
            .map(([name, n]) => (
              <span key={name} className="px-3 py-1.5 rounded-lg bg-zinc-100">
                <strong className="text-yellow-300 tabular-nums mr-1.5">{quantityText(n)}×</strong>
                {name}
              </span>
            ))}
        </section>
      )}

      {!tickets ? (
        <div className="py-16 flex justify-center">
          <Spinner className="w-6 h-6 text-brand-700" />
        </div>
      ) : shown.length ? (
        <div className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,310px),1fr))] gap-3 items-start">
          {shown.map((tk) => (
            <TicketCard key={tk.id} ticket={tk} canCook={can('KDS', 'execute')} work={work} />
          ))}
        </div>
      ) : (
        <Empty
          icon={<Utensils className="w-6 h-6" />}
          title={t(tab === 'active' ? 'No tickets waiting' : 'No finished tickets yet')}
          text={tab === 'active' ? t('New orders appear here by themselves.') : undefined}
        />
      )}
    </main>
  );
}

function TicketCard({ ticket, canCook, work }: { ticket: Ticket; canCook: boolean; work: (fn: () => Promise<unknown>, done?: string) => Promise<void> }) {
  const { board, now } = useApp();
  const { t, pick } = useI18n();
  const { can } = useSession();
  const { run, is } = useBusy();
  const order = board.orders.find((o) => o.id === ticket.order_id);
  const name = orderName({ table_label: order?.table_label, pickup_no: ticket.pickup_no, doc_no: `#${ticket.order_no?.split('-').at(-1) ?? ''}` });
  const open = ['queued', 'acknowledged', 'preparing'].includes(ticket.status);
  const mustRead = open && ticket.requires_note_ack && !ticket.acknowledged_at;
  const canServe = ticket.status === 'ready' && order && order.status === 'submitted' && readyToServe(order) && can('ORD', 'execute') && can('ORD', 'create');
  const busy = is(ticket.id);

  const itemTap = (item: TicketItem) =>
    run(ticket.id, item.id, () => work(() => post(`/ticket-items/${item.id}/${item.state_code === 'queued' ? 'start' : 'finish'}`)));

  const used = (now - new Date(ticket.sent_at).getTime()) / 1000 / Math.max(1, ticket.target_seconds);
  const head = ticket.status === 'ready' ? 'ready' : !open ? 'done' : used > 1 ? 'late' : used >= SOON ? 'soon' : 'waiting';
  const action = '!min-h-[60px] !text-xl flex-1 !px-3';

  return (
    <article className={`overflow-hidden bg-zinc-50 rounded-xl border border-zinc-200 ${busy ? 'pos-card-working' : ''}`}>
      <div className={`px-4 py-2.5 flex items-center justify-between gap-3 ${HEADS[head]}`}>
        <div className="min-w-0">
          <h3 className="text-3xl font-bold leading-tight">{name}</h3>
          <p className="text-sm font-medium truncate opacity-85">
            {pick(ticket.station_name, board.stations.find((s) => s.id === ticket.station_id)?.name_km)} · {ticket.doc_no.split('-').at(-1)}
          </p>
        </div>
        <div className="text-right shrink-0">
          <p className="text-3xl font-bold leading-tight tabular-nums">{open ? since(ticket.sent_at, now) : `${Math.floor(ticket.total_elapsed_seconds / 60)}m`}</p>
          <p className="text-sm font-bold">{t(head === 'late' ? 'Late' : (LABELS[stageOf(ticket)]?.label ?? ticket.status))}</p>
        </div>
      </div>

      <ul className="px-2 py-1 divide-y divide-zinc-200">
        {ticket.items.map((item) => {
          const d = item.item_display;
          const gone = item.state_code === 'cancelled' || item.state_code === 'disposed';
          const tappable = canCook && open && !mustRead && (item.state_code === 'queued' || item.state_code === 'preparing');
          const ready = item.state_code === 'ready' && open;
          return (
            <li key={item.id}>
              <button
                type="button"
                disabled={!tappable || busy}
                onClick={() => void itemTap(item)}
                title={tappable ? t(item.state_code === 'queued' ? 'Tap to start' : 'Tap when ready') : undefined}
                className={`w-full min-h-[56px] py-2.5 px-2 text-left flex items-start gap-3 disabled:cursor-default ${tappable ? 'hover:bg-zinc-100' : ''} ${ready || gone ? 'opacity-60' : ''}`}
              >
                <span className="text-2xl font-bold leading-tight tabular-nums text-yellow-300 min-w-[2.2rem]">{quantityText(item.quantity)}×</span>
                <span className="flex-1 min-w-0">
                  <span className={`block text-xl font-bold leading-tight ${gone ? 'line-through' : ''}`}>
                    {pick(d.label_en, d.label_km)} <span className="text-base font-medium text-zinc-500">{d.size_code}</span>
                  </span>
                  {(d.options?.length ?? 0) > 0 && <span className="block mt-0.5 text-lg leading-snug font-semibold text-amber-300">{d.options!.map((o) => pick(o.label_en, o.label_km)).join(', ')}</span>}
                  {d.dietary_flagged ? (
                    <span className="mt-1.5 flex items-start gap-2 px-2.5 py-1.5 rounded-lg bg-red-600 text-white text-lg leading-snug font-bold">
                      <AlertOctagon className="w-5 h-5 mt-0.5 shrink-0" />
                      <span>
                        {t('Allergy')}
                        {d.note ? `: ${d.note}` : ''}
                      </span>
                    </span>
                  ) : (
                    d.note && <span className="block mt-0.5 text-lg leading-snug font-semibold text-sky-300">{d.note}</span>
                  )}
                  {d.amended && open && <span className="mt-1 block w-fit px-2 rounded bg-sky-600 text-white text-sm font-bold">{t('Changed')}</span>}
                  {item.is_remake && <span className="mt-1 block w-fit px-2 rounded bg-violet-600 text-white text-sm font-bold">{t('Make again')}</span>}
                </span>
                <span className="shrink-0 pt-1 text-sm font-semibold">
                  {is(ticket.id, item.id) ? (
                    <Spinner className="w-5 h-5" />
                  ) : ready ? (
                    <CheckCheck className="w-6 h-6 text-emerald-400" aria-label={t('Ready')} />
                  ) : item.state_code === 'preparing' ? (
                    <ChefHat className="w-6 h-6 text-amber-300" aria-label={t('Preparing')} />
                  ) : (
                    gone && t('Cancelled')
                  )}
                </span>
              </button>
            </li>
          );
        })}
      </ul>

      {((canCook && open) || canServe) && (
        <div className="p-2 flex gap-2">
          {canCook && mustRead && (
            <Button big className={`${action} !bg-red-600 hover:!bg-red-700 !text-white`} busy={busy} onClick={() => void run(ticket.id, 'read', () => work(() => post(`/tickets/${ticket.id}/acknowledge`)))}>
              <AlertOctagon className="w-6 h-6" /> {t('I have read the note')}
            </Button>
          )}
          {canCook && open && !mustRead && (
            <>
              {ticket.items.some((i) => i.state_code === 'queued') && (
                <Button big tone="outline" className={action} disabled={busy} busy={is(ticket.id, 'start')} onClick={() => void run(ticket.id, 'start', () => work(() => post('/tickets/start', { ticket_id: ticket.id })))}>
                  <ChefHat className="w-6 h-6" /> {t('Start')}
                </Button>
              )}
              <Button
                big
                className={`${action} !bg-emerald-700 hover:!bg-emerald-600`}
                disabled={busy}
                busy={is(ticket.id, 'ready')}
                onClick={() => void run(ticket.id, 'ready', () => work(() => post(`/tickets/${ticket.id}/ready`), t('{order} is ready', { order: name })))}
              >
                <Bell className="w-6 h-6" /> {t('Ready')}
              </Button>
            </>
          )}
          {canServe && (
            <Button big className={action} busy={busy} onClick={() => void run(ticket.id, 'serve', () => work(() => handOver(order), t('{order} handed over', { order: name })))}>
              <CheckCheck className="w-6 h-6" /> {t(order.channel === 'dine_in' ? 'Served' : 'Hand over')}
            </Button>
          )}
        </div>
      )}
    </article>
  );
}
