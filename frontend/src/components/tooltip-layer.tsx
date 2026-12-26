"use client";

import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

type Tip = { el: HTMLElement; text: string };
type Place = { top: number; left: number };

const CONTROL = "button, a[href], [role=switch], input[aria-label]";
const GAP = 8;

function cutOff(el: Element | null | undefined): el is HTMLElement {
  return el instanceof HTMLElement && el.scrollWidth > el.clientWidth + 1;
}

/**
 * What to explain at this spot, if anything:
 * 1. an element with its own hint (`data-tip`),
 * 2. a control whose name is not visible, such as an icon button (its `aria-label`),
 * 3. text shortened with "…" (the full text).
 */
function tipFor(target: EventTarget | null): Tip | null {
  if (!(target instanceof Element)) return null;
  const control = target.closest<HTMLElement>(CONTROL);
  if (control?.getAttribute("aria-expanded") === "true" && control.getAttribute("aria-label")) return null;
  const hinted = target.closest<HTMLElement>("[data-tip]");
  if (hinted?.dataset.tip) return { el: hinted, text: hinted.dataset.tip };
  const name = control?.getAttribute("aria-label");
  if (control && name && !/\p{L}{2}/u.test(control.innerText)) return { el: control, text: name };
  const own = target.closest(".truncate");
  const text = cutOff(own) ? own : control?.querySelector(".truncate");
  if (cutOff(text) && text.textContent) return { el: text, text: text.textContent.trim() };
  return null;
}

/** One tooltip for the whole app; it listens on the page, so single screens need no tooltip code. */
export function TooltipLayer() {
  const [tip, setTip] = useState<Tip | null>(null);
  const [place, setPlace] = useState<Place | null>(null);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let timer = 0;
    let current: HTMLElement | null = null;
    const hide = () => {
      window.clearTimeout(timer);
      current = null;
      setTip(null);
    };
    const show = (next: Tip | null, delay: number) => {
      if (next && next.el === current) return;
      hide();
      if (!next) return;
      current = next.el;
      timer = window.setTimeout(() => next.el.isConnected && setTip(next), delay);
    };
    const onOver = (e: PointerEvent) => {
      if (e.pointerType !== "touch") show(tipFor(e.target), 250);
    };
    const onFocus = (e: FocusEvent) => {
      if (e.target instanceof Element && e.target.matches(":focus-visible")) show(tipFor(e.target), 0);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Tab" && e.key !== "Shift") hide();
    };
    document.addEventListener("pointerover", onOver);
    document.addEventListener("focusin", onFocus);
    document.addEventListener("focusout", hide);
    document.addEventListener("pointerdown", hide);
    document.addEventListener("keydown", onKey);
    document.documentElement.addEventListener("pointerleave", hide);
    window.addEventListener("scroll", hide, true);
    window.addEventListener("resize", hide);
    return () => {
      window.clearTimeout(timer);
      document.removeEventListener("pointerover", onOver);
      document.removeEventListener("focusin", onFocus);
      document.removeEventListener("focusout", hide);
      document.removeEventListener("pointerdown", hide);
      document.removeEventListener("keydown", onKey);
      document.documentElement.removeEventListener("pointerleave", hide);
      window.removeEventListener("scroll", hide, true);
      window.removeEventListener("resize", hide);
    };
  }, []);

  useLayoutEffect(() => {
    if (!tip || !box.current) {
      setPlace(null);
      return;
    }
    const at = tip.el.getBoundingClientRect();
    const { offsetWidth: w, offsetHeight: h } = box.current;
    const inside = (v: number, size: number, max: number) => Math.min(Math.max(GAP, v), Math.max(GAP, max - size - GAP));
    if (tip.el.closest("[data-tip-side=right]")) {
      setPlace({ top: inside(at.top + (at.height - h) / 2, h, window.innerHeight), left: at.right + GAP });
      return;
    }
    const above = at.top - h - GAP;
    setPlace({
      top: above >= GAP ? above : at.bottom + GAP,
      left: inside(at.left + (at.width - w) / 2, w, window.innerWidth),
    });
  }, [tip]);

  if (!tip) return null;
  return createPortal(
    <div
      ref={box}
      role="tooltip"
      style={{ top: place?.top ?? 0, left: place?.left ?? 0, visibility: place ? "visible" : "hidden" }}
      className="khmer-safe pointer-events-none fixed z-[200] w-max max-w-xs break-words rounded-lg border border-white/10 bg-slate-900 px-2.5 py-1.5 text-[11px] font-medium !leading-snug text-white shadow-lg dark:border-border dark:bg-popover dark:text-popover-foreground"
    >
      {tip.text}
    </div>,
    document.body
  );
}
