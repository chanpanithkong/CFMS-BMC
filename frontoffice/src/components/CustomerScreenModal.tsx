'use client';

import { MonitorSmartphone, Trash2, Unplug, Upload } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { api, photoUrl, post } from '../lib/api';
import { useApp } from '../lib/app';
import { useI18n } from '../lib/i18n';
import { useSession } from '../lib/session';
import { Spinner, useBusy } from '../lib/useBusy';
import { Button, Modal, Notice } from './ui/kit';

const PAGE = `${process.env.NEXT_PUBLIC_BASE_PATH ?? ''}/customer`;
const PATH = '/front-office/customer-screens';

interface State {
  connected: boolean;
  answering: boolean;
  code_valid: boolean;
}

/** Connects a second display to this till, and holds the café's KHQR picture. */
export function CustomerScreenModal({ screenId, onLink, onClose }: { screenId: string | null; onLink: (id: string | null) => void; onClose: () => void }) {
  const { t, errorText } = useI18n();
  const { can } = useSession();
  const { run, is } = useBusy();
  const [offer, setOffer] = useState<{ id: string; code: string } | null>(null);
  const [state, setState] = useState<State | null>(null);
  const [error, setError] = useState('');

  const newCode = useCallback(async () => {
    try {
      setOffer(await post(PATH));
      setError('');
    } catch (err) {
      setError(errorText(err));
    }
    // The language may change errorText; that needs no new code
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!screenId) void newCode();
  }, [screenId, newCode]);

  const watched = screenId ?? offer?.id;
  useEffect(() => {
    if (!watched) return;
    let stopped = false;
    const look = async () => {
      try {
        const now = await api<State>(`${PATH}/${watched}`);
        if (stopped) return;
        setState(now);
        if (now.connected && !screenId) onLink(watched);
        else if (!now.connected && !now.code_valid) void newCode();
      } catch {
        // The next look tries again
      }
    };
    void look();
    const timer = setInterval(() => void look(), 2000);
    return () => {
      stopped = true;
      clearInterval(timer);
    };
  }, [watched, screenId, onLink, newCode]);

  const disconnect = () =>
    run('off', 'off', async () => {
      try {
        await api(`${PATH}/${screenId}`, { method: 'DELETE' });
        setState(null);
        setOffer(null);
        onLink(null);
      } catch (err) {
        setError(errorText(err));
      }
    });

  return (
    <Modal title={t('Customer screen')} subtitle={t('A second display that shows guests their items, the total and how to pay.')} onClose={onClose}>
      <div className="space-y-5">
        {error && <Notice tone="bad">{error}</Notice>}
        {screenId ? (
          <div className="space-y-3">
            <Notice tone={!state || state.answering ? 'good' : 'warn'}>
              {t(!state || state.answering ? 'The screen is connected to this till.' : 'The screen does not answer. Check that it is on and has Wi-Fi.')}
            </Notice>
            <Button tone="outline" className="w-full" busy={is('off')} onClick={() => void disconnect()}>
              <Unplug className="w-4 h-4" /> {t('Disconnect screen')}
            </Button>
          </div>
        ) : offer ? (
          <div className="space-y-4">
            <div>
              <p className="text-sm font-semibold">{t('Another tablet')}</p>
              <p className="mt-0.5 text-sm text-zinc-600">{t('Open this address on it and type the code. No sign-in is needed.')}</p>
              <div className="mt-2 rounded-xl border border-zinc-200 bg-zinc-50 p-4 text-center">
                <p className="text-sm break-all text-zinc-700">{`${window.location.origin}${PAGE}`}</p>
                {['localhost', '127.0.0.1'].includes(window.location.hostname) && (
                  <p className="mt-1 text-xs font-semibold text-amber-800">{t('On the tablet, use the network address of this computer instead of “localhost”.')}</p>
                )}
                <p className="mt-1 font-mono text-4xl font-bold tabular-nums tracking-wider" aria-label={t('Code')}>
                  {offer.code.slice(0, 4)} {offer.code.slice(4)}
                </p>
                <p className="mt-1 text-xs text-zinc-500">{t('The code works once, for 10 minutes.')}</p>
              </div>
            </div>
            <div>
              <p className="text-sm font-semibold">{t('A second monitor on this computer')}</p>
              <p className="mt-0.5 text-sm text-zinc-600">{t('Open the window, move it to the other monitor and make it full screen.')}</p>
              <Button tone="outline" className="mt-2 w-full" onClick={() => window.open(`${PAGE}#${offer.code}`, 'cfms_customer', 'popup,width=1024,height=700')}>
                <MonitorSmartphone className="w-4 h-4" /> {t('Open window')}
              </Button>
            </div>
          </div>
        ) : (
          !error && <Spinner className="w-6 h-6 mx-auto text-brand-700" />
        )}
        {can('IAM', 'update') && <KhqrPicture onError={setError} />}
      </div>
    </Modal>
  );
}

function KhqrPicture({ onError }: { onError: (text: string) => void }) {
  const { board, refresh } = useApp();
  const { t, errorText } = useI18n();
  const { run, is } = useBusy();
  const picture = board.outlet.khqr_picture;

  const save = (file?: File) =>
    run('khqr', file ? 'up' : 'remove', async () => {
      try {
        const body = file && new FormData();
        if (file) body!.append('file', file);
        await api('/front-office/khqr-picture', { method: file ? 'POST' : 'DELETE', body });
        await refresh();
        onError('');
      } catch (err) {
        onError(errorText(err));
      }
    });

  return (
    <div className="border-t border-zinc-200 pt-4 space-y-2">
      <p className="text-sm font-semibold">{t('KHQR picture of this outlet')}</p>
      <p className="text-sm text-zinc-600">{t('Upload the KHQR code from your bank. Scan it once yourself afterwards: guests pay to this account.')}</p>
      {picture && (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={photoUrl(picture)} alt={t('KHQR picture of this outlet')} className="mx-auto max-h-56 rounded-xl border border-zinc-200" />
      )}
      <div className="flex gap-2">
        {picture && (
          <Button tone="danger" busy={is('khqr', 'remove')} disabled={is('khqr')} onClick={() => void save()}>
            <Trash2 className="w-4 h-4" /> {t('Remove')}
          </Button>
        )}
        <label className={`flex-1 min-h-[42px] rounded-xl border border-zinc-300 hover:bg-zinc-50 text-sm font-semibold inline-flex items-center justify-center gap-2 cursor-pointer focus-within:ring-2 focus-within:ring-brand-800 ${is('khqr') ? 'pointer-events-none opacity-60' : ''}`}>
          {is('khqr', 'up') ? <Spinner /> : <Upload className="w-4 h-4" />} {t(picture ? 'Change picture' : 'Choose a picture')}
          <input
            type="file"
            accept="image/jpeg,image/png,image/webp"
            className="sr-only"
            onChange={(e) => {
              const file = e.target.files?.[0];
              e.target.value = '';
              if (file) void save(file);
            }}
          />
        </label>
      </div>
    </div>
  );
}
