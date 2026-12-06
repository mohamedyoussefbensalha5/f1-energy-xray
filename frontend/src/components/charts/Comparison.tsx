import { CartesianGrid, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { LapTrace } from '../../api/types'
import { DRIVER_COLORS, distanceTicks } from '../../lib/format'

/** MGU-K power estimate vs distance for several drivers. */
export default function Comparison({ traces }: { traces: LapTrace[] }) {
  const series = traces.map((t) => ({
    driver: t.driver,
    data: t.columns.dist.map((d, i) => ({ dist: d, p: t.columns.p_elec_kw[i] })),
  }))
  const maxDist = Math.max(0, ...traces.map((t) => t.columns.dist[t.columns.dist.length - 1] ?? 0))
  const limits = traces[0]?.limits
  return (
    <div className="h-80" data-testid="comparison">
      <ResponsiveContainer>
        <LineChart margin={{ top: 8, right: 16, bottom: 16, left: 8 }}>
          <CartesianGrid stroke="#1b2740" />
          <XAxis dataKey="dist" type="number" domain={[0, Math.ceil(maxDist / 100) * 100]} ticks={distanceTicks(maxDist)} allowDataOverflow tickFormatter={(v: number) => v.toFixed(0)} stroke="#24314d" label={{ value: 'Distance [m]', position: 'insideBottom', offset: -8, fill: '#8b98b3', fontSize: 11 }} allowDuplicatedCategory={false} />
          <YAxis width={52} domain={[-280, 380]} ticks={[-250, -100, 0, 100, 200, 350]} stroke="#24314d" label={{ value: 'MGU-K [kW]', angle: -90, position: 'insideLeft', fill: '#8b98b3', fontSize: 11 }} />
          <Tooltip contentStyle={{ background: '#0b1220', border: '1px solid #24314d', borderRadius: 8, fontSize: 12 }} labelFormatter={(d) => `${Number(d).toFixed(0)} m`} formatter={(v, n) => [`${Number(v).toFixed(0)} kW`, n]} />
          {limits && <ReferenceLine y={limits.p_deploy_max_kw} stroke="#1f9e5a" strokeDasharray="5 4" />}
          {limits && <ReferenceLine y={-limits.p_harvest_ft_max_kw} stroke="#d62728" strokeDasharray="5 4" />}
          <ReferenceLine y={0} stroke="#3a4a6b" />
          {series.map((s, i) => (
            <Line key={s.driver} data={s.data} dataKey="p" name={s.driver} stroke={DRIVER_COLORS[i % DRIVER_COLORS.length]} strokeWidth={1.6} dot={false} isAnimationActive={false} connectNulls={false} />
          ))}
          <Legend verticalAlign="top" height={26} iconType="plainline" />
        </LineChart>
      </ResponsiveContainer>
    </div>
  )
}
