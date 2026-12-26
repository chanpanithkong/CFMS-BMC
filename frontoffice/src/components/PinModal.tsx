'use client';

import { useState, type FormEvent } from 'react';
import { useI18n } from '../lib/i18n';
import { useSession } from '../lib/session';
import { useBusy } from '../lib/useBusy';
import { PIN_LENGTH } from './PinPad';
import { Button, Field, inputClass, Modal, Notice } from './ui/kit';

/** Sets, changes or removes the PIN of the signed-in person. */
export function PinModal({ onClose, onDone }: { onClose: () => void; onDone: (text: string) => void }) {
  const { t, errorText } = useI18n();
  const { me, setPin, removePin, forgetDevice } = useSession();
  const { run, is } = useBusy();
  const [password, setPassword] = useState('');
  const [pin, setPinText] = useState('');
  const [again, setAgain] = useState('');
  const [error, setError] = useState('');
  const hasPin = Boolean(me?.pin?.set);

  const act = (action: string, fn: () => Promise<unknown>, done: string) =>
    run('pin', action, async () => {
      setError('');
      try {
        await fn();
        onDone(done);
        onClose();
      } catch (err) {
        setError(errorText(err));
      }
    });
  const save = (e: FormEvent) => {
    e.preventDefault();
    if (pin !== again) return setError(t('The two PINs are not the same.'));
    void act('save', () => setPin(password, pin), t('Your PIN is saved. Use it on this device from now on.'));
  };
  const digits = (value: string) => value.replace(/\D/g, '').slice(0, PIN_LENGTH);
  const pinInput = { type: 'password', inputMode: 'numeric' as const, autoComplete: 'off', required: true, minLength: PIN_LENGTH, className: `${inputClass} text-center text-2xl tracking-[0.4em]` };

  return (
    <Modal title={t(hasPin ? 'Change my PIN' : 'Set my PIN')} onClose={onClose}>
      <form onSubmit={save} className="space-y-4">
        <p className="text-sm text-zinc-600">
          {t('Tap your name and type {count} digits instead of your password. The PIN works only on devices where you have signed in with your password.', { count: PIN_LENGTH })}
        </p>
        <Field label={t('Your password')}>
          <input className={inputClass} type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label={t('New PIN')}>
            <input {...pinInput} value={pin} onChange={(e) => setPinText(digits(e.target.value))} />
          </Field>
          <Field label={t('New PIN again')}>
            <input {...pinInput} value={again} onChange={(e) => setAgain(digits(e.target.value))} />
          </Field>
        </div>
        {error && <Notice tone="bad">{error}</Notice>}
        <Button type="submit" big className="w-full" busy={is('pin', 'save')} disabled={is('pin')}>
          {t('Save PIN')}
        </Button>
        {hasPin && (
          <div className="grid sm:grid-cols-2 gap-2">
            <Button tone="outline" busy={is('pin', 'forget')} disabled={is('pin')} onClick={() => void act('forget', forgetDevice, t('Your name is no longer on this device.'))}>
              {t('Take my name off this device')}
            </Button>
            <Button tone="danger" busy={is('pin', 'remove')} disabled={is('pin')} onClick={() => void act('remove', removePin, t('Your PIN is removed.'))}>
              {t('Remove my PIN')}
            </Button>
          </div>
        )}
      </form>
    </Modal>
  );
}
