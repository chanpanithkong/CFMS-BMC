"use client";

import kmDict from "@/lib/locales/km.json";

/** The languages a person can choose. A new one also needs its word list in lib/locales. */
export const LANGUAGES = [
  { code: "en", name: "English" },
  { code: "km", name: "ខ្មែរ" },
] as const;

export type Locale = (typeof LANGUAGES)[number]["code"];

/** Readable names for the stored order channels. */
export const CHANNEL_NAMES: Record<string, string> = { takeaway: "Takeaway", dine_in: "Dine-in", delivery: "Delivery" };

const KM_MONTHS = ["មករា", "កុម្ភៈ", "មីនា", "មេសា", "ឧសភា", "មិថុនា", "កក្កដា", "សីហា", "កញ្ញា", "តុលា", "វិច្ឆិកា", "ធ្នូ"];
const KM_DAYS = ["អាទិត្យ", "ចន្ទ", "អង្គារ", "ពុធ", "ព្រហស្បតិ៍", "សុក្រ", "សៅរ៍"];

/** A calendar day or month in words. Khmer names are kept here because many browsers do not have them. */
export function formatDay(iso: string, locale: Locale, style: "short" | "full" | "month" | "month-year"): string {
  const day = new Date(`${iso}T00:00:00`);
  if (locale === "km") {
    const month = KM_MONTHS[day.getMonth()];
    if (style === "month") return month;
    if (style === "month-year") return `${month} ${day.getFullYear()}`;
    if (style === "short") return `${day.getDate()} ${month}`;
    return `${KM_DAYS[day.getDay()]} ${day.getDate()} ${month} ${day.getFullYear()}`;
  }
  const options: Record<typeof style, Intl.DateTimeFormatOptions> = {
    month: { month: "short" },
    "month-year": { month: "long", year: "numeric" },
    short: { month: "short", day: "numeric" },
    full: { weekday: "short", month: "short", day: "numeric", year: "numeric" },
  };
  return day.toLocaleDateString("en-US", options[style]);
}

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
