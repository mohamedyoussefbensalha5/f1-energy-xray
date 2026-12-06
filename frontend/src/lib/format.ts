// Formatting and data-shaping helpers (pure functions, unit-tested).
import type { EnergyState, TraceColumns } from '../api/types'

export const STATE_ORDER: EnergyState[] = ['deploy', 'harvest_ft', 'ice_only', 'brake_part']

// Spec palette (EX-VIS) for deploy / harvest. On the dark UI the two greys swap their
// lightness so that "not observed" recedes, as #c7c7c7 does on the white PNG figures.
export const STATE_COLORS: Record<EnergyState, string> = {
  deploy: '#1f9e5a',
  harvest_ft: '#d62728',
  ice_only: '#a3aab8',
  brake_part: '#4a5468',
}

/** Round distance ticks: every 1000 m for a full lap, 500 m for short traces. */
export function distanceTicks(maxDist: number): number[] {
  const step = maxDist > 3000 ? 1000 : maxDist > 800 ? 500 : 100
  const ticks: number[] = []
  for (let d = 0; d <= maxDist + 1e-6; d += step) ticks.push(d)
  return ticks
}

export const STATE_LABELS: Record<EnergyState, string> = {
  deploy: 'Deploy',
  harvest_ft: 'Harvest at full throttle',
  ice_only: 'ICE only',
  brake_part: 'Braking / part throttle (not observed)',
}

export const DRIVER_COLORS = ['#0072B2', '#E69F00', '#009E73', '#CC79A7', '#56B4E9', '#D55E00']

export function fmt(value: number | null | undefined, digits = 2, unit = ''): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—'
  return `${value.toFixed(digits)}${unit ? ` ${unit}` : ''}`
}

export function fmtRange(lo: number | null | undefined, hi: number | null | undefined, digits = 2,
  unit = ''): string {
  if (lo == null || hi == null || !Number.isFinite(lo) || !Number.isFinite(hi)) return '—'
  return `${lo.toFixed(digits)}–${hi.toFixed(digits)}${unit ? ` ${unit}` : ''}`
}

export function fmtLapTime(seconds: number | null | undefined): string {
  if (seconds == null || !Number.isFinite(seconds)) return '—'
  const m = Math.floor(seconds / 60)
  const s = seconds - 60 * m
  return m > 0 ? `${m}:${s.toFixed(3).padStart(6, '0')}` : s.toFixed(3)
}

export function fmtDate(iso: string | null | undefined): string {
  if (!iso) return '—'
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? '—' : d.toLocaleString()
}

export interface XrayPoint {
  dist: number
  v: number
  p: number | null
  band: [number, number] | null
  throttle: number
  brake: number
  state: EnergyState
  // speed split per state so each segment gets its own colour
  v_deploy: number | null
  v_harvest_ft: number | null
  v_ice_only: number | null
  v_brake_part: number | null
}

/**
 * Turn column arrays into chart rows. The speed is copied into one series per state; a
 * point that starts a new state is also written into the previous state's series so the
 * coloured segments join without gaps.
 */
export function toXrayPoints(c: TraceColumns): XrayPoint[] {
  const n = c.dist.length
  const rows: XrayPoint[] = []
  for (let i = 0; i < n; i++) {
    const lo = c.p_lo_kw[i]
    const hi = c.p_hi_kw[i]
    const row: XrayPoint = {
      dist: c.dist[i],
      v: c.v[i],
      p: c.p_elec_kw[i],
      band: lo != null && hi != null ? [lo, hi] : null,
      throttle: c.throttle[i],
      brake: c.brake[i] ? 100 : 0,
      state: c.state[i],
      v_deploy: null,
      v_harvest_ft: null,
      v_ice_only: null,
      v_brake_part: null,
    }
    row[`v_${c.state[i]}`] = c.v[i]
    if (i > 0 && c.state[i - 1] !== c.state[i]) row[`v_${c.state[i - 1]}`] = c.v[i]
    rows.push(row)
  }
  return rows
}

export interface MapSegment {
  state: EnergyState
  points: string
}

/** Split the X/Y path into polylines of constant state, in SVG coordinates (y flipped). */
export function toMapSegments(x: number[], y: number[], state: EnergyState[]): {
  segments: MapSegment[]
  viewBox: string
} {
  const n = Math.min(x.length, y.length, state.length)
  if (n === 0) return { segments: [], viewBox: '0 0 1 1' }
  const minX = Math.min(...x.slice(0, n))
  const maxX = Math.max(...x.slice(0, n))
  const minY = Math.min(...y.slice(0, n))
  const maxY = Math.max(...y.slice(0, n))
  const pad = 0.05 * Math.max(maxX - minX, maxY - minY, 1)
  const pt = (i: number) => `${(x[i] - minX).toFixed(1)},${(maxY - y[i]).toFixed(1)}`
  const segments: MapSegment[] = []
  let start = 0
  for (let i = 1; i <= n; i++) {
    if (i === n || state[i] !== state[start]) {
      const idx = Array.from({ length: Math.min(i, n - 1) - start + 1 }, (_, k) => start + k)
      segments.push({ state: state[start], points: idx.map(pt).join(' ') })
      start = i
    }
  }
  const viewBox = `${-pad} ${-pad} ${maxX - minX + 2 * pad} ${maxY - minY + 2 * pad}`
  return { segments, viewBox }
}

export function nearestIndex(sorted: number[], value: number): number {
  let lo = 0
  let hi = sorted.length - 1
  while (lo < hi) {
    const mid = (lo + hi) >> 1
    if (sorted[mid] < value) lo = mid + 1
    else hi = mid
  }
  if (lo > 0 && Math.abs(sorted[lo - 1] - value) <= Math.abs(sorted[lo] - value)) return lo - 1
  return lo
}
