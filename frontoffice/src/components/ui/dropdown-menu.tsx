'use client';

import * as React from 'react';
import { Check } from 'lucide-react';

interface DropdownContextValue {
  open: boolean;
  setOpen: (next: boolean) => void;
}

const DropdownContext = React.createContext<DropdownContextValue>({
  open: false,
  setOpen: () => {},
});

interface DropdownMenuProps {
  open?: boolean;
  onOpenChange?: (open: boolean) => void;
  className?: string;
  children: React.ReactNode;
}

export function DropdownMenu({
  open: controlledOpen,
  onOpenChange,
  className = '',
  children,
}: DropdownMenuProps) {
  const [uncontrolledOpen, setUncontrolledOpen] = React.useState(false);
  const open = controlledOpen !== undefined ? controlledOpen : uncontrolledOpen;
  const containerRef = React.useRef<HTMLDivElement>(null);

  const setOpen = React.useCallback(
    (next: boolean) => {
      if (controlledOpen === undefined) {
        setUncontrolledOpen(next);
      }
      onOpenChange?.(next);
    },
    [controlledOpen, onOpenChange],
  );

  React.useEffect(() => {
    if (!open) return;
    const onPointerDown = (e: PointerEvent) => {
      if (
        containerRef.current &&
        !containerRef.current.contains(e.target as Node)
      ) {
        setOpen(false);
      }
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false);
    };
    document.addEventListener('pointerdown', onPointerDown);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('pointerdown', onPointerDown);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [open, setOpen]);

  return (
    <DropdownContext.Provider value={{ open, setOpen }}>
      <div
        ref={containerRef}
        data-slot="dropdown-menu"
        className={`relative inline-flex ${className}`}
      >
        {children}
      </div>
    </DropdownContext.Provider>
  );
}

interface DropdownMenuTriggerProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  children: React.ReactNode;
}

export function DropdownMenuTrigger({
  className = '',
  onClick,
  children,
  ...props
}: DropdownMenuTriggerProps) {
  const { open, setOpen } = React.useContext(DropdownContext);
  return (
    <button
      type="button"
      data-slot="dropdown-menu-trigger"
      aria-haspopup="menu"
      aria-expanded={open}
      onClick={(e) => {
        setOpen(!open);
        onClick?.(e);
      }}
      className={
        className ||
        'inline-flex items-center justify-between gap-2 min-h-[40px] rounded-lg border border-zinc-200 bg-white hover:bg-zinc-50 px-3 py-1.5 text-sm font-medium text-zinc-900 shadow-2xs transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-800'
      }
      {...props}
    >
      {children}
    </button>
  );
}

interface DropdownMenuContentProps {
  align?: 'start' | 'end';
  className?: string;
  children: React.ReactNode;
}

export function DropdownMenuContent({
  align = 'start',
  className = '',
  children,
}: DropdownMenuContentProps) {
  const { open } = React.useContext(DropdownContext);
  if (!open) return null;

  return (
    <div
      role="menu"
      data-slot="dropdown-menu-content"
      className={`absolute top-[calc(100%+6px)] ${
        align === 'end' ? 'right-0' : 'left-0'
      } z-50 min-w-[13rem] max-h-72 overflow-y-auto rounded-lg bg-white p-1 text-zinc-950 shadow-md ring-1 ring-zinc-950/10 ${className}`}
    >
      {children}
    </div>
  );
}

export function DropdownMenuLabel({
  className = '',
  children,
}: {
  className?: string;
  children: React.ReactNode;
}) {
  return (
    <div
      data-slot="dropdown-menu-label"
      className={`px-2 py-1.5 text-[11px] font-semibold uppercase tracking-wider text-zinc-500 ${className}`}
    >
      {children}
    </div>
  );
}

export function DropdownMenuSeparator({ className = '' }: { className?: string }) {
  return (
    <div
      role="separator"
      data-slot="dropdown-menu-separator"
      className={`my-1 h-px bg-zinc-100 ${className}`}
    />
  );
}

interface DropdownMenuItemProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  selected?: boolean;
  children: React.ReactNode;
}

export function DropdownMenuItem({
  selected = false,
  className = '',
  onClick,
  children,
  ...props
}: DropdownMenuItemProps) {
  const { setOpen } = React.useContext(DropdownContext);
  return (
    <button
      type="button"
      role="menuitem"
      data-slot="dropdown-menu-item"
      aria-checked={selected}
      onClick={(e) => {
        onClick?.(e);
        setOpen(false);
      }}
      className={`flex w-full cursor-pointer items-center justify-between gap-2 rounded-md px-2.5 py-2 text-xs sm:text-sm text-left select-none transition-colors focus:outline-none ${
        selected
          ? 'bg-brand-50 text-brand-950 font-semibold'
          : 'text-zinc-800 hover:bg-zinc-100 focus:bg-zinc-100'
      } ${className}`}
      {...props}
    >
      <span className="flex-1 min-w-0 truncate">{children}</span>
      {selected && <Check className="w-4 h-4 text-brand-800 shrink-0" />}
    </button>
  );
}
