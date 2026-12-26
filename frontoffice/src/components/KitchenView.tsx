'use client';

import { AlertOctagon, Bell, BellOff, CheckCheck, ChefHat, Utensils } from 'lucide-react';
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
const LOOKS: Record<string, { label: string; badge: string; stripe: string; border: string }> = {
  queued: { label: 'Queued', badge: 'bg-orange-100 text-orange-900', stripe: 'bg-orange-500', border: 'border-orange-300' },
  preparing: { label: 'Preparing', badge: 'bg-amber-100 text-amber-900', stripe: 'pos-stripe-preparing', border: 'border-amber-300' },
  ready: { label: 'Ready', badge: 'bg-emerald-100 text-emerald-900', stripe: 'bg-emerald-600', border: 'border-emerald-400' },
  handed_over: { label: 'Served', badge: 'bg-zinc-100 text-zinc-700', stripe: 'bg-zinc-300', border: 'border-zinc-200' },
  cancelled: { label: 'Cancelled', badge: 'bg-red-50 text-red-700', stripe: 'bg-red-400', border: 'border-red-200' },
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
  const { board, act } = useApp();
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
      list.reverse(); // the oldest ticket first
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
    <main className="max-w-[1600px] mx-auto px-3 sm:px-6 py-4 sm:py-5 space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <Choice
          label={t('Tickets')}
          value={tab}
          onChange={setTab}
          options={[
            { value: 'active', label: t('In progress') },
            { value: 'done', label: t('Finished') },
          ]}
        />
        {board.stations.length > 1 && (
          <Choice
            label={t('Station')}
            value={station}
            onChange={setStation}
            options={[{ value: 'all', label: t('All stations') }, ...board.stations.map((s) => ({ value: s.id, label: pick(s.name, s.name_km) }))]}
          />
        )}
        <button
          type="button"
          aria-pressed={sound}
          title={t(sound ? 'Sound on' : 'Sound off')}
          aria-label={t(sound ? 'Sound on' : 'Sound off')}
          className={`${iconButton} ml-auto`}
          onClick={() => {
            const next = !sound;
            setSound(next);
            soundRef.current = next;
            writeStore('cfms_fo_sound', next ? 'on' : 'off');
            if (next) chime();
          }}
        >
          {sound ? <Bell className="w-4 h-4" /> : <BellOff className="w-4 h-4 text-red-700" />}
        </button>
      </div>

      {tab === 'active' && (
        <div className="flex gap-1.5 overflow-x-auto no-scrollbar" role="group" aria-label={t('Stage')}>
          {['all', 'queued', 'preparing', 'ready'].map((s) => (
            <button
              key={s}
              type="button"
              aria-pressed={s === stage}
              onClick={() => setStage(s)}
              className={`min-h-[42px] px-3.5 rounded-xl border text-sm font-medium whitespace-nowrap inline-flex items-center gap-2 ${
                s === stage ? 'bg-brand-900 text-white border-brand-900' : 'bg-white text-zinc-700 border-zinc-200 hover:border-zinc-400'
              }`}
            >
              {t(s === 'all' ? 'All' : LOOKS[s].label)}
              <span className={`text-xs tabular-nums ${s === stage ? 'text-white/80' : 'text-zinc-500'}`}>{s === 'all' ? atStation.length : count(s)}</span>
            </button>
          ))}
        </div>
      )}

      {toMake.size > 0 && (
        <section aria-label={t('Still to make')} className="bg-white border border-zinc-200 rounded-2xl px-4 py-3 shadow-2xs flex items-center gap-2 flex-wrap text-sm">
          <span className="text-xs font-semibold text-zinc-500 mr-1">{t('Still to make')}</span>
          {[...toMake]
            .sort((a, b) => b[1] - a[1])
            .map(([name, n]) => (
              <span key={name} className="px-2.5 py-1 rounded-lg bg-zinc-100">
                <span className="font-mono font-bold text-brand-900 tabular-nums mr-1">{quantityText(n)}×</span>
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
        <div className="grid md:grid-cols-2 xl:grid-cols-3 gap-4 items-start">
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
  const look = LOOKS[stageOf(ticket)] ?? LOOKS.queued;
  const order = board.orders.find((o) => o.id === ticket.order_id);
  const name = orderName({ table_label: order?.table_label, pickup_no: ticket.pickup_no, doc_no: ticket.order_no });
  const open = ['queued', 'acknowledged', 'preparing'].includes(ticket.status);
  const mustRead = open && ticket.requires_note_ack && !ticket.acknowledged_at;
  const canServe = ticket.status === 'ready' && order && order.status === 'submitted' && readyToServe(order) && can('ORD', 'execute') && can('ORD', 'create');
  const busy = is(ticket.id);

  const itemTap = (item: TicketItem) =>
    run(ticket.id, item.id, () => work(() => post(`/ticket-items/${item.id}/${item.state_code === 'queued' ? 'start' : 'finish'}`)));

  return (
    <article className={`relative overflow-hidden bg-white border rounded-2xl shadow-2xs ${ticket.prep_late ? 'border-red-500 ring-1 ring-red-500/40' : look.border} ${busy ? 'pos-card-working' : ''}`}>
      <span aria-hidden="true" className={`absolute inset-x-0 top-0 h-1.5 ${ticket.prep_late ? 'bg-red-600' : look.stripe}`} />
      <div className={`px-4 pt-5 pb-3 border-b border-zinc-200 flex items-start justify-between gap-3 ${ticket.prep_late ? 'bg-red-50' : ''}`}>
        <div className="min-w-0">
          <h3 className="font-mono text-xl font-bold">{name}</h3>
          <p className="text-xs text-zinc-600">
            {pick(ticket.station_name, board.stations.find((s) => s.id === ticket.station_id)?.name_km)} ·{' '}
            <span className="font-mono">{ticket.doc_no.split('-').at(-1)}</span>
          </p>
        </div>
        <div className="text-right shrink-0">
          <span className={`inline-block px-2 py-1 rounded-lg text-[11px] font-semibold ${look.badge}`}>{t(look.label)}</span>
          <p className={`mt-1 text-sm font-bold tabular-nums ${ticket.prep_late ? 'text-red-700' : 'text-zinc-700'}`}>
            {open ? since(ticket.sent_at, now) : `${Math.floor(ticket.total_elapsed_seconds / 60)}m`}
            {ticket.prep_late && <span className="ml-1 text-[11px]">{t('Late')}</span>}
          </p>
        </div>
      </div>

      <ul className="px-4 py-2 divide-y divide-zinc-100">
        {ticket.items.map((item) => {
          const d = item.item_display;
          const gone = item.state_code === 'cancelled' || item.state_code === 'disposed';
          const tappable = canCook && open && !mustRead && (item.state_code === 'queued' || item.state_code === 'preparing');
          return (
            <li key={item.id} className="py-1">
              <button
                type="button"
                disabled={!tappable || busy}
                onClick={() => void itemTap(item)}
                title={tappable ? t(item.state_code === 'queued' ? 'Tap to start' : 'Tap when ready') : undefined}
                className={`w-full min-h-[44px] py-1.5 px-2 -mx-2 rounded-lg text-left flex items-start justify-between gap-3 disabled:cursor-default ${tappable ? 'hover:bg-zinc-50' : ''} ${
                  item.state_code === 'ready' && open ? 'bg-emerald-50' : ''
                }`}
              >
                <span className={`min-w-0 text-sm ${gone ? 'line-through text-zinc-500' : ''}`}>
                  <span className="font-semibold">
                    <span className="font-mono text-brand-900 mr-1.5">{quantityText(item.quantity)}×</span>
                    {pick(d.label_en, d.label_km)} <span className="font-normal text-xs text-zinc-500">{d.size_code}</span>
                  </span>
                  {(d.options?.length ?? 0) > 0 && <span className="block text-xs font-medium text-amber-900">{d.options!.map((o) => pick(o.label_en, o.label_km)).join(', ')}</span>}
                  {d.dietary_flagged ? (
                    <span className="mt-1 inline-flex items-center gap-1.5 px-2 py-0.5 rounded bg-red-600 text-white text-xs font-bold">
                      <AlertOctagon className="w-3.5 h-3.5 shrink-0" /> {t('Allergy')}
                      {d.note ? `: ${d.note}` : ''}
                    </span>
                  ) : (
                    d.note && <span className="block text-xs text-amber-800">{d.note}</span>
                  )}
                  {d.amended && open && <span className="mt-1 block w-fit px-1.5 rounded bg-sky-600 text-white text-[11px] font-bold">{t('Changed')}</span>}
                  {item.is_remake && <span className="mt-1 block w-fit px-1.5 rounded bg-violet-600 text-white text-[11px] font-bold">{t('Make again')}</span>}
                </span>
                <span className="text-xs text-zinc-500 whitespace-nowrap pt-0.5 inline-flex items-center gap-1">
                  {is(ticket.id, item.id) && <Spinner className="w-3 h-3" />}
                  {t(gone ? 'Cancelled' : LOOKS[item.state_code]?.label ?? item.state_code)}
                </span>
              </button>
            </li>
          );
        })}
      </ul>

      {((canCook && open) || canServe) && (
        <div className="px-4 py-3 border-t border-zinc-200 bg-zinc-50 flex gap-2">
          {canCook && mustRead && (
            <Button className="flex-1 !bg-red-700 hover:!bg-red-800" busy={busy} onClick={() => void run(ticket.id, 'read', () => work(() => post(`/tickets/${ticket.id}/acknowledge`)))}>
              <AlertOctagon className="w-4 h-4" /> {t('I have read the note')}
            </Button>
          )}
          {canCook && open && !mustRead && (
            <>
              {ticket.items.some((i) => i.state_code === 'queued') && (
                <Button tone="outline" className="flex-1" disabled={busy} busy={is(ticket.id, 'start')} onClick={() => void run(ticket.id, 'start', () => work(() => post('/tickets/start', { ticket_id: ticket.id })))}>
                  <ChefHat className="w-4 h-4" /> {t('Start')}
                </Button>
              )}
              <Button
                className="flex-1"
                disabled={busy}
                busy={is(ticket.id, 'ready')}
                onClick={() => void run(ticket.id, 'ready', () => work(() => post(`/tickets/${ticket.id}/ready`), t('{order} is ready', { order: name })))}
              >
                <Bell className="w-4 h-4" /> {t('Ready')}
              </Button>
            </>
          )}
          {canServe && (
            <Button className="flex-1" busy={busy} onClick={() => void run(ticket.id, 'serve', () => work(() => handOver(order), t('{order} handed over', { order: name })))}>
              <CheckCheck className="w-4 h-4" /> {t(order.channel === 'dine_in' ? 'Served' : 'Hand over')}
            </Button>
          )}
        </div>
      )}
    </article>
  );
}
