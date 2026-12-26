/** One colour per menu category, the same on its button and on its items. */
export interface CategoryColor {
  /** Button when chosen, and the edge of an item. */
  solid: string;
  /** Button when not chosen, and the item itself. */
  soft: string;
}

const NAMED: Record<string, CategoryColor> = {
  Coffee: { solid: 'bg-amber-900 text-white', soft: 'bg-amber-100 text-amber-950' },
  Beverage: { solid: 'bg-emerald-700 text-white', soft: 'bg-emerald-100 text-emerald-950' },
  Food: { solid: 'bg-orange-700 text-white', soft: 'bg-orange-100 text-orange-950' },
  Bakery: { solid: 'bg-pink-700 text-white', soft: 'bg-pink-100 text-pink-950' },
  Combo: { solid: 'bg-violet-700 text-white', soft: 'bg-violet-100 text-violet-950' },
};
const OTHERS: CategoryColor[] = [
  { solid: 'bg-sky-700 text-white', soft: 'bg-sky-100 text-sky-950' },
  { solid: 'bg-lime-800 text-white', soft: 'bg-lime-100 text-lime-950' },
  { solid: 'bg-indigo-700 text-white', soft: 'bg-indigo-100 text-indigo-950' },
  { solid: 'bg-rose-700 text-white', soft: 'bg-rose-100 text-rose-950' },
  { solid: 'bg-cyan-800 text-white', soft: 'bg-cyan-100 text-cyan-950' },
];

/** Categories the café adds later get the next free colour, in the order of the menu. */
export function categoryColor(category: string, all: string[]): CategoryColor {
  return NAMED[category] ?? OTHERS[Math.max(0, all.filter((c) => !NAMED[c]).indexOf(category)) % OTHERS.length];
}
