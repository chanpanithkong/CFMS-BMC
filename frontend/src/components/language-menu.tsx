"use client";

import React, { useRef, useState } from "react";
import { Check, ChevronDown, Languages } from "lucide-react";
import { useAuth } from "@/components/auth-provider";
import { useDismissPopover } from "@/components/ui";
import { LANGUAGES } from "@/lib/i18n";

/** Dropdown to choose the language of the screens. Every language names itself, so anyone can find their own. */
export function LanguageMenu({ className = "" }: { className?: string }) {
  const { locale, setLocale, tr } = useAuth();
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement | null>(null);
  const trigger = useRef<HTMLButtonElement | null>(null);
  const refs = useRef([box]);
  useDismissPopover(open, () => setOpen(false), refs.current);
  const current = LANGUAGES.find((l) => l.code === locale) || LANGUAGES[0];

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
    e.preventDefault();
    if (!open) return setOpen(true);
    const items = Array.from(box.current?.querySelectorAll<HTMLButtonElement>("[role=menuitemradio]") || []);
    const step = e.key === "ArrowDown" ? 1 : -1;
    const at = items.indexOf(document.activeElement as HTMLButtonElement);
    items[(at + step + items.length) % items.length]?.focus();
  };

  return (
    <div ref={box} onKeyDown={onKeyDown} className={`relative ${className}`}>
      <button
        ref={trigger}
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={`${tr("Language")}: ${current.name}`}
        onClick={() => setOpen((v) => !v)}
        className="khmer-safe inline-flex h-10 items-center gap-2 rounded-full border border-border bg-card px-3 text-xs font-medium text-foreground shadow-[0_1px_2px_0_rgb(0_0_0/0.04)] transition-colors hover:border-primary/40"
      >
        <Languages className="size-3.5 text-primary" />
        <span lang={current.code}>{current.name}</span>
        <ChevronDown className={`size-3.5 text-muted-foreground transition-transform ${open ? "rotate-180" : ""}`} />
      </button>
      {open ? (
        <div role="menu" aria-label={tr("Language")} className="absolute right-0 z-50 mt-2 w-44 space-y-0.5 rounded-xl border border-border bg-popover p-1.5 text-popover-foreground shadow-xl">
          {LANGUAGES.map((l) => (
            <button
              key={l.code}
              type="button"
              role="menuitemradio"
              aria-checked={l.code === locale}
              lang={l.code}
              onClick={() => {
                setLocale(l.code);
                setOpen(false);
                trigger.current?.focus();
              }}
              className={`khmer-safe flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-2 text-left text-sm transition-colors ${
                l.code === locale ? "bg-accent font-semibold text-primary" : "hover:bg-muted/70"
              }`}
            >
              {l.name}
              {l.code === locale ? <Check className="size-3.5 shrink-0" /> : null}
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}
