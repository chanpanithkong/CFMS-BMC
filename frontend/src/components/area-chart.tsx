"use client";

import React, { useEffect, useId, useRef, useState } from "react";
import { useAuth } from "@/components/auth-provider";

export interface AreaSeries {
  key: string;
  name: string;
  /** A CSS colour, such as var(--series-1). */
  color: string;
}

export interface AreaPoint {
  /** Short label under the axis. */
  label: string;
  /** Full label in the tooltip and the table. */
  title: string;
  values: Record<string, number>;
}

const HEIGHT = 280;
const PAD = { top: 22, right: 14, bottom: 28, left: 56 };

/** Round axis steps: 1, 2, 2.5 or 5 times a power of ten. */
function axis(min: number, max: number): number[] {
  const raw = (max - min || 1) / 4;
  const power = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((n) => n * power).find((s) => s >= raw) || raw;
  const ticks = [];
  for (let v = Math.floor(min / step) * step; v < max + step; v += step) ticks.push(Number(v.toFixed(6)));
  return ticks;
}

/** Smooth curve that never rises above or falls below its points (monotone cubic). Returns one segment per gap. */
function segments(xs: number[], ys: number[]): string[] {
  const n = xs.length;
  const slope = xs.slice(1).map((x, i) => (ys[i + 1] - ys[i]) / (x - xs[i]));
  const m = xs.map((_, i) => {
    if (i === 0) return slope[0] ?? 0;
    if (i === n - 1) return slope[n - 2] ?? 0;
    const [a, b] = [slope[i - 1], slope[i]];
    return a * b <= 0 ? 0 : (2 * a * b) / (a + b);
  });
  return slope.map((_, i) => {
    const h = (xs[i + 1] - xs[i]) / 3;
    return `C${xs[i] + h},${ys[i] + m[i] * h} ${xs[i + 1] - h},${ys[i + 1] - m[i + 1] * h} ${xs[i + 1]},${ys[i + 1]}`;
  });
}

