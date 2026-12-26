'use client';

import { CheckCircle2, Coffee, QrCode, WifiOff } from 'lucide-react';
import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { FullscreenButton } from '../../components/HeaderMenus';
import { api, ApiError, photoUrl, readStore, writeStore } from '../../lib/api';
import { money } from '../../lib/currency';
import { KM } from '../../lib/km';
import { quantityText } from '../../lib/orders';
import { Spinner } from '../../lib/useBusy';

/** The screen that faces the guest. It has no sign-in and shows Khmer and English together. */

const TOKEN = 'cfms_customer_screen_token';
const THANKS_MS = 10_000;
/** Without connection the old order goes away, as it may belong to the guest before. */
const STALE_MS = 15_000;

interface Text {
  label_en: string;
  label_km: string | null;
}

interface ShownOrder {
  id: string;
  table: string | null;
  pickup_no: string | null;
  currency: string;
  lines: (Text & { id: string; size_code: string | null; quantity: number; options: Text[]; amount: number })[];
  subtotal: number;
  discount: number;
  service: number;
  tax: number;
  total: number;
  is_share: boolean;
  bill_total: number;
  balance: number;
  part_paid: boolean;
  paid: boolean;
  method: 'cash' | 'qr' | null;
  change: { amount: number; currency: string } | null;
}

interface Content {
  outlet: { name: string; name_km: string };
  khr_rate: number | null;
  khqr_picture: string | null;
  order: ShownOrder | null;
}

const t = (en: string): Text => ({ label_en: en, label_km: KM[en] ?? null });

/** Khmer first, English beside or below it. */
function Both({ text, stacked, small = 'text-[0.7em]' }: { text: Text; stacked?: boolean; small?: string }) {
  if (!text.label_km || text.label_km === text.label_en) return <>{text.label_en}</>;
  return (
    <>
      <span lang="km">{text.label_km}</span>
      <span lang="en" className={`${small} font-medium opacity-75 ${stacked ? 'block' : 'ml-2'}`}>
        {text.label_en}
      </span>
    </>
  );
}

