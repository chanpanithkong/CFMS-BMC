'use client';

import { ArrowLeft, Coffee, KeyRound, Lock, LogOut, Users } from 'lucide-react';
import { useEffect, useState, type FormEvent, type ReactNode } from 'react';
import { ApiError, api, deviceToken, type Tokens } from '../lib/api';
import { useI18n } from '../lib/i18n';
import { useSession } from '../lib/session';
import type { PinPerson } from '../lib/types';
import { Spinner } from '../lib/useBusy';
import { DisplayMenu, FullscreenButton, LanguageMenu } from './HeaderMenus';
import { PinPad } from './PinPad';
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

/** The people who may use a PIN on this tablet; undefined while the names are on their way. */
function usePeople() {
  const [people, setPeople] = useState<PinPerson[] | undefined>(undefined);
  useEffect(() => {
    let gone = false;
    const token = deviceToken();
    const names = token ? api<PinPerson[]>('/auth/pin/people', { method: 'POST', auth: false, body: { device_token: token } }) : Promise.resolve([]);
    names.catch(() => []).then((list) => !gone && setPeople(list));
    return () => {
      gone = true;
    };
  }, []);
  return people;
}

const COLORS = ['bg-brand-900', 'bg-sky-700', 'bg-amber-700', 'bg-rose-700', 'bg-violet-700', 'bg-teal-700'];

function Face({ person, index, big }: { person: PinPerson; index: number; big?: boolean }) {
  return (
    <span className={`${big ? 'w-16 h-16 text-2xl' : 'w-12 h-12 text-lg'} ${COLORS[index % COLORS.length]} rounded-full text-white font-bold inline-flex items-center justify-center shrink-0`}>
      {person.full_name.slice(0, 1).toUpperCase()}
    </span>
  );
}

function PeopleGrid({ people, onChoose }: { people: PinPerson[]; onChoose: (p: PinPerson) => void }) {
  const { t, pick } = useI18n();
  return (
    <div className="mt-5 grid grid-cols-2 gap-2.5 max-h-[50dvh] overflow-y-auto">
      {people.map((p, i) => (
        <button
          key={p.id}
          type="button"
          onClick={() => onChoose(p)}
          className="min-h-[116px] p-3 rounded-2xl border border-zinc-200 bg-white hover:bg-zinc-50 active:bg-zinc-100 flex flex-col items-center justify-center gap-2 text-center transition-colors"
        >
          <Face person={p} index={i} />
          <span className="text-sm font-semibold text-zinc-950 leading-tight">{pick(p.full_name, p.full_name_km)}</span>
          {p.blocked && <span className="text-xs text-red-700">{t('PIN blocked')}</span>}
        </button>
      ))}
    </div>
  );
}

function PinEntry({ person, index, onPin }: { person: PinPerson; index: number; onPin: (pin: string) => Promise<void> }) {
  const { t, errorText, pick } = useI18n();
  const [pin, setPin] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const send = async (full: string) => {
    setBusy(true);
    setError('');
    try {
      await onPin(full);
    } catch (err) {
      setError(errorText(err));
      setPin('');
      setBusy(false);
    }
  };
  return (
    <>
      <div className="mb-4 flex flex-col items-center gap-2 text-center">
        <Face person={person} index={index} big />
        <h1 className="text-xl font-bold text-zinc-950">{pick(person.full_name, person.full_name_km)}</h1>
        <p className="text-sm text-zinc-600">{t('Type your PIN')}</p>
      </div>
      {error && (
        <div className="mb-4">
          <Notice tone="bad">{error}</Notice>
        </div>
      )}
      <PinPad value={pin} busy={busy} onChange={setPin} onFull={(full) => void send(full)} />
    </>
  );
}

function Waiting() {
  return (
    <CardPage>
      <Spinner className="w-7 h-7 mx-auto text-brand-700" />
    </CardPage>
  );
}