/** Area chart with a crosshair, one tooltip for all series, and arrow keys. The last point can be a period still running. */
export function AreaChart({
  points,
  series,
  format,
  formatAxis,
  lastIsRunning = false,
  ariaLabel,
}: {
  points: AreaPoint[];
  series: AreaSeries[];
  format: (v: number) => string;
  formatAxis: (v: number) => string;
  lastIsRunning?: boolean;
  ariaLabel: string;
}) {
  const { tr } = useAuth();
  const id = useId().replace(/:/g, "");
  const box = useRef<HTMLDivElement | null>(null);
  const [width, setWidth] = useState(0);
  const [at, setAt] = useState<number | null>(null);

  useEffect(() => {
    if (!box.current) return;
    const seen = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width));
    seen.observe(box.current);
    return () => seen.disconnect();
  }, []);
  useEffect(() => setAt(null), [points]);

  const all = points.flatMap((p) => series.map((s) => p.values[s.key] || 0));
  const ticks = axis(Math.min(0, ...all), Math.max(1, ...all));
  const [low, high] = [ticks[0], ticks[ticks.length - 1]];
  const plotW = Math.max(0, width - PAD.left - PAD.right);
  const plotH = HEIGHT - PAD.top - PAD.bottom;
  const x = (i: number) => PAD.left + (points.length < 2 ? plotW / 2 : (i / (points.length - 1)) * plotW);
  const y = (v: number) => PAD.top + plotH - ((v - low) / (high - low)) * plotH;
  const xs = points.map((_, i) => x(i));

  const every = Math.max(1, Math.ceil(points.length / Math.max(1, Math.floor(plotW / 64))));
  const main = series[0];
  const peak = points.reduce((best, p, i) => (p.values[main.key] > points[best].values[main.key] ? i : best), 0);
  const hit = at !== null ? points[at] : null;

  const move = (e: React.PointerEvent) => {
    const left = e.clientX - (box.current?.getBoundingClientRect().left || 0) - PAD.left;
    setAt(Math.min(points.length - 1, Math.max(0, Math.round((left / (plotW || 1)) * (points.length - 1)))));
  };
  const key = (e: React.KeyboardEvent) => {
    if (e.key === "Escape") return setAt(null);
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    e.preventDefault();
    const from = at ?? points.length - (e.key === "ArrowLeft" ? 0 : 1);
    setAt(Math.min(points.length - 1, Math.max(0, from + (e.key === "ArrowLeft" ? -1 : 1))));
  };

  return (
    <div
      ref={box}
      role="group"
      tabIndex={0}
      aria-label={ariaLabel}
      onPointerMove={move}
      onPointerDown={move}
      onPointerLeave={() => setAt(null)}
      onKeyDown={key}
      onBlur={() => setAt(null)}
      className="relative w-full rounded-lg"
      style={{ height: HEIGHT }}
    >
      {width > 0 ? (
        <svg width={width} height={HEIGHT} aria-hidden className="block overflow-visible">
          <defs>
            {series.map((s) => (
              <linearGradient key={s.key} id={`${id}-${s.key}`} x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor={s.color} stopOpacity={0.24} />
                <stop offset="100%" stopColor={s.color} stopOpacity={0.02} />
              </linearGradient>
            ))}
          </defs>
          {ticks.map((t) => (
            <g key={t}>
              <line x1={PAD.left} x2={width - PAD.right} y1={y(t)} y2={y(t)} stroke="var(--border)" strokeOpacity={t === 0 ? 1 : 0.6} />
              <text x={PAD.left - 10} y={y(t)} dy="0.32em" textAnchor="end" className="fill-muted-foreground text-[11px] tabular-nums">
                {formatAxis(t)}
              </text>
            </g>
          ))}
          {points.map((p, i) =>
            (points.length - 1 - i) % every === 0 ? (
              <text
                key={p.title}
                x={xs[i]}
                y={HEIGHT - 8}
                textAnchor={i === points.length - 1 ? "end" : i === 0 ? "start" : "middle"}
                dx={i === points.length - 1 ? 10 : i === 0 ? -10 : 0}
                className="fill-muted-foreground text-[11px]"
              >
                {p.label}
              </text>
            ) : null
          )}
          {series.map((s) => {
            const ys = points.map((p) => y(p.values[s.key] || 0));
            const parts = segments(xs, ys);
            const solid = lastIsRunning ? parts.slice(0, -1) : parts;
            const last = points.length - 1;
            return (
              <g key={s.key} fill="none" stroke={s.color} strokeWidth={2} strokeLinecap="round" strokeLinejoin="round">
                <path d={`M${xs[0]},${ys[0]}${parts.join("")}L${xs[last]},${y(0)}L${xs[0]},${y(0)}Z`} fill={`url(#${id}-${s.key})`} stroke="none" />
                <path d={`M${xs[0]},${ys[0]}${solid.join("")}`} />
                {lastIsRunning && last > 0 ? <path d={`M${xs[last - 1]},${ys[last - 1]}${parts[last - 1]}`} strokeDasharray="2 5" /> : null}
              </g>
            );
          })}
          {at === null && points[peak].values[main.key] > 0 ? (
            <g>
              <circle cx={xs[peak]} cy={y(points[peak].values[main.key])} r={4} fill={main.color} stroke="var(--card)" strokeWidth={2} />
              <text
                x={Math.min(Math.max(xs[peak], PAD.left + 24), width - PAD.right - 24)}
                y={y(points[peak].values[main.key]) - 10}
                textAnchor="middle"
                className="fill-foreground text-[11px] font-semibold"
              >
                {format(points[peak].values[main.key])}
              </text>
            </g>
          ) : null}
          {hit && at !== null ? (
            <g>
              <line x1={xs[at]} x2={xs[at]} y1={PAD.top} y2={PAD.top + plotH} stroke="var(--muted-foreground)" strokeOpacity={0.5} />
              {series.map((s) => (
                <circle key={s.key} cx={xs[at]} cy={y(hit.values[s.key] || 0)} r={4.5} fill={s.color} stroke="var(--card)" strokeWidth={2} />
              ))}
            </g>
          ) : null}
        </svg>
      ) : null}
      {hit && at !== null ? (
        <div
          role="status"
          className="pointer-events-none absolute top-2 z-10 min-w-40 rounded-lg border border-border bg-popover px-3 py-2 text-xs text-popover-foreground shadow-lg"
          style={xs[at] > width / 2 ? { right: width - xs[at] + 12 } : { left: xs[at] + 12 }}
        >
          <p className="khmer-safe mb-1 whitespace-nowrap font-medium text-muted-foreground">
            {hit.title}
            {lastIsRunning && at === points.length - 1 ? ` · ${tr("so far")}` : ""}
          </p>
          {series.map((s) => (
            <p key={s.key} className="flex items-center gap-2 whitespace-nowrap py-0.5">
              <span className="h-0.5 w-3 shrink-0 rounded-full" style={{ background: s.color }} />
              <span className="tabular-nums text-sm font-semibold text-foreground">{format(hit.values[s.key] || 0)}</span>
              <span className="khmer-safe ml-auto pl-2 text-muted-foreground">{s.name}</span>
            </p>
          ))}
        </div>
      ) : null}
    </div>
  );
}
