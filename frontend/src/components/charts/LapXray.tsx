import { useMemo } from 'react'
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import type { Limits, TraceColumns } from '../../api/types'
import { STATE_COLORS, STATE_LABELS, STATE_ORDER, distanceTicks, toXrayPoints } from '../../lib/format'

const AXIS = { stroke: '#24314d' }
const TOOLTIP_STYLE = {
  contentStyle: { background: '#0b1220', border: '1px solid #24314d', borderRadius: 8, fontSize: 12 },
  labelStyle: { color: '#8b98b3' },
}

interface Props {
  columns: TraceColumns
  limits: Limits
  onHover?: (index: number | null) => void
  syncId?: string
}

/** Three stacked panels vs distance: speed coloured by state, MGU-K power with 80 % band, pedals. */
export default function LapXray({ columns, limits, onHover, syncId = 'xray' }: Props) {
  const data = useMemo(() => toXrayPoints(columns), [columns])
  const maxDist = data.length ? data[data.length - 1].dist : 0
  const xAxis = (
    <XAxis
      dataKey="dist"
      type="number"
      domain={[0, Math.ceil(maxDist / 100) * 100]}
      ticks={distanceTicks(maxDist)}
      allowDataOverflow
      tickFormatter={(v: number) => v.toFixed(0)}
      {...AXIS}
    />
  )
  const move = (s: { activeTooltipIndex?: number | string | null }) => {
    const i = s?.activeTooltipIndex
    onHover?.(i === undefined || i === null ? null : Number(i))
  }
  const common = {
    data,
    syncId,
    margin: { top: 8, right: 16, bottom: 0, left: 8 },
    onMouseMove: move,
    onMouseLeave: () => onHover?.(null),
  }

  return (
    <div className="space-y-2" data-testid="lap-xray">
      <div className="h-56">
        <ResponsiveContainer>
          <ComposedChart {...common}>
            <CartesianGrid stroke="#1b2740" />
            {xAxis}
            <YAxis width={52} domain={[0, 'auto']} ticks={[0, 100, 200, 300]} {...AXIS} label={{ value: 'Speed [km/h]', angle: -90, position: 'insideLeft', fill: '#8b98b3', fontSize: 11 }} />
            <Tooltip {...TOOLTIP_STYLE} formatter={(v) => [`${Number(v).toFixed(0)} km/h`]} labelFormatter={(d) => `${Number(d).toFixed(0)} m`} />
            {STATE_ORDER.map((s) => (
              <Line key={s} dataKey={`v_${s}`} name={STATE_LABELS[s]} stroke={STATE_COLORS[s]} strokeWidth={2.4} dot={false} isAnimationActive={false} connectNulls={false} />
            ))}
            <Legend verticalAlign="top" height={26} iconType="plainline" />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      <div className="h-64">
        <ResponsiveContainer>
          <ComposedChart {...common}>
            <CartesianGrid stroke="#1b2740" />
            {xAxis}
            <YAxis width={52} domain={[-280, 380]} ticks={[-250, -100, 0, 100, 200, 350]} {...AXIS} label={{ value: 'MGU-K [kW]', angle: -90, position: 'insideLeft', fill: '#8b98b3', fontSize: 11 }} />
            <Tooltip
              {...TOOLTIP_STYLE}
              labelFormatter={(d) => `${Number(d).toFixed(0)} m`}
              formatter={(v, name) =>
                Array.isArray(v) ? [`${Number(v[0]).toFixed(0)} … ${Number(v[1]).toFixed(0)} kW`, name] : [`${Number(v).toFixed(0)} kW`, name]
              }
            />
            <Area dataKey="band" name="80 % band (Monte Carlo P10–P90)" stroke="none" fill="#1f9e5a" fillOpacity={0.25} isAnimationActive={false} connectNulls={false} />
            <Line dataKey="p" name="Estimate (nominal parameters)" stroke="#e6ebf5" strokeWidth={1.5} dot={false} isAnimationActive={false} connectNulls={false} />
            <ReferenceLine y={limits.p_deploy_max_kw} stroke="#1f9e5a" strokeDasharray="5 4" label={{ value: `+${limits.p_deploy_max_kw} kW deploy limit`, fill: '#1f9e5a', fontSize: 10, position: 'insideTopRight' }} />
            <ReferenceLine y={-limits.p_harvest_ft_max_kw} stroke="#d62728" strokeDasharray="5 4" label={{ value: `−${limits.p_harvest_ft_max_kw} kW full-throttle harvest limit`, fill: '#d62728', fontSize: 10, position: 'insideBottomRight' }} />
            <ReferenceLine y={0} stroke="#3a4a6b" />
            <Legend verticalAlign="top" height={26} iconType="plainline" />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      <div className="h-36">
        <ResponsiveContainer>
          <ComposedChart {...common}>
            <CartesianGrid stroke="#1b2740" />
            {xAxis}
            <YAxis width={52} domain={[0, 105]} ticks={[0, 50, 100]} {...AXIS} label={{ value: 'Pedal [%]', angle: -90, position: 'insideLeft', fill: '#8b98b3', fontSize: 11 }} />
            <Tooltip {...TOOLTIP_STYLE} labelFormatter={(d) => `${Number(d).toFixed(0)} m`} formatter={(v, name) => [`${Number(v).toFixed(0)}`, name]} />
            <Area type="stepAfter" dataKey="brake" name="Brake on" stroke="none" fill="#d62728" fillOpacity={0.3} isAnimationActive={false} />
            <Line dataKey="throttle" name="Throttle [%]" stroke="#3aa0ff" strokeWidth={1.4} dot={false} isAnimationActive={false} />
            <Legend verticalAlign="top" height={26} iconType="plainline" />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      <p className="text-center text-[11px] text-muted">Distance [m]</p>
    </div>
  )
}
