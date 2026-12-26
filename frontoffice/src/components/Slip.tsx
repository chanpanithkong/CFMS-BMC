'use client';

import { createPortal } from 'react-dom';
import { useApp } from '../lib/app';
import { money } from '../lib/currency';
import { useI18n } from '../lib/i18n';
import { useSession } from '../lib/session';
import type { ReceiptSnapshot } from '../lib/types';

export interface SlipDoc extends ReceiptSnapshot {
  /** Empty for a bill that is not paid yet. */
  receipt_no?: string;
  bill_no: string;
  table_label: string | null;
  at: string;
  balance: number;
}

/** The bill or receipt as printed on 80 mm paper, shown as a preview and kept ready for the printer. */
export function Slip({ doc }: { doc: SlipDoc }) {
  return (
    <>
      <div className="border border-zinc-200 rounded-xl p-4 max-w-sm mx-auto bg-white">
        <SlipBody doc={doc} />
      </div>
      {createPortal(
        <div id="fo-print">
          <SlipBody doc={doc} />
        </div>,
        document.body,
      )}
    </>
  );
}

function SlipBody({ doc }: { doc: SlipDoc }) {
  const { board } = useApp();
  const { t, pick } = useI18n();
  const { me } = useSession();
  const row = (label: string, value: string, strong = false) => (
    <div className={`flex justify-between gap-3 ${strong ? 'font-bold text-sm' : ''}`}>
      <span>{label}</span>
      <span className="tabular-nums whitespace-nowrap">{value}</span>
    </div>
  );
  const block = 'border-b border-dashed border-zinc-400 pb-2';
  return (
    <div className="font-mono text-xs text-black space-y-2">
      <div className={`text-center ${block}`}>
        <p className="font-bold text-sm">{pick(me?.tenant?.name, me?.tenant?.name_km)}</p>
        <p>{pick(board.outlet.name, board.outlet.name_km)}</p>
        {board.outlet.address && <p className="text-[11px]">{board.outlet.address}</p>}
        {board.outlet.phone && <p className="text-[11px]">{board.outlet.phone}</p>}
        <p className="mt-1.5 font-bold">{t(doc.receipt_no ? 'Receipt' : 'Bill')}</p>
      </div>
      <div className={block}>
        {doc.receipt_no && row(t('Receipt no.'), doc.receipt_no)}
        {row(t('Bill no.'), doc.bill_no)}
        {doc.table_label ? row(t('Table'), doc.table_label) : doc.pickup_no && row(t('Pickup no.'), doc.pickup_no)}
        {row(t('Time'), new Date(doc.at).toLocaleString('en-GB', { dateStyle: 'short', timeStyle: 'short' }))}
      </div>
      <div className={`${block} space-y-1`}>
        {doc.share_of && <p>{t('Share of bill {bill}', { bill: doc.share_of })}</p>}
        {doc.lines?.map((l, i) => (
          <div key={i}>
            <div className="flex justify-between gap-3">
              <span>
                {l.quantity}× {pick(l.label_en, l.label_km)} {l.size_code}
              </span>
              <span className="tabular-nums">{money(l.net, doc.currency)}</span>
            </div>
            {l.options.length > 0 && <p className="text-[11px] pl-4">+ {l.options.join(', ')}</p>}
          </div>
        ))}
      </div>
      <div className={block}>
        {row(t('Subtotal'), money(doc.subtotal, doc.currency))}
        {Number(doc.discount) > 0 && row(t('Discount'), money(-Number(doc.discount), doc.currency))}
        {Number(doc.service) > 0 && row(t('Service charge'), money(doc.service, doc.currency))}
        {Number(doc.tax) > 0 && row(t('Tax'), money(doc.tax, doc.currency))}
        {row(t('Total'), money(doc.total, doc.currency), true)}
        {board.khr_rate && doc.currency === 'USD' && row(`${t('In riel')} ($1 = ${money(board.khr_rate, 'KHR')})`, money(Number(doc.total) * board.khr_rate, 'KHR'))}
      </div>
      {doc.tenders.map((p, i) => (
        <div key={i}>
          {row(t(p.method === 'cash' ? 'Cash' : p.method === 'qr' ? 'KHQR' : 'Card'), money(p.received, p.currency))}
          {Number(p.change) > 0 && row(t('Change'), money(p.change, p.currency))}
        </div>
      ))}
      {doc.balance > 0 && row(t('Still to pay'), money(doc.balance, doc.currency), true)}
      {doc.receipt_no && <p className="text-center pt-1">{pick(me?.tenant?.receipt_footer_en, me?.tenant?.receipt_footer_km)}</p>}
    </div>
  );
}
