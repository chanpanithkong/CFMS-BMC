'use client';

import { CheckCircle2, CircleAlert } from 'lucide-react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { DrawerModal } from '../components/DrawerModal';
import { FloorView } from '../components/FloorView';
import { KitchenView } from '../components/KitchenView';
import { OrderView } from '../components/OrderView';
import { PaymentModal } from '../components/PaymentModal';
import { CardPage, LockScreen, SignIn } from '../components/SignIn';
import { TopBar, type View } from '../components/TopBar';
import { Button, Notice } from '../components/ui/kit';
import { api, ApiError } from '../lib/api';
import { AppContext, type AppContextValue, type Target } from '../lib/app';
import { useI18n } from '../lib/i18n';
import { isPaid, orderStage } from '../lib/orders';
import { useSession } from '../lib/session';
import type { Board, BoardOrder, MenuItem } from '../lib/types';
import { Spinner } from '../lib/useBusy';

const POLL_MS = 5000;
const MENU_MS = 60_000;

export default function Page() {
  const { t } = useI18n();
  const { me, offline, locked, can, signOut, retry } = useSession();

  if (me === undefined) {
    return (
      <div className="min-h-dvh flex items-center justify-center p-4">
        {offline ? (
          <div className="space-y-3 max-w-sm w-full">
            <Notice tone="bad">{t('No connection. Check the Wi-Fi and try again.')}</Notice>
            <Button className="w-full" onClick={retry}>
              {t('Try again')}
            </Button>
          </div>
        ) : (
          <Spinner className="w-7 h-7 text-brand-700" />
        )}
      </div>
    );
  }
  if (!me) return <SignIn />;
  if (locked) return <LockScreen />;
  if (!can('ORD') && !can('KDS')) {
    return (
      <CardPage>
        <h1 className="text-xl font-bold">{t('Nothing to do here for your role')}</h1>
        <p className="mt-1 text-sm text-zinc-600">{t('This app is for servers, cashiers, the kitchen and supervisors. Your work is in the back office.')}</p>
        <div className="mt-6 space-y-2">
          <a href="/" className="min-h-[52px] w-full rounded-xl bg-brand-900 hover:bg-brand-800 text-white font-semibold inline-flex items-center justify-center">
            {t('Back office')}
          </a>
          <Button tone="soft" className="w-full" onClick={() => void signOut()}>
            {t('Sign out')}
          </Button>
        </div>
      </CardPage>
    );
  }
  // A new sign-in or another outlet starts with fresh screens
  return <Workspace key={`${me.user.id}:${me.active_outlet_id}`} />;
}

