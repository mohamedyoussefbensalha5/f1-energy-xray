import { useMemo } from 'react'
import type { EnergyState } from '../../api/types'
import { STATE_COLORS, STATE_LABELS, STATE_ORDER, toMapSegments } from '../../lib/format'

interface Props {
  x: number[]
  y: number[]
  state: EnergyState[]
  highlight?: number | null
}

/** Track outline (X/Y in metres) coloured by estimated energy state; follows the chart cursor. */
export default function TrackMap({ x, y, state, highlight }: Props) {
  const { segments, viewBox } = useMemo(() => toMapSegments(x, y, state), [x, y, state])
  const vb = viewBox.split(' ').map(Number)
  const stroke = Math.max(vb[2], vb[3]) / 90
  const minX = Math.min(...x)
  const maxY = Math.max(...y)
  const h = highlight != null && highlight >= 0 && highlight < x.length ? highlight : null

  return (
    <figure className="flex flex-col gap-3" data-testid="track-map">
      <svg viewBox={viewBox} className="mx-auto max-h-[440px] w-full" role="img" aria-label="Track map coloured by estimated energy state">
        {segments.map((s, i) => (
          <polyline key={i} points={s.points} fill="none" stroke={STATE_COLORS[s.state]} strokeWidth={stroke} strokeLinecap="round" strokeLinejoin="round" />
        ))}
        {x.length > 0 && (
          <circle cx={x[0] - minX} cy={maxY - y[0]} r={stroke * 1.3} fill="#0b1220" stroke="#e6ebf5" strokeWidth={stroke / 3} />
        )}
        {h !== null && (
          <circle cx={x[h] - minX} cy={maxY - y[h]} r={stroke * 1.8} fill="#3aa0ff" stroke="#e6ebf5" strokeWidth={stroke / 3} />
        )}
      </svg>
      <figcaption className="flex flex-wrap justify-center gap-x-4 gap-y-1 text-xs text-muted">
        {STATE_ORDER.map((s) => (
          <span key={s} className="flex items-center gap-1.5">
            <span className="h-2 w-4 rounded-sm" style={{ background: STATE_COLORS[s] }} />
            {STATE_LABELS[s]}
          </span>
        ))}
        <span className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full border border-text" />start/finish</span>
      </figcaption>
    </figure>
  )
}