export default function CustomerPage() {
  const [token, setToken] = useState<string | null | undefined>(undefined);
  const [content, setContent] = useState<Content | null>(null);
  const [offline, setOffline] = useState(false);
  const [thanks, setThanks] = useState<ShownOrder | null>(null);
  const [failed, setFailed] = useState(false);
  const started = useRef(false);

  const connect = useCallback(async (code: string) => {
    const made = await api<{ token: string }>('/customer-screen/connect', { method: 'POST', body: { code }, auth: false });
    writeStore(TOKEN, made.token);
    setContent(null);
    setToken(made.token);
  }, []);

  useEffect(() => {
    if (started.current) return;
    started.current = true;
    // The till opens a window on the same computer with the code in the address
    const code = window.location.hash.slice(1);
    if (!code) return setToken(readStore(TOKEN));
    window.history.replaceState(null, '', window.location.pathname);
    connect(code).catch(() => {
      setFailed(true);
      setToken(readStore(TOKEN));
    });
  }, [connect]);

  useEffect(() => {
    if (!token) return;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    let last: ShownOrder | null = null;
    let answered = Date.now();
    const look = async () => {
      try {
        const next = await api<Content>('/customer-screen', { auth: false, headers: { 'X-Screen-Token': token } });
        if (stopped) return;
        answered = Date.now();
        setOffline(false);
        setContent(next);
        if (next.order) setThanks(null);
        else if (last?.paid) setThanks(last);
        last = next.order;
      } catch (err) {
        if (stopped) return;
        if (err instanceof ApiError && err.status === 401) {
          writeStore(TOKEN, null);
          setToken(null);
          return;
        }
        setOffline(true);
        if (Date.now() - answered > STALE_MS) {
          last = null;
          setContent((c) => c && { ...c, order: null });
        }
      }
      timer = setTimeout(look, 1000);
    };
    void look();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [token]);

  useEffect(() => {
    if (!thanks) return;
    const timer = setTimeout(() => setThanks(null), THANKS_MS);
    return () => clearTimeout(timer);
  }, [thanks]);

  // Browsers allow this only on https and on this computer itself; elsewhere the tablet's own setting must keep it on
  useEffect(() => {
    if (!token) return;
    const stayOn = () => {
      if (!document.hidden) void navigator.wakeLock?.request('screen').catch(() => {});
    };
    stayOn();
    document.addEventListener('visibilitychange', stayOn);
    return () => document.removeEventListener('visibilitychange', stayOn);
  }, [token]);

  if (token === null) return <Connect failed={failed} onCode={connect} />;
  if (!token || !content) {
    return (
      <main className="h-dvh flex items-center justify-center bg-brand-900 text-white">
        <Spinner className="w-10 h-10" />
      </main>
    );
  }
  const order = content.order ?? thanks;
  return (
    <main className="h-dvh overflow-hidden flex flex-col">
      {order?.paid ? <Paid order={order} /> : order ? <Bill order={order} content={content} /> : <Welcome content={content} />}
      {offline && (
        <p className="fixed bottom-3 left-3 rounded-full bg-zinc-900/80 text-white px-3 py-1.5 text-xs inline-flex items-center gap-2">
          <WifiOff className="w-3.5 h-3.5" /> <Both text={t('No connection')} small="" />
        </p>
      )}
    </main>
  );
}

function Welcome({ content }: { content: Content }) {
  return (
    <div className="flex-1 bg-brand-900 text-white flex flex-col items-center justify-center gap-6 p-8 text-center">
      <span className="w-24 h-24 rounded-3xl bg-white/15 flex items-center justify-center">
        <Coffee className="w-12 h-12" />
      </span>
      <h1 className="text-4xl lg:text-6xl font-bold leading-tight">
        <Both text={{ label_en: content.outlet.name, label_km: content.outlet.name_km }} stacked small="text-[0.6em] mt-3" />
      </h1>
      <p className="text-2xl lg:text-3xl text-white/85">
        <Both text={t('Welcome')} />
      </p>
      <span className="fixed bottom-3 right-3 opacity-30 hover:opacity-100 focus-within:opacity-100">
        <FullscreenButton />
      </span>
    </div>
  );
}

function Bill({ order, content }: { order: ShownOrder; content: Content }) {
  const list = useRef<HTMLUListElement>(null);
  const size = order.lines.length;
  useEffect(() => {
    // The newest item is what the guest just said
    if (list.current) list.current.scrollTop = list.current.scrollHeight;
  }, [size]);
  const qr = order.method === 'qr';
  const riel = order.currency !== 'KHR' && content.khr_rate ? money(order.balance * content.khr_rate, 'KHR') : null;

  return (
    <div className="flex-1 min-h-0 flex flex-col md:flex-row">
      <section className="flex-1 min-h-0 min-w-0 flex flex-col bg-white">
        <h1 className="shrink-0 px-6 lg:px-10 py-5 text-2xl lg:text-3xl font-bold border-b border-zinc-200 flex items-baseline justify-between gap-4">
          <span>
            <Both text={t('Your order')} />
          </span>
          <span>{order.table ?? order.pickup_no}</span>
        </h1>
        <ul ref={list} className="flex-1 min-h-0 overflow-y-auto px-6 lg:px-10 divide-y divide-zinc-100">
          {order.lines.map((l) => (
            <li key={l.id} className="py-3.5 lg:py-4 flex items-start gap-4 text-xl lg:text-2xl">
              <span className="w-12 shrink-0 font-bold tabular-nums">{quantityText(l.quantity)}×</span>
              <span className="flex-1 min-w-0 font-semibold">
                <Both text={l} stacked />
                {(l.size_code || l.options.length > 0) && (
                  <span className="block mt-0.5 text-base lg:text-lg font-normal text-zinc-600">
                    {[l.size_code, ...l.options.map((o) => (o.label_km && o.label_km !== o.label_en ? `${o.label_km} (${o.label_en})` : o.label_en))].filter(Boolean).join(', ')}
                  </span>
                )}
              </span>
              <span className="font-bold tabular-nums">{money(l.amount, order.currency)}</span>
            </li>
          ))}
        </ul>
        <dl className="shrink-0 px-6 lg:px-10 py-3 border-t border-zinc-200 text-lg text-zinc-700">
          {order.discount > 0 && <Row text={t('Discount')} value={money(-order.discount, order.currency)} strong />}
          {order.service > 0 && <Row text={t('Service charge')} value={money(order.service, order.currency)} />}
          {order.tax > 0 && <Row text={t('Tax')} value={money(order.tax, order.currency)} />}
          {(order.is_share || order.part_paid) && <Row text={t('Total')} value={money(order.total, order.currency)} />}
        </dl>
      </section>
      <section className="shrink-0 md:w-[42%] max-h-[60%] md:max-h-none bg-brand-900 text-white p-5 lg:p-8 flex flex-col items-center justify-center gap-3 lg:gap-5 text-center">
        <div>
          <p className="text-xl lg:text-2xl text-white/85">
            <Both text={order.is_share ? t('Your share') : order.part_paid ? t('Still to pay') : t('Total')} />
          </p>
          <p className={`mt-1 font-bold tabular-nums leading-none ${qr ? 'text-5xl lg:text-6xl' : 'text-6xl lg:text-8xl'}`}>{money(order.balance, order.currency)}</p>
          {riel && <p className={`mt-3 tabular-nums text-white/85 ${qr ? 'text-2xl' : 'text-3xl lg:text-4xl'}`}>{riel}</p>}
        </div>
        {qr && (
          <>
            {content.khqr_picture ? (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={photoUrl(content.khqr_picture)} alt="KHQR" className="min-h-0 flex-initial max-w-full max-h-[52dvh] object-contain rounded-2xl bg-white p-3" />
            ) : (
              <QrCode className="w-24 h-24 text-white/80" />
            )}
            <p className="text-lg lg:text-xl font-semibold">
              <Both text={content.khqr_picture ? t('Scan with your bank app and enter this amount') : t('Please scan the KHQR code at the counter')} stacked />
            </p>
          </>
        )}
      </section>
    </div>
  );
}

function Row({ text, value, strong }: { text: Text; value: string; strong?: boolean }) {
  return (
    <div className={`flex items-baseline justify-between gap-4 py-0.5 ${strong ? 'font-bold text-emerald-800' : ''}`}>
      <dt>
        <Both text={text} />
      </dt>
      <dd className="tabular-nums">{value}</dd>
    </div>
  );
}

function Paid({ order }: { order: ShownOrder }) {
  return (
    <div role="status" className="flex-1 bg-emerald-800 text-white flex flex-col items-center justify-center gap-5 p-8 text-center">
      <CheckCircle2 className="w-24 h-24" />
      <p className="text-4xl lg:text-6xl font-bold">
        <Both text={t('Thank you!')} stacked small="text-[0.6em] mt-2" />
      </p>
      <p className="text-2xl lg:text-3xl text-white/90">
        <Both text={t('Paid')} /> <span className="font-bold tabular-nums">{money(order.bill_total, order.currency)}</span>
      </p>
      {order.change && (
        <div className="rounded-2xl bg-white/15 px-8 py-4">
          <p className="text-xl">
            <Both text={t('Change')} />
          </p>
          <p className="text-5xl lg:text-6xl font-bold tabular-nums">{money(order.change.amount, order.change.currency)}</p>
        </div>
      )}
      {!order.table && order.pickup_no && (
        <p className="text-2xl lg:text-3xl">
          <Both text={t('Your number')} /> <strong className="ml-1 text-4xl lg:text-5xl">{order.pickup_no}</strong>
        </p>
      )}
    </div>
  );
}

function Connect({ failed, onCode }: { failed: boolean; onCode: (code: string) => Promise<void> }) {
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Text | null>(failed ? t('This code is wrong or too old. Take a new one from the till.') : null);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await onCode(code);
    } catch (err) {
      setError(err instanceof ApiError && err.status === 404 ? t('This code is wrong or too old. Take a new one from the till.') : t('No connection. Check the Wi-Fi and try again.'));
      setBusy(false);
    }
  };
  return (
    <main className="min-h-dvh flex items-center justify-center p-4">
      <form onSubmit={submit} className="w-full max-w-md bg-white border border-zinc-200 rounded-2xl p-6 sm:p-8 space-y-4">
        <h1 className="text-xl font-bold">
          <Both text={t('Customer screen')} />
        </h1>
        <p className="text-sm text-zinc-700">
          <Both text={t('On the till, open the menu under your letter, tap “Customer screen” and type the code here.')} stacked small="text-[1em] mt-1" />
        </p>
        {error && (
          <p role="alert" className="rounded-xl border border-red-200 bg-red-50 text-red-800 p-3 text-sm">
            <Both text={error} stacked small="text-[1em]" />
          </p>
        )}
        <label className="block">
          <span className="text-sm font-medium">
            <Both text={t('Code')} />
          </span>
          <input
            autoFocus
            inputMode="numeric"
            autoComplete="off"
            value={code.replace(/(\d{4})(?=\d)/, '$1 ')}
            onChange={(e) => setCode(e.target.value.replace(/\D/g, '').slice(0, 8))}
            className="mt-1.5 w-full min-h-[64px] text-center font-mono text-3xl font-bold tracking-wider border border-zinc-300 rounded-xl focus:outline-none focus:border-brand-800 focus:ring-2 focus:ring-brand-800/20"
          />
        </label>
        <button type="submit" disabled={busy || code.length !== 8} className="w-full min-h-[52px] rounded-xl bg-brand-900 text-white font-semibold disabled:bg-zinc-300">
          <Both text={t('Connect')} />
        </button>
      </form>
    </main>
  );
}
