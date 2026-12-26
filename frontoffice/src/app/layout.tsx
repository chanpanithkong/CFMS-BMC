import type { Metadata, Viewport } from 'next';
import { I18nProvider } from '../lib/i18n';
import { SessionProvider } from '../lib/session';
import { ThemeProvider } from '../lib/theme';
import './globals.css';

const base = process.env.NEXT_PUBLIC_BASE_PATH ?? '';

export const metadata: Metadata = {
  title: 'CFMS-BMC Front Office',
  description: 'Tables, orders, kitchen queue and payments on a tablet or phone.',
  icons: { icon: `${base}/icon.svg`, apple: `${base}/icon-192.png` },
  appleWebApp: { capable: true, statusBarStyle: 'default', title: 'Front Office' },
};

export const viewport: Viewport = { width: 'device-width', initialScale: 1, viewportFit: 'cover', themeColor: '#134E4A' };

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body className="min-h-dvh bg-[var(--pos-bg)] text-zinc-950 antialiased selection:bg-brand-900 selection:text-white">
        <I18nProvider>
          <ThemeProvider>
            <SessionProvider>{children}</SessionProvider>
          </ThemeProvider>
        </I18nProvider>
      </body>
    </html>
  );
}
