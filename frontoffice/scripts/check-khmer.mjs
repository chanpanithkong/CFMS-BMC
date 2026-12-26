// Finds phrases on the screens that have no Khmer text, and Khmer text that no screen uses.
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

const files = (dir) => readdirSync(dir, { withFileTypes: true }).flatMap((e) => (e.isDirectory() ? files(join(dir, e.name)) : [join(dir, e.name)]));
const STRING = /'((?:[^'\\\n]|\\.)*)'/g;
const used = new Map();
const use = (text, file) => /[A-Za-z]/.test(text) && used.set(text, file);

for (const file of files('src').filter((f) => /\.tsx?$/.test(f) && !f.endsWith('km.ts'))) {
  const src = readFileSync(file, 'utf8');
  // t('...') and t(condition ? '...' : '...'): every string in the first argument that is not part of a comparison
  for (const call of src.matchAll(/(?<![\w.])t\(/g)) {
    const start = call.index + call[0].length;
    let depth = 0;
    let end = start;
    let quote = false;
    for (; end < src.length; end++) {
      const c = src[end];
      if (c === "'" && src[end - 1] !== '\\') quote = !quote;
      if (quote) continue;
      if ('([{'.includes(c)) depth++;
      else if (')]}'.includes(c) && depth-- === 0) break;
      else if (c === ',' && depth === 0) break;
    }
    const arg = src.slice(start, end);
    for (const m of arg.matchAll(STRING)) {
      const before = arg.slice(0, m.index);
      if (/[=!]==?\s*$/.test(before) || /\w\([^()]*$/.test(before)) continue;
      use(m[1], file);
    }
  }
  // Labels and lists that are translated where they are shown
  for (const m of src.matchAll(/\blabel: '((?:[^'\\\n]|\\.)*)'/g)) use(m[1], file);
  for (const block of src.matchAll(/const (?:ERRORS|LINE_NAMES|ROLE_NAMES|REASONS)\b[^=]*= ([{[][\s\S]*?\n?[}\]]);/g))
    for (const m of block[1].matchAll(STRING)) use(m[1], file);
  for (const m of src.matchAll(/setNotice\('([^']+)'\)/g)) use(m[1], file);
}

const km = readFileSync('src/lib/km.ts', 'utf8');
const known = new Set([...km.matchAll(/^ {2}(?:'((?:[^'\\]|\\.)*)'|(\w+)):/gm)].map((m) => m[1] ?? m[2]));
const SKIP = new Set(['S', 'M', 'L', 'XL', 'English']); // the same in both languages
const FROM_DATA = new Set(['Coffee', 'Beverage', 'Food', 'Bakery', 'Combo']); // menu categories
const missing = [...used].filter(([text]) => !known.has(text) && !SKIP.has(text));
const unused = [...known].filter((text) => !used.has(text) && !FROM_DATA.has(text));
missing.forEach(([text, file]) => console.error(`No Khmer: ${text}  (${file})`));
unused.forEach((text) => console.error(`Not used: ${text}`));
console.log(`${used.size} phrases, ${missing.length} without Khmer, ${unused.length} not used`);
process.exit(missing.length || unused.length ? 1 : 0);
