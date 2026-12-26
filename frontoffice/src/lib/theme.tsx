'use client';

import { createContext, useContext, useEffect, useState, type ReactNode } from 'react';
import { readStore, writeStore } from './api';

export const THEMES = [
  { id: 'teal', label: 'Teal', swatch: '#134e4a' },
  { id: 'ocean', label: 'Blue', swatch: '#1e40af' },
  { id: 'amber', label: 'Brown', swatch: '#9a3412' },
  { id: 'rose', label: 'Red', swatch: '#9f1239' },
  { id: 'indigo', label: 'Purple', swatch: '#3730a3' },
] as const;

export const FONTS = [
  { id: 'sm', label: 'S' },
  { id: 'md', label: 'M' },
  { id: 'lg', label: 'L' },
  { id: 'xl', label: 'XL' },
] as const;

const ThemeContext = createContext({ theme: 'teal', font: 'md', setTheme: (_: string) => {}, setFont: (_: string) => {} });

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [theme, setTheme] = useState('teal');
  const [font, setFont] = useState('md');

  useEffect(() => {
    setTheme(readStore('cfms_fo_theme') ?? 'teal');
    setFont(readStore('cfms_fo_font') ?? 'md');
  }, []);
  useEffect(() => {
    document.documentElement.dataset.foTheme = theme;
    document.documentElement.dataset.foFont = font;
  }, [theme, font]);

  return (
    <ThemeContext.Provider
      value={{
        theme,
        font,
        setTheme: (v) => {
          setTheme(v);
          writeStore('cfms_fo_theme', v);
        },
        setFont: (v) => {
          setFont(v);
          writeStore('cfms_fo_font', v);
        },
      }}
    >
      {children}
    </ThemeContext.Provider>
  );
}

export const useTheme = () => useContext(ThemeContext);