export function SignIn() {
  const { t } = useI18n();
  const { signInWithPin } = useSession();
  const people = usePeople();
  const [person, setPerson] = useState<PinPerson | null>(null);
  const [byPassword, setByPassword] = useState(false);

  if (!people) return <Waiting />;
  if (!people.length || byPassword) return <PasswordSignIn onNames={people.length ? () => setByPassword(false) : undefined} />;
  return (
    <CardPage>
      {person ? (
        <PinEntry key={person.id} person={person} index={people.indexOf(person)} onPin={(pin) => signInWithPin(person.id, pin)} />
      ) : (
        <>
          <h1 className="text-xl font-bold text-zinc-950">{t('Who is working?')}</h1>
          <p className="mt-1 text-sm text-zinc-600">{t('Tap your name.')}</p>
          <PeopleGrid people={people} onChoose={(p) => (p.blocked ? setByPassword(true) : setPerson(p))} />
        </>
      )}
      <div className={`mt-5 grid gap-2 ${person ? 'grid-cols-2' : ''}`}>
        {person && (
          <Button tone="soft" onClick={() => setPerson(null)}>
            <ArrowLeft className="w-4 h-4" /> {t('Back')}
          </Button>
        )}
        <Button tone="outline" onClick={() => setByPassword(true)}>
          <KeyRound className="w-4 h-4" /> {t('Use a password')}
        </Button>
      </div>
    </CardPage>
  );
}

