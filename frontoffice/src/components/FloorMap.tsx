'use client';

import { RotateCw } from 'lucide-react';
import { useRef, useState, type CSSProperties, type ReactNode } from 'react';
import { put } from '../lib/api';
import { useApp } from '../lib/app';
import { chairs, depthOf, kindOf, moveTo, placeTables, reshape, ROOM_WIDTH, STEP, touching, turn, type Kind } from '../lib/floorMap';
import { useI18n } from '../lib/i18n';
import type { BoardTable, Place } from '../lib/types';
import { useBusy } from '../lib/useBusy';
import { Button, Choice, Modal, Notice } from './ui/kit';

/** A room seen from above, with chairs. The tables on top come from `children`. */
function Room({ depth, tables, places, grid, children }: { depth: number; tables: BoardTable[]; places: Record<string, Place>; grid?: boolean; children: ReactNode }) {
  return (
    // Phones scroll sideways, so the tables stay large enough to tap
    <div className="overflow-x-auto rounded-2xl border border-zinc-200 bg-white shadow-2xs">
      <div className={`relative min-w-[680px] ${grid ? 'pos-room-grid' : ''}`} style={{ aspectRatio: `${ROOM_WIDTH} / ${depth}` }}>
        {tables.flatMap((tb) =>
          chairs(places[tb.id], tb.seats).map((c, i) => (
            <span
              key={`${tb.id}-${i}`}
              aria-hidden="true"
              className="absolute w-[2.8%] aspect-square rounded-full bg-zinc-300 -translate-x-1/2 -translate-y-1/2"
              style={{ left: `${(c.x / ROOM_WIDTH) * 100}%`, top: `${(c.y / depth) * 100}%` }}
            />
          )),
        )}
        {children}
      </div>
    </div>
  );
}

const spot = (p: Place, depth: number): CSSProperties => ({
  left: `${(p.x / ROOM_WIDTH) * 100}%`,
  top: `${(p.y / depth) * 100}%`,
  width: `${(p.w / ROOM_WIDTH) * 100}%`,
  height: `${(p.h / depth) * 100}%`,
  borderRadius: p.shape === 'round' ? '50%' : undefined,
});

/** One area with every table where it stands. */
export function FloorMap({ tables, children }: { tables: BoardTable[]; children: (table: BoardTable, style: CSSProperties) => ReactNode }) {
  const places = placeTables(tables);
  const depth = depthOf(Object.values(places), 210, 40);
  return (
    <Room depth={depth} tables={tables} places={places}>
      {tables.map((tb) => children(tb, spot(places[tb.id], depth)))}
    </Room>
  );
}

const ARROWS: Record<string, [number, number]> = { ArrowLeft: [-STEP, 0], ArrowRight: [STEP, 0], ArrowUp: [0, -STEP], ArrowDown: [0, STEP] };

