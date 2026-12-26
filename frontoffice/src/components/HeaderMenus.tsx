'use client';

import { Check, ChevronDown, Languages, Maximize2, Minimize2, Palette } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useI18n, type Lang } from '../lib/i18n';
import { FONTS, THEMES, useTheme } from '../lib/theme';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from './ui/dropdown-menu';
import { iconButton } from './ui/kit';

const LANGS: { id: Lang; label: string; short: string }[] = [
  { id: 'en', label: 'English', short: 'EN' },
  { id: 'km', label: 'ខ្មែរ', short: 'ខ្មែរ' },
];

export function LanguageMenu() {
  const { lang, setLang, t } = useI18n();
  return (
    <DropdownMenu>
      <DropdownMenuTrigger title={t('Language')} aria-label={t('Language')} className={iconButton}>
        <Languages className="w-4 h-4" />
        <span className="hidden sm:inline text-xs font-semibold">{LANGS.find((l) => l.id === lang)?.short}</span>
        <ChevronDown className="w-3.5 h-3.5 text-zinc-400 hidden sm:block" />
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="min-w-[10rem]">
        {LANGS.map((l) => (
          <DropdownMenuItem key={l.id} selected={l.id === lang} onClick={() => setLang(l.id)}>
            <span lang={l.id}>{l.label}</span>
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

export function DisplayMenu() {
  const { t } = useI18n();
  const { theme, font, setTheme, setFont } = useTheme();
  return (
    <DropdownMenu>
      <DropdownMenuTrigger title={t('Colour and text size')} aria-label={t('Colour and text size')} className={iconButton}>
        <Palette className="w-4 h-4" />
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-64 p-3">
        <DropdownMenuLabel className="px-0 pt-0">{t('Colour')}</DropdownMenuLabel>
        <div className="grid grid-cols-5 gap-2">
          {THEMES.map((p) => (
            <button
              key={p.id}
              type="button"
              title={t(p.label)}
              aria-label={t(p.label)}
              aria-pressed={p.id === theme}
              onClick={() => setTheme(p.id)}
              className={`flex justify-center p-2 rounded-lg border ${p.id === theme ? 'border-brand-900 bg-brand-50' : 'border-zinc-200 hover:border-zinc-400'}`}
            >
              <span className="w-6 h-6 rounded-full flex items-center justify-center" style={{ backgroundColor: p.swatch }}>
                {p.id === theme && <Check className="w-3.5 h-3.5 text-white" />}
              </span>
            </button>
          ))}
        </div>
        <DropdownMenuSeparator className="my-3" />
        <DropdownMenuLabel className="px-0 pt-0">{t('Text size')}</DropdownMenuLabel>
        <div className="grid grid-cols-4 gap-1.5">
          {FONTS.map((f) => (
            <button
              key={f.id}
              type="button"
              aria-pressed={f.id === font}
              onClick={() => setFont(f.id)}
              className={`min-h-[40px] rounded-md text-xs font-semibold border ${
                f.id === font ? 'bg-brand-900 border-brand-900 text-white' : 'bg-white border-zinc-200 text-zinc-700 hover:border-zinc-400'
              }`}
            >
              {f.label}
            </button>
          ))}
        </div>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

export function FullscreenButton() {
  const { t } = useI18n();
  const [supported, setSupported] = useState(false);
  const [full, setFull] = useState(false);

  useEffect(() => {
    // iPhones have no full screen for pages; the app can be added to the home screen there
    setSupported(document.fullscreenEnabled);
    const sync = () => setFull(Boolean(document.fullscreenElement));
    document.addEventListener('fullscreenchange', sync);
    return () => document.removeEventListener('fullscreenchange', sync);
  }, []);

  if (!supported) return null;
  const label = t(full ? 'Leave full screen' : 'Full screen');
  return (
    <span className="hidden md:inline-flex">
      <button
        type="button"
        title={label}
        aria-label={label}
        className={iconButton}
        onClick={() => void (full ? document.exitFullscreen() : document.documentElement.requestFullscreen()).catch(() => {})}
      >
        {full ? <Minimize2 className="w-4 h-4" /> : <Maximize2 className="w-4 h-4" />}
      </button>
    </span>
  );
}
