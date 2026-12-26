export type Currency = 'USD' | 'KHR';

/** Cash riel is rounded to the nearest 100, the same as the server (khr_rounding_increment). */
const KHR_STEP = 100;

/** $1,234.50 or 71,100៛ */
export function money(value: number | string, currency: string): string {
  const n = Number(value) || 0;
  if (currency === 'KHR') return `${Math.round(n).toLocaleString('en-US')}៛`;
  const abs = Math.abs(n).toLocaleString('en-US', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  return `${n < 0 ? '-' : ''}$${abs}`;
}

export function roundKhr(value: number): number {
  return Math.floor(Number((value / KHR_STEP).toFixed(6)) + 0.5) * KHR_STEP;
}

/** Keeps what a person may type for this currency: riel has no decimals, dollars have two. */
export function cleanAmount(text: string, currency: Currency): string {
  if (currency === 'KHR') return text.replace(/\D/g, '').replace(/^0+(?=\d)/, '');
  const [whole = '', ...rest] = text.replace(/[^\d.]/g, '').split('.');
  const head = whole.replace(/^0+(?=\d)/, '');
  return rest.length ? `${head || '0'}.${rest.join('').slice(0, 2)}` : head;
}

/** Adds thousands separators to an amount that is still being typed ("1234." stays "1,234."). */
export function groupAmount(raw: string): string {
  const [whole, decimals] = raw.split('.');
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ',');
  return decimals === undefined ? grouped : `${grouped}.${decimals}`;
}
