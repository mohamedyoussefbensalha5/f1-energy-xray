import { Bar, BarChart, CartesianGrid, Legend, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { SensitivityRow } from '../../api/types'

/** One-at-a-time sensitivity of P_K: bars for the low and high end of each parameter range. */
export default function Tornado({ rows }: { rows: SensitivityRow[] }) {
  return (
    <div className="h-64" data-testid="tornado">
      <ResponsiveContainer>
        <BarChart data={rows} layout="vertical" stackOffset="sign" margin={{ top: 8, right: 24, bottom: 16, left: 8 }}>
          <CartesianGrid stroke="#1b2740" horizontal={false} />
          <XAxis type="number" stroke="#24314d" label={{ value: 'Change of estimated MGU-K power [kW]', position: 'insideBottom', offset: -8, fill: '#8b98b3', fontSize: 11 }} />
          <YAxis type="category" dataKey="parameter" width={60} stroke="#24314d" />
          <Tooltip contentStyle={{ background: '#0b1220', border: '1px solid #24314d', borderRadius: 8, fontSize: 12 }} formatter={(v, n) => [`${Number(v) > 0 ? '+' : ''}${Number(v).toFixed(1)} kW`, n]} cursor={{ fill: '#16213a' }} />
          <ReferenceLine x={0} stroke="#8b98b3" />
          <Bar dataKey="dp_low_kw" name="Parameter at low end" stackId="s" fill="#0072B2" isAnimationActive={false} />
          <Bar dataKey="dp_high_kw" name="Parameter at high end" stackId="s" fill="#E69F00" isAnimationActive={false} />
          <Legend verticalAlign="top" height={26} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  )
}
