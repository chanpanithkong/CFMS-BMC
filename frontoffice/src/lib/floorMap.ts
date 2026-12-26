import type { BoardTable, Place } from './types';

/** An area is drawn this wide, whatever the screen; the server knows the same numbers. */
export const ROOM_WIDTH = 1000;
const ROOM_DEPTH = 2000;
export const STEP = 10;
const SQUARE = 130;
const LONG = 240;
const EDGE = 40;
const GAP = 50;

export type Kind = 'square' | 'round' | 'long';
export const kindOf = (p: Place): Kind => (p.shape === 'round' ? 'round' : p.w === p.h ? 'square' : 'long');

const clamp = (value: number, max: number) => Math.max(0, Math.min(max, Math.round(value / STEP) * STEP));
export const moveTo = (p: Place, x: number, y: number): Place => ({ ...p, x: clamp(x, ROOM_WIDTH - p.w), y: clamp(y, ROOM_DEPTH - p.h) });
export const reshape = (p: Place, kind: Kind): Place =>
  moveTo({ ...p, w: kind === 'long' ? LONG : SQUARE, h: SQUARE, shape: kind === 'round' ? 'round' : 'rect' }, p.x, p.y);
export const turn = (p: Place): Place => moveTo({ ...p, w: p.h, h: p.w }, p.x, p.y);

export const touching = (a: Place, b: Place, gap = 0) => a.x < b.x + b.w + gap && b.x < a.x + a.w + gap && a.y < b.y + b.h + gap && b.y < a.y + a.h + gap;

/** A place for every table: its own one, or the first free spot for tables nobody arranged yet. */
export function placeTables(tables: BoardTable[]): Record<string, Place> {
  const places: Record<string, Place> = {};
  for (const tb of tables) if (tb.place) places[tb.id] = tb.place;
  for (const tb of tables) {
    if (tb.place) continue;
    const spot: Place = { x: EDGE, y: EDGE, w: SQUARE, h: SQUARE, shape: 'rect' };
    while (spot.y + SQUARE < ROOM_DEPTH && Object.values(places).some((p) => touching(spot, p, GAP))) {
      spot.x += SQUARE + GAP;
      if (spot.x + SQUARE + EDGE > ROOM_WIDTH) {
        spot.x = EDGE;
        spot.y += SQUARE + GAP;
      }
    }
    places[tb.id] = moveTo(spot, spot.x, spot.y);
  }
  return places;
}

export const depthOf = (places: Place[], least: number, room: number) => Math.min(ROOM_DEPTH, Math.max(least, ...places.map((p) => p.y + p.h + room)));

/** The middle of each chair, just outside the edge of the table. */
export function chairs(p: Place, seats: number): { x: number; y: number }[] {
  const n = Math.min(seats, 12);
  const out = 6;
  if (p.shape === 'round') {
    return Array.from({ length: n }, (_, i) => {
      const angle = (i / n) * 2 * Math.PI - Math.PI / 2;
      return { x: p.x + p.w / 2 + Math.cos(angle) * (p.w / 2 + out), y: p.y + p.h / 2 + Math.sin(angle) * (p.h / 2 + out) };
    });
  }
  // The two long sides first; the short ones get a chair when there are enough guests
  const wide = p.w >= p.h;
  const ends = p.w === p.h ? Math.min(2, Math.max(0, n - 2)) : n >= 6 ? 2 : 0;
  const first = Math.ceil((n - ends) / 2);
  const along = (count: number, far: boolean) =>
    Array.from({ length: count }, (_, i) => {
      const at = (i + 1) / (count + 1);
      return wide ? { x: p.x + p.w * at, y: far ? p.y + p.h + out : p.y - out } : { x: far ? p.x + p.w + out : p.x - out, y: p.y + p.h * at };
    });
  const short = [
    wide ? { x: p.x - out, y: p.y + p.h / 2 } : { x: p.x + p.w / 2, y: p.y - out },
    wide ? { x: p.x + p.w + out, y: p.y + p.h / 2 } : { x: p.x + p.w / 2, y: p.y + p.h + out },
  ];
  return [...along(first, false), ...along(n - ends - first, true), ...short.slice(0, ends)];
}
