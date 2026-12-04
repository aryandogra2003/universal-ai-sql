import { useMemo, useState } from 'react'

/**
 * Single-series charts for query results. One validated hue (no legend: the title names
 * the measure), thin marks with rounded data-ends, recessive grid, hover tooltips.
 * The results table below the chart is the accessible table view.
 */

const SERIES = '#257de0' // categorical slot 1 (validated reference palette)
const GRID = '#e2e8f0'
const MAX_BARS = 25

type Point = { label: string; value: number }
export type ChartSpec = { type: 'bar' | 'line' | 'pie' | 'none'; x: string; y: string }

export function ResultChart({ spec, columns, rows }: { spec: ChartSpec; columns: string[]; rows: unknown[][] }) {
  const points = useMemo(() => toPoints(spec, columns, rows), [spec, columns, rows])
  if (spec.type === 'none' || points.length < 2) return null

  const title = `${humanize(spec.y)} by ${humanize(spec.x)}`
  return (
    <figure className="rounded-xl border border-slate-200 bg-white p-4">
      <figcaption className="mb-3 text-sm font-medium text-slate-800">
        {title}
        {spec.type === 'pie' && <span className="font-normal text-slate-500"> · share of total</span>}
      </figcaption>
      {spec.type === 'line' ? (
        <LineChart points={points} yLabel={humanize(spec.y)} />
      ) : (
        // Parts of a whole are compared more accurately as ranked bars than as a pie.
        <BarChart points={points} share={spec.type === 'pie'} yLabel={humanize(spec.y)} />
      )}
      {spec.type !== 'line' && rows.length > MAX_BARS && (
        <p className="mt-2 text-xs text-slate-500">Showing the first {MAX_BARS} of {rows.length} rows.</p>
      )}
    </figure>
  )
}

function toPoints(spec: ChartSpec, columns: string[], rows: unknown[][]): Point[] {
  const xi = columns.indexOf(spec.x)
  const yi = columns.indexOf(spec.y)
  if (xi < 0 || yi < 0) return []
  return rows
    .map((r) => ({ label: String(r[xi] ?? '∅'), value: Number(r[yi]) }))
    .filter((p) => Number.isFinite(p.value))
}

// --- Bars (horizontal: long category labels stay readable) -------------------------

function BarChart({ points, share, yLabel }: { points: Point[]; share: boolean; yLabel: string }) {
  const shown = points.slice(0, MAX_BARS)
  const total = points.reduce((sum, p) => sum + p.value, 0)
  const max = Math.max(...shown.map((p) => p.value), 0)
  const min = Math.min(...shown.map((p) => p.value), 0)
  const span = max - min || 1
  const [hover, setHover] = useState<number | null>(null)

  const format = (v: number) => (share && total ? `${((100 * v) / total).toFixed(1)}%` : formatNumber(v))

  return (
    <div role="img" aria-label={`Bar chart of ${yLabel}`} className="flex flex-col gap-[2px]">
      {shown.map((p, i) => {
        const width = (Math.abs(p.value) / span) * 100
        const offset = p.value < 0 ? ((p.value - min) / span) * 100 : (-min / span) * 100
        return (
          <div
            key={i}
            className="grid grid-cols-[minmax(6rem,28%)_1fr_auto] items-center gap-3 rounded px-1 py-0.5"
            style={{ background: hover === i ? '#f1f5f9' : undefined }}
            onMouseEnter={() => setHover(i)}
            onMouseLeave={() => setHover(null)}
            title={`${p.label}: ${formatNumber(p.value)}${share && total ? ` (${format(p.value)})` : ''}`}
          >
            <span className="truncate text-xs text-slate-700">{p.label}</span>
            <div className="relative h-4">
              <div
                className="absolute top-0 h-4"
                style={{
                  left: `${offset}%`,
                  width: `${Math.max(width, 0.5)}%`,
                  background: SERIES,
                  borderRadius: p.value < 0 ? '4px 0 0 4px' : '0 4px 4px 0', // rounded data-end only
                }}
              />
            </div>
            <span className="w-16 text-right text-xs tabular-nums text-slate-600">{format(p.value)}</span>
          </div>
        )
      })}
    </div>
  )
}

// --- Line (time series) ------------------------------------------------------------

const W = 640
const H = 220
const PAD = { top: 12, right: 16, bottom: 28, left: 56 }

