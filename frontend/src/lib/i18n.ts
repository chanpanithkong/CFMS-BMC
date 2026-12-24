"use client";

export type Locale = "en" | "km";

import kmDict from "@/lib/locales/km.json";

const KM_MAP: Record<string, string> = kmDict as Record<string, string>;

export function translate(text: string | undefined | null, locale: Locale): string {
  if (!text) return "";
  if (locale === "en") return text;
  const trimmed = text.trim();
  if (KM_MAP[trimmed]) return KM_MAP[trimmed];
  const norm = trimmed.toUpperCase().replace(/\s+/g, "_");
  if (KM_MAP[norm]) return KM_MAP[norm];
  return text;
}

export function tStatus(status: string | undefined | null, locale: Locale): string {
  if (!status) return "—";
  const label = status.replace(/_/g, " ");
  if (locale === "en") {
    return label.replace(/\b\w/g, (c) => c.toUpperCase());
  }
  const norm = status.toUpperCase().replace(/\s+/g, "_");
  return KM_MAP[norm] || KM_MAP[status] || label;
}