function Workspace() {
  const { t, errorText } = useI18n();
  const { can } = useSession();
  const views = useMemo(
    () => [...(can('ORD') && (can('FLR') || can('BIL')) ? ['floor'] : []), ...(can('ORD', 'execute') && can('MNU') ? ['order'] : []), ...(can('KDS') ? ['kitchen'] : [])] as View[],
    [can],
  );
  const [view, setView] = useState<View>(views[0]);
  const [target, setTarget] = useState<Target>({ kind: 'takeaway' });
  const [board, setBoard] = useState<Board | null>(null);
  const [failed, setFailed] = useState('');
  const [offline, setOffline] = useState(false);
  const [now, setNow] = useState(0);
  const [menu, setMenu] = useState<Record<string, MenuItem[]>>({});
  const [paying, setPaying] = useState<BoardOrder | null>(null);
  const [drawer, setDrawer] = useState(false);
  const [toast, setToast] = useState<{ text: string; bad: boolean } | null>(null);
  const boardRef = useRef<Board | null>(null);
  const clockGap = useRef(0);
  const asked = useRef(0);
  const shown = useRef(0);

  const refresh = useCallback(async () => {
    const mine = ++asked.current;
    const next = await api<Board>('/front-office/board');
    // A slow answer must not replace a newer one
    if (mine > shown.current) {
      shown.current = mine;
      boardRef.current = next;
      clockGap.current = new Date(next.server_time).getTime() - Date.now();
      setNow(Date.now() + clockGap.current);
      setBoard(next);
      setOffline(false);
      setFailed('');
    }
    return boardRef.current!;
  }, []);

  useEffect(() => {
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    const tick = async () => {
      if (!document.hidden) {
        try {
          await refresh();
        } catch (err) {
          setOffline(true);
          if (!boardRef.current) setFailed(errorText(err));
        }
      }
      if (!stopped) timer = setTimeout(tick, POLL_MS);
    };
    void tick();
    const wake = () => {
      if (!document.hidden) void refresh().catch(() => setOffline(true));
    };
    document.addEventListener('visibilitychange', wake);
    const clock = setInterval(() => setNow(Date.now() + clockGap.current), 10_000);
    return () => {
      stopped = true;
      clearTimeout(timer);
      clearInterval(clock);
      document.removeEventListener('visibilitychange', wake);
    };
    // errorText changes with the language only
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [refresh]);

  const menuAt = useRef<Record<string, number>>({});
  const loadMenu = useCallback(
    async (channel: string) => {
      if (Date.now() - (menuAt.current[channel] ?? 0) < MENU_MS) return;
      menuAt.current[channel] = Date.now();
      try {
        const items = await api<MenuItem[]>(`/menu/catalog?channel=${channel}`);
        setMenu((m) => ({ ...m, [channel]: items.filter((i) => i.variants.length) }));
      } catch (err) {
        menuAt.current[channel] = 0;
        setToast({ text: errorText(err), bad: true });
      }
    },
    [errorText],
  );

  // Sold out items and new prices reach the menu within a minute
  useEffect(() => {
    if (view !== 'order') return;
    const timer = setInterval(() => Object.keys(menuAt.current).forEach((c) => void loadMenu(c)), MENU_MS / 2);
    return () => clearInterval(timer);
  }, [view, loadMenu]);

  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(null), toast.bad ? 6000 : 3000);
    return () => clearTimeout(timer);
  }, [toast]);

  const act = useCallback(
    async (fn: () => Promise<unknown>, done?: string) => {
      let worked = true;
      try {
        await fn();
        if (done) setToast({ text: done, bad: false });
      } catch (err) {
        worked = false;
        if (err instanceof ApiError && err.code === 'VARIANT_SOLD_OUT') {
          menuAt.current = {};
          void Promise.all(['dine_in', 'takeaway'].map(loadMenu));
        }
        setToast({ text: errorText(err), bad: true });
      }
      await refresh().catch(() => setOffline(true));
      return worked;
    },
    [refresh, errorText, loadMenu],
  );

  const openOrder = useCallback((next: Target) => {
    setTarget(next);
    setView('order');
  }, []);
  const latest = useCallback(() => boardRef.current!, []);
  const pay = useCallback((id: string) => setPaying(boardRef.current?.orders.find((o) => o.id === id && o.check) ?? null), []);

  if (!board) {
    return (
      <div className="min-h-dvh flex items-center justify-center p-4">
        {failed ? <Notice tone="bad">{failed}</Notice> : <Spinner className="w-7 h-7 text-brand-700" />}
      </div>
    );
  }

  /** After a payment the order screen is ready for the next guest. */
  const closePayment = () => {
    setPaying(null);
    if (view !== 'order' || !paying) return;
    const order = board.orders.find((o) => o.id === paying.id);
    if (order && !isPaid(order)) return;
    if (target.kind === 'order') setTarget({ kind: 'takeaway' });
    else if (target.kind === 'table' && !board.tables.find((tb) => tb.id === target.tableId)?.session) setView('floor');
  };

  const value: AppContextValue = { board, latest, now, refresh, menu, loadMenu, openOrder, pay, act };
  return (
    <AppContext.Provider value={value}>
      <TopBar
        view={view}
        views={views}
        board={board}
        offline={offline}
        readyCount={board.orders.filter((o) => orderStage(o) === 'ready').length}
        onView={setView}
        onDrawer={() => setDrawer(true)}
      />
      <div className={views.length > 1 ? 'pb-[calc(64px+env(safe-area-inset-bottom))] md:pb-0' : ''}>
        {view === 'floor' && <FloorView />}
        {view === 'order' && <OrderView target={target} />}
        {view === 'kitchen' && <KitchenView />}
      </div>
      {paying && <PaymentModal key={paying.id} order={paying} onClose={closePayment} onDrawer={() => setDrawer(true)} />}
      {drawer && <DrawerModal onClose={() => setDrawer(false)} />}
      {toast && (
        <div
          role={toast.bad ? 'alert' : 'status'}
          className={`pos-sheet fixed z-[60] left-1/2 -translate-x-1/2 top-20 w-max max-w-[min(92vw,32rem)] rounded-xl px-4 py-3 text-sm font-semibold shadow-lg flex items-center gap-2 text-white ${
            toast.bad ? 'bg-red-700' : 'bg-zinc-900'
          }`}
        >
          {toast.bad ? <CircleAlert className="w-4 h-4 shrink-0" /> : <CheckCircle2 className="w-4 h-4 shrink-0 text-emerald-400" />}
          {toast.text}
          <button type="button" className="ml-1 -mr-1 px-2 min-h-[28px] text-white/80 hover:text-white" onClick={() => setToast(null)}>
            {t('OK')}
          </button>
        </div>
      )}
    </AppContext.Provider>
  );
}