function PasswordSignIn({ onNames }: { onNames?: () => void }) {
  const { t, errorText } = useI18n();
  const { signIn } = useSession();
  const [login, setLogin] = useState('');
  const [password, setPassword] = useState('');
  const [challenge, setChallenge] = useState<string | null>(null);
  const [code, setCode] = useState('');
  const [change, setChange] = useState<string | null>(null);
  const [own, setOwn] = useState('');
  const [again, setAgain] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  // Testing only: empty unless QUICK_LOGIN is on and this is the computer that runs the system
  const [quick, setQuick] = useState<string[]>([]);
  useEffect(() => {
    api<string[]>('/auth/quick-login', { auth: false }).then(setQuick, () => {});
  }, []);

  const quickSignIn = async (name: string) => {
    setBusy(true);
    setError('');
    try {
      await signIn(await api<Tokens>('/auth/quick-login', { method: 'POST', auth: false, body: { login_name: name } }));
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (change && own !== again) return setError(t('The two passwords are not the same.'));
    setBusy(true);
    setError('');
    try {
      const answer = change
        ? await api('/auth/first-password', { method: 'POST', auth: false, body: { change_token: change, new_password: own } })
        : challenge
        ? await api('/auth/challenge', { method: 'POST', auth: false, body: { challenge_token: challenge, code } })
        : await api('/auth/login', { method: 'POST', auth: false, body: { login_name: login.trim(), password, trust_device: true, device_token: deviceToken() } });
      if (answer.password_change_required) {
        setChange(answer.change_token);
        setChallenge(null);
        setPassword('');
      } else if (answer.mfa_required) {
        setChallenge(answer.challenge_token);
        setPassword('');
      } else {
        await signIn(answer as Tokens);
      }
    } catch (err) {
      // A step that expired starts again from the first screen
      if (err instanceof ApiError && err.code === 'INVALID_CHALLENGE') {
        setChange(null);
        setChallenge(null);
      }
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <CardPage>
      <h1 className="text-xl font-bold text-zinc-950">{t(change ? 'Choose your own password' : challenge ? 'Enter your code' : 'Staff sign in')}</h1>
      <p className="mt-1 text-sm text-zinc-600">
        {t(change ? 'At least 8 characters, with letters and digits or signs. Nobody else should know it.' : challenge ? 'Type the 6-digit code from your authenticator app.' : 'Use the same account as in the back office.')}
      </p>
      <form onSubmit={submit} className="mt-6 space-y-4">
        {change ? (
          <>
            <Field label={t('New password')}>
              <input className={inputClass} type="password" autoComplete="new-password" minLength={8} value={own} onChange={(e) => setOwn(e.target.value)} autoFocus required />
            </Field>
            <Field label={t('Repeat the new password')}>
              <input className={inputClass} type="password" autoComplete="new-password" minLength={8} value={again} onChange={(e) => setAgain(e.target.value)} required />
            </Field>
          </>
        ) : challenge ? (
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
        {onNames && !challenge && !change && (
          <Button tone="soft" className="w-full" onClick={onNames}>
            <Users className="w-4 h-4" /> {t('Show the names')}
          </Button>
        )}
      </form>
      {quick.length > 0 && !challenge && !change && (
        <div className="mt-6 border-t border-zinc-200 pt-4">
          <p className="mb-2 text-xs text-zinc-600">{t('For testing, on this computer only: sign in with one tap')}</p>
          <div className="flex flex-wrap gap-2">
            {quick.map((name) => (
              <Button key={name} tone="outline" disabled={busy} onClick={() => void quickSignIn(name)}>
                {name}
              </Button>
            ))}
          </div>
        </div>
      )}
    </CardPage>
  );
}

export function LockScreen() {
  const { t, errorText, pick } = useI18n();
  const { me, locked, unlock, signOut, signInWithPin } = useSession();
  const people = usePeople();
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  /** undefined until somebody chooses; null for the list of names */
  const [chosen, setChosen] = useState<PinPerson | null | undefined>(undefined);
  const [byPassword, setByPassword] = useState(false);

  if (!people) return <Waiting />;
  const mine = people.find((p) => p.id === me?.user.id && !p.blocked);
  const person = chosen === undefined ? (locked === 'idle' ? mine : null) : chosen;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError('');
    try {
      await unlock({ password });
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  };
  const choose = (p: PinPerson) => {
    const isMe = p.id === me?.user.id;
    if (p.blocked && !isMe) void signOut();
    else if (p.blocked) setByPassword(true);
    else setChosen(p);
  };
  const names = () => {
    setByPassword(false);
    setChosen(null);
  };
  const leave = (
    <Button tone="soft" className="w-full" onClick={() => void signOut()}>
      <LogOut className="w-4 h-4" />
      {t('Sign out')}
    </Button>
  );

  // Somebody without a PIN here continues with the password
  if (byPassword || !people.length || person === undefined) {
    return (
      <CardPage>
        <Lock className="w-6 h-6 text-brand-800" />
        <h1 className="mt-3 text-xl font-bold text-zinc-950">{t('Screen locked')}</h1>
        <p className="mt-1 text-sm text-zinc-600">
          {t('{name}, enter your password to continue.', { name: pick(me?.user.full_name || me?.user.login_name, me?.user.full_name_km) })}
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
          {people.length > 0 && (
            <Button tone="outline" className="w-full" onClick={names}>
              <Users className="w-4 h-4" /> {t('Show the names')}
            </Button>
          )}
          {leave}
        </form>
      </CardPage>
    );
  }
  if (person) {
    const isMe = person.id === me?.user.id;
    return (
      <CardPage>
        <PinEntry key={person.id} person={person} index={people.indexOf(person)} onPin={(pin) => (isMe ? unlock({ pin }) : signInWithPin(person.id, pin))} />
        <div className={`mt-5 grid gap-2 ${isMe ? 'grid-cols-2' : ''}`}>
          <Button tone="soft" onClick={names}>
            <Users className="w-4 h-4" /> {t('Someone else')}
          </Button>
          {isMe && (
            <Button tone="outline" onClick={() => setByPassword(true)}>
              <KeyRound className="w-4 h-4" /> {t('Use a password')}
            </Button>
          )}
        </div>
      </CardPage>
    );
  }
  return (
    <CardPage>
      <h1 className="text-xl font-bold text-zinc-950">{t('Who is working?')}</h1>
      <p className="mt-1 text-sm text-zinc-600">{t('Tap your name.')}</p>
      <PeopleGrid people={people} onChoose={choose} />
      <div className="mt-5 space-y-2">
        {!mine && (
          <Button tone="outline" className="w-full" onClick={() => setByPassword(true)}>
            {t('Continue as {name}', { name: pick(me?.user.full_name || me?.user.login_name, me?.user.full_name_km) })}
          </Button>
        )}
        {leave}
      </div>
    </CardPage>
  );
}