function LineChart({ points, yLabel }: { points: Point[]; yLabel: string }) {
  const [hover, setHover] = useState<number | null>(null)
  const values = points.map((p) => p.value)
  const lo = Math.min(0, ...values)
  const hi = Math.max(...values)
  const ticks = niceTicks(lo, hi, 4)
  const yMin = ticks[0]
  const yMax = ticks[ticks.length - 1] || 1
  const innerW = W - PAD.left - PAD.right
  const innerH = H - PAD.top - PAD.bottom
  const x = (i: number) => PAD.left + (points.length === 1 ? innerW / 2 : (i / (points.length - 1)) * innerW)
  const y = (v: number) => PAD.top + innerH - ((v - yMin) / (yMax - yMin || 1)) * innerH
  const path = points.map((p, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(p.value).toFixed(1)}`).join(' ')
  const labelEvery = Math.max(1, Math.ceil(points.length / 8))

  const onMove = (e: React.MouseEvent<SVGRectElement>) => {
    const box = e.currentTarget.getBoundingClientRect()
    const rel = ((e.clientX - box.left) / box.width) * innerW
    setHover(Math.round((rel / innerW) * (points.length - 1)))
  }
  const h = hover !== null ? points[hover] : null

  return (
    <div className="relative">
      <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full" role="img" aria-label={`Line chart of ${yLabel}`}>
        {ticks.map((t) => (
          <g key={t}>
            <line x1={PAD.left} x2={W - PAD.right} y1={y(t)} y2={y(t)} stroke={GRID} strokeWidth={1} />
            <text x={PAD.left - 8} y={y(t)} textAnchor="end" dominantBaseline="middle" className="fill-slate-500 text-[10px]">
              {formatNumber(t)}
            </text>
          </g>
        ))}
        {points.map((p, i) =>
          i % labelEvery === 0 ? (
            <text key={i} x={x(i)} y={H - 8} textAnchor="middle" className="fill-slate-500 text-[10px]">
              {shortLabel(p.label)}
            </text>
          ) : null,
        )}
        <path d={path} fill="none" stroke={SERIES} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
        {h && hover !== null && (
          <g>
            <line x1={x(hover)} x2={x(hover)} y1={PAD.top} y2={PAD.top + innerH} stroke="#94a3b8" strokeWidth={1} />
            <circle cx={x(hover)} cy={y(h.value)} r={4} fill={SERIES} stroke="#fff" strokeWidth={2} />
          </g>
        )}
        <rect
          x={PAD.left}
          y={PAD.top}
          width={innerW}
          height={innerH}
          fill="transparent"
          onMouseMove={onMove}
          onMouseLeave={() => setHover(null)}
        />
      </svg>
      {h && hover !== null && (
        <div
          className="pointer-events-none absolute top-0 rounded-md border border-slate-200 bg-white px-2 py-1 text-xs shadow-sm"
          style={{ left: `${(x(hover) / W) * 100}%`, transform: 'translateX(-50%)' }}
        >
          <div className="text-slate-500">{h.label}</div>
          <div className="font-medium tabular-nums text-slate-900">{formatNumber(h.value)}</div>
        </div>
      )}
    </div>
  )
}

function niceTicks(lo: number, hi: number, count: number): number[] {
  if (hi === lo) hi = lo + 1
  const raw = (hi - lo) / count
  const mag = 10 ** Math.floor(Math.log10(raw))
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw) ?? raw
  const start = Math.floor(lo / step) * step
  const ticks: number[] = []
  // Keep adding ticks until one reaches the maximum, so no data point is above the scale.
  for (let i = 0; i < 50; i++) {
    const v = Number((start + i * step).toFixed(10))
    ticks.push(v)
    if (v >= hi) break
  }
  return ticks
}

function formatNumber(v: number): string {
  return Math.abs(v) >= 10_000
    ? new Intl.NumberFormat(undefined, { notation: 'compact', maximumFractionDigits: 1 }).format(v)
    : new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 }).format(v)
}

function shortLabel(label: string): string {
  // ISO timestamps -> date part; long labels truncated.
  const iso = label.match(/^(\d{4}-\d{2}(-\d{2})?)/)
  if (iso) return iso[1]
  return label.length > 12 ? `${label.slice(0, 11)}…` : label
}

function humanize(column: string): string {
  const s = column.replace(/_/g, ' ').trim()
  return s.charAt(0).toUpperCase() + s.slice(1)
}
