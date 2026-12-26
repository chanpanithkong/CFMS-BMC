'use client';

import { ChefHat, ChevronDown, ClipboardList, ExternalLink, KeyRound, LayoutGrid, LogOut, MonitorSmartphone, UserRoundCog, Wallet, WifiOff } from 'lucide-react';
import { useI18n } from '../lib/i18n';
import { useSession } from '../lib/session';
import type { Board, Me } from '../lib/types';
import { DisplayMenu, FullscreenButton, LanguageMenu } from './HeaderMenus';
import { Brand } from './SignIn';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from './ui/dropdown-menu';
import { iconButton } from './ui/kit';

export type View = 'floor' | 'order' | 'kitchen';

const ROLE_NAMES: Record<string, string> = {
  ADM: 'Administrator',
  WAIT: 'Server',
  CASH: 'Cashier',
  COOK: 'Station Operator',
  CHEF: 'Recipe Manager',
  LEAD: 'Outlet Supervisor',
  FIN: 'Finance Officer',
};

interface Props {
  view: View;
  views: View[];
  board: Board;
  offline: boolean;
  readyCount: number;
  onView: (v: View) => void;
  onDrawer: () => void;
  onPin: () => void;
  onCustomerScreen: () => void;
}

export function TopBar({ view, views, board, offline, readyCount, onView, onDrawer, onPin, onCustomerScreen }: Props) {
  const { t, pick } = useI18n();
  const { me, can, lock, signOut, switchOutlet } = useSession();
  const tabs = {
    floor: { label: t(can('FLR') ? 'Tables' : 'Orders'), icon: LayoutGrid },
    order: { label: t('Order'), icon: ClipboardList },
    kitchen: { label: t('Kitchen'), icon: ChefHat },
  };
  const drawer = t(board.shifts.some((s) => s.status === 'open') ? 'Drawer open' : 'Drawer closed');
  const drawerOpen = board.shifts.some((s) => s.status === 'open');

  // The kitchen reads from a distance on black; the frame follows
  const dark = view === 'kitchen' ? 'fo-dark !bg-zinc-50' : 'bg-white';

  const nav = (phone: boolean) => (
    <nav
      aria-label={t('Main menu')}
      className={
        phone
          ? `md:hidden fixed bottom-0 inset-x-0 z-30 border-t border-zinc-200 grid grid-flow-col auto-cols-fr pb-[env(safe-area-inset-bottom)] ${dark}`
          : 'hidden md:flex items-center gap-1 p-1 rounded-xl bg-zinc-100'
      }
    >
      {views.map((id) => {
        const { label, icon: Icon } = tabs[id];
        const active = id === view;
        return (
          <button
            key={id}
            type="button"
            aria-current={active ? 'page' : undefined}
            onClick={() => onView(id)}
            className={
              phone
                ? `relative min-h-[58px] flex flex-col items-center justify-center gap-0.5 text-[11px] font-semibold ${active ? 'text-brand-800' : 'text-zinc-500'}`
                : `relative min-h-[38px] px-3.5 rounded-lg text-sm font-semibold inline-flex items-center gap-2 whitespace-nowrap transition-colors ${
                    active ? 'bg-brand-900 text-white shadow-xs' : 'text-zinc-600 hover:text-zinc-950'
                  }`
            }
          >
            <Icon className={phone ? 'w-5 h-5' : 'w-4 h-4'} />
            {label}
            {id === 'kitchen' && readyCount > 0 && (
              <span
                aria-label={t('{count} ready', { count: readyCount })}
                className={`min-w-[18px] h-[18px] px-1 rounded-full bg-emerald-600 text-white text-[11px] font-bold inline-flex items-center justify-center tabular-nums ${
                  phone ? 'absolute top-1.5 left-1/2 ml-2' : ''
                }`}
              >
                {readyCount}
              </span>
            )}
          </button>
        );
      })}
    </nav>
  );

  return (
    <>
      <header className={`sticky top-0 z-30 shrink-0 border-b border-zinc-200 ${dark}`}>
        <div className="px-3 sm:px-4 py-2.5 flex items-center justify-between gap-2 sm:gap-3">
          <div className="flex items-center gap-3 min-w-0">
            <span className="hidden xl:block">
              <Brand />
            </span>
            <OutletMenu board={board} outlets={me?.outlets ?? []} onSwitch={switchOutlet} />
          </div>
          {nav(false)}
          <div className="flex items-center gap-1.5 sm:gap-2">
            {can('FIN') && (
              <button type="button" onClick={onDrawer} title={drawer} aria-label={drawer} className={iconButton}>
                <Wallet className="w-4 h-4" />
                <span className={`w-2 h-2 rounded-full ${drawerOpen ? 'bg-emerald-500' : 'bg-amber-500'}`} />
                <span className="hidden xl:inline text-xs font-semibold">{drawer}</span>
              </button>
            )}
            <LanguageMenu />
            <DisplayMenu />
            <FullscreenButton />
            <button type="button" onClick={lock} title={t('Switch person')} aria-label={t('Switch person')} className={`${iconButton} !hidden md:!inline-flex`}>
              <UserRoundCog className="w-4 h-4" />
            </button>
            <DropdownMenu>
              <DropdownMenuTrigger title={t('Account')} aria-label={t('Account')} className={iconButton}>
                <span className="w-6 h-6 -mx-1 sm:mx-0 rounded-full bg-brand-900 text-white text-[11px] font-bold flex items-center justify-center">
                  {(me?.user.full_name || me?.user.login_name || '?').slice(0, 1).toUpperCase()}
                </span>
                <ChevronDown className="w-3.5 h-3.5 text-zinc-400 hidden sm:block" />
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end" className="min-w-[15rem]">
                <div className="px-2.5 py-2">
                  <p className="text-sm font-semibold">{pick(me?.user.full_name || me?.user.login_name, me?.user.full_name_km)}</p>
                  <p className="text-xs text-zinc-500">{me?.roles.map((r) => t(ROLE_NAMES[r] ?? r)).join(', ')}</p>
                </div>
                <DropdownMenuSeparator />
                <DropdownMenuItem onClick={lock}>
                  <span className="inline-flex items-center gap-2">
                    <UserRoundCog className="w-4 h-4" /> {t('Switch person')}
                  </span>
                </DropdownMenuItem>
                {me?.pin?.allowed && (
                  <DropdownMenuItem onClick={onPin}>
                    <span className="inline-flex items-center gap-2">
                      <KeyRound className="w-4 h-4" /> {t(me.pin.set ? 'Change my PIN' : 'Set my PIN')}
                    </span>
                  </DropdownMenuItem>
                )}
                {can('ORD', 'execute') && can('BIL') && (
                  <DropdownMenuItem onClick={onCustomerScreen}>
                    <span className="inline-flex items-center gap-2">
                      <MonitorSmartphone className="w-4 h-4" /> {t('Customer screen')}
                    </span>
                  </DropdownMenuItem>
                )}
                <DropdownMenuItem onClick={() => window.open('/', '_blank', 'noopener')}>
                  <span className="inline-flex items-center gap-2">
                    <ExternalLink className="w-4 h-4" /> {t('Back office')}
                  </span>
                </DropdownMenuItem>
                <DropdownMenuItem onClick={() => void signOut()}>
                  <span className="inline-flex items-center gap-2 text-red-700">
                    <LogOut className="w-4 h-4" /> {t('Sign out')}
                  </span>
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          </div>
        </div>
        {offline && (
          <p role="alert" className="bg-red-600 text-white text-xs font-semibold px-4 py-1.5 text-center flex items-center justify-center gap-2">
            <WifiOff className="w-3.5 h-3.5" /> {t('No connection. What you see may be out of date.')}
          </p>
        )}
      </header>
      {views.length > 1 && nav(true)}
    </>
  );
}

function OutletMenu({ board, outlets, onSwitch }: { board: Board; outlets: Me['outlets']; onSwitch: (id: string) => Promise<void> }) {
  const { t, pick } = useI18n();
  const label = (
    <span className="min-w-0 text-left leading-tight">
      <span className="block text-xs font-bold text-zinc-950 truncate max-w-[8.5rem] sm:max-w-[10rem] lg:max-w-[14rem]">
        {pick(board.outlet.name, board.outlet.name_km)}
      </span>
      <span className="block text-[11px] text-zinc-500 tabular-nums">{board.outlet.code}</span>
    </span>
  );
  if (outlets.length < 2) return label;
  return (
    <DropdownMenu>
      <DropdownMenuTrigger title={t('Outlet')} className={iconButton}>
        {label}
        <ChevronDown className="w-3.5 h-3.5 text-zinc-400 shrink-0" />
      </DropdownMenuTrigger>
      <DropdownMenuContent>
        <DropdownMenuLabel>{t('Outlet')}</DropdownMenuLabel>
        {outlets.map((o) => (
          <DropdownMenuItem key={o.id} selected={o.id === board.outlet.id} onClick={() => void onSwitch(o.id)}>
            {pick(o.name, o.name_km)}
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
