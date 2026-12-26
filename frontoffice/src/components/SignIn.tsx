'use client';

import { Coffee, KeyRound, Lock, LogOut } from 'lucide-react';
import { useState, type FormEvent, type ReactNode } from 'react';
import { api, type Tokens } from '../lib/api';
import { useI18n } from '../lib/i18n';
import { useSession } from '../lib/session';
import { DisplayMenu, FullscreenButton, LanguageMenu } from './HeaderMenus';
import { Button, Field, inputClass, Notice } from './ui/kit';

export function Brand() {
  const { t } = useI18n();
  return (
    <span className="flex items-center gap-2.5 min-w-0">
      <span className="w-9 h-9 rounded-xl bg-brand-900 text-white flex items-center justify-center shrink-0">
        <Coffee className="w-5 h-5" />
      </span>
      <span className="min-w-0 leading-tight">
        <span className="block text-sm font-bold text-zinc-950 whitespace-nowrap">CFMS-BMC</span>
        <span className="block text-[11px] text-zinc-500 truncate">{t('Front Office')}</span>
      </span>
    </span>
  );
}

export function CardPage({ children }: { children: ReactNode }) {
  return (
    <div className="min-h-dvh flex flex-col">
      <header className="flex items-center justify-between gap-3 px-4 sm:px-6 py-3 bg-white border-b border-zinc-200">
        <Brand />
        <div className="flex items-center gap-2">
          <LanguageMenu />
          <DisplayMenu />
          <FullscreenButton />
        </div>
      </header>
      <main className="flex-1 flex items-center justify-center p-4">
        <div className="w-full max-w-md bg-white border border-zinc-200 rounded-2xl shadow-xs p-6 sm:p-8">{children}</div>
      </main>
    </div>
  );
}

export function SignIn() {
  const { t, errorText } = useI18n();
  const { signIn } = useSession();
  const [login, setLogin] = useState('');
  const [password, setPassword] = useState('');
  const [challenge, setChallenge] = useState<string | null>(null);
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError('');
    try {
      const answer = challenge
        ? await api('/auth/challenge', { method: 'POST', auth: false, body: { challenge_token: challenge, code } })
        : await api('/auth/login', { method: 'POST', auth: false, body: { login_name: login.trim(), password } });
      if (answer.mfa_required) {
        setChallenge(answer.challenge_token);
        setPassword('');
      } else {
        await signIn(answer as Tokens);
      }
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <CardPage>
      <h1 className="text-xl font-bold text-zinc-950">{t(challenge ? 'Enter your code' : 'Staff sign in')}</h1>
      <p className="mt-1 text-sm text-zinc-600">
        {t(challenge ? 'Type the 6-digit code from your authenticator app.' : 'Use the same account as in the back office.')}
      </p>
      <form onSubmit={submit} className="mt-6 space-y-4">
        {challenge ? (
          <Field label={t('6-digit code')}>
            <input
              className={`${inputClass} text-center text-2xl tracking-[0.4em] tabular-nums`}
              value={code}
              onChange={(e) => setCode(e.target.value.replace(/\D/g, '').slice(0, 6))}
              inputMode="numeric"
              autoComplete="one-time-code"
              autoFocus
              required
            />
          </Field>
        ) : (
          <>
            <Field label={t('Login name')}>
              <input
                className={inputClass}
                value={login}
                onChange={(e) => setLogin(e.target.value)}
                autoComplete="username"
                autoCapitalize="none"
                spellCheck={false}
                required
              />
            </Field>
            <Field label={t('Password')}>
              <input
                className={inputClass}
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoComplete="current-password"
                required
              />
            </Field>
          </>
        )}
        {error && <Notice tone="bad">{error}</Notice>}
        <Button type="submit" big busy={busy} className="w-full">
          {!busy && <KeyRound className="w-4 h-4" />}
          {t('Sign in')}
        </Button>
        {challenge && (
          <Button tone="soft" className="w-full" onClick={() => setChallenge(null)}>
            {t('Back')}
          </Button>
        )}
      </form>
    </CardPage>
  );
}

export function LockScreen() {
  const { t, errorText, pick } = useI18n();
  const { me, unlock, signOut } = useSession();
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError('');
    try {
      await unlock(password);
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  };

  return (
    <CardPage>
      <Lock className="w-6 h-6 text-brand-800" />
      <h1 className="mt-3 text-xl font-bold text-zinc-950">{t('Screen locked')}</h1>
      <p className="mt-1 text-sm text-zinc-600">
        {t('Nobody used this screen for a while. {name}, enter your password to continue.', {
          name: pick(me?.user.full_name || me?.user.login_name, me?.user.full_name_km),
        })}
      </p>
      <form onSubmit={submit} className="mt-6 space-y-4">
        <Field label={t('Password')}>
          <input
            className={inputClass}
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete="current-password"
            autoFocus
            required
          />
        </Field>
        {error && <Notice tone="bad">{error}</Notice>}
        <Button type="submit" big busy={busy} className="w-full">
          {t('Continue')}
        </Button>
        <Button tone="soft" className="w-full" onClick={() => void signOut()}>
          <LogOut className="w-4 h-4" />
          {t('Sign out')}
        </Button>
      </form>
    </CardPage>
  );
}