/** Drag the tables to where they stand in the room. */
export function ArrangeModal({ tables, onClose }: { tables: BoardTable[]; onClose: () => void }) {
  const { act } = useApp();
  const { t, pick } = useI18n();
  const { run, is } = useBusy();
  const [draft, setDraft] = useState(() => placeTables(tables));
  const [selected, setSelected] = useState<string | null>(null);
  const [changed, setChanged] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const drag = useRef<{ id: string; dx: number; dy: number; scale: number; left: number; top: number } | null>(null);

  // Another tablet may add or remove a table meanwhile
  const free = placeTables(tables);
  const places = Object.fromEntries(tables.map((tb) => [tb.id, draft[tb.id] ?? free[tb.id]]));
  const depth = depthOf(Object.values(places), 700, 170);
  const area = tables[0].area;
  const current = selected ? places[selected] : undefined;
  const label = tables.find((tb) => tb.id === selected)?.label;
  const onTop = new Set(tables.filter((a) => tables.some((b) => a.id !== b.id && touching(places[a.id], places[b.id]))).map((tb) => tb.id));

  const change = (id: string, place: Place) => {
    setDraft((d) => ({ ...d, [id]: place }));
    setChanged(true);
    setLeaving(false);
  };
  const leave = () => (changed && !leaving ? setLeaving(true) : onClose());
  const save = async () => {
    if (await act(() => put(`/areas/${area.id}/map`, { places }), t('Map saved'))) onClose();
  };

  return (
    <Modal
      full
      title={t('Arrange tables · {area}', { area: pick(area.name, area.name_km) })}
      subtitle={t('Drag each table to where it stands in the room.')}
      onClose={leave}
      footer={
        <div className="flex items-center justify-end gap-2 flex-wrap">
          {(leaving || onTop.size > 0) && (
            <div className="flex-1 min-w-[220px]">
              <Notice tone={leaving ? 'warn' : 'bad'}>{t(leaving ? 'Your changes are not saved.' : 'Some tables are on top of each other. Move the red ones apart.')}</Notice>
            </div>
          )}
          <Button tone={leaving ? 'danger' : 'outline'} onClick={leave}>
            {t(leaving ? 'Leave without saving' : 'Cancel')}
          </Button>
          <Button busy={is('save')} disabled={onTop.size > 0} onClick={() => void run('save', 'save', save)}>
            {t('Save map')}
          </Button>
        </div>
      }
    >
      <div className="max-w-[1100px] mx-auto space-y-3">
        <div className="min-h-[46px] flex items-center gap-3 flex-wrap">
          {selected && current ? (
            <>
              <strong className="text-lg">{label}</strong>
              <Choice<Kind>
                label={t('Shape')}
                value={kindOf(current)}
                onChange={(kind) => kind !== kindOf(current) && change(selected, reshape(current, kind))}
                options={[
                  { value: 'square', label: t('Square') },
                  { value: 'round', label: t('Round') },
                  { value: 'long', label: t('Long') },
                ]}
              />
              {kindOf(current) === 'long' && (
                <Button tone="outline" onClick={() => change(selected, turn(current))}>
                  <RotateCw className="w-4 h-4" /> {t('Turn')}
                </Button>
              )}
            </>
          ) : (
            <p className="text-sm text-zinc-600">{t('Tap a table to change its shape.')}</p>
          )}
        </div>
        <Room depth={depth} tables={tables} places={places} grid>
          {tables.map((tb) => (
            <button
              key={tb.id}
              type="button"
              aria-pressed={tb.id === selected}
              aria-label={`${tb.label}, ${t('{count} seats', { count: tb.seats })}`}
              style={spot(places[tb.id], depth)}
              className={`absolute touch-none select-none cursor-grab active:cursor-grabbing rounded-2xl border-2 flex flex-col items-center justify-center focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-800 ${
                onTop.has(tb.id) ? 'border-red-500 bg-red-50 text-red-900' : tb.id === selected ? 'border-brand-800 bg-brand-50 text-brand-950' : 'border-zinc-400 bg-white text-zinc-900'
              }`}
              onClick={() => setSelected(tb.id)}
              onPointerDown={(e) => {
                if (e.button !== 0) return;
                e.currentTarget.setPointerCapture(e.pointerId);
                setSelected(tb.id);
                const room = e.currentTarget.parentElement!.getBoundingClientRect();
                const scale = ROOM_WIDTH / room.width;
                drag.current = { id: tb.id, scale, left: room.left, top: room.top, dx: (e.clientX - room.left) * scale - places[tb.id].x, dy: (e.clientY - room.top) * scale - places[tb.id].y };
              }}
              onPointerMove={(e) => {
                const d = drag.current;
                if (d?.id !== tb.id) return;
                const to = moveTo(places[tb.id], (e.clientX - d.left) * d.scale - d.dx, (e.clientY - d.top) * d.scale - d.dy);
                if (to.x !== places[tb.id].x || to.y !== places[tb.id].y) change(tb.id, to);
              }}
              onPointerUp={() => (drag.current = null)}
              onPointerCancel={() => (drag.current = null)}
              onKeyDown={(e) => {
                const by = ARROWS[e.key];
                if (!by) return;
                e.preventDefault();
                setSelected(tb.id);
                change(tb.id, moveTo(places[tb.id], places[tb.id].x + by[0], places[tb.id].y + by[1]));
              }}
            >
              <span className="text-xl font-bold leading-none">{tb.label}</span>
              <span className="mt-1 text-xs text-zinc-500">{t('{count} seats', { count: tb.seats })}</span>
            </button>
          ))}
        </Room>
      </div>
    </Modal>
  );
}
