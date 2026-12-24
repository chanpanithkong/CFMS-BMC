"use client";

import { useEffect, useRef } from "react";

/**
 * <50ms inter-keystroke HID keyboard-wedge barcode scanner hook.
 * Captures rapid scanner bursts ending with Enter without hijacking normal typing.
 */
export function useBarcodeScanner(onScan: (barcode: string) => void, enabled = true) {
  const bufferRef = useRef<string>("");
  const lastKeyTimeRef = useRef<number>(0);
  const callbackRef = useRef(onScan);
  callbackRef.current = onScan;

  useEffect(() => {
    if (!enabled) return;

    const handleKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      const isTextInput =
        target &&
        (target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.isContentEditable) &&
        !target.dataset.allowScanner;

      if (isTextInput) return;

      const now = performance.now();
      const elapsed = now - lastKeyTimeRef.current;

      if (e.key === "Enter") {
        if (bufferRef.current.length >= 4 && elapsed < 80) {
          e.preventDefault();
          const code = bufferRef.current.trim();
          bufferRef.current = "";
          callbackRef.current(code);
        } else {
          bufferRef.current = "";
        }
        return;
      }

      if (e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) {
        if (elapsed > 55) {
          bufferRef.current = e.key;
        } else {
          bufferRef.current += e.key;
        }
        lastKeyTimeRef.current = now;
      }
    };

    window.addEventListener("keydown", handleKeyDown, true);
    return () => window.removeEventListener("keydown", handleKeyDown, true);
  }, [enabled]);
}
