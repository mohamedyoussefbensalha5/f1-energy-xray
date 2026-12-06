import { useEffect, useMemo, useState } from 'react'
import { Area, CartesianGrid, ComposedChart, Legend, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api } from '../api/client'
import type { ValidationOut } from '../api/types'
import { Card, ErrorBox, Loading, PageHeader, Pill, Stat } from '../components/ui'

export default function ValidationPage() {
  const [v, setV] = useState<ValidationOut | null>(null)
  const [error, setError] = useState('')
  useEffect(() => { api.validation().then(setV).catch((e: Error) => setError(e.message)) }, [])

  const data = useMemo(() => {
    if (!v) return []
    const c = v.columns
    return c.t.map((t, i) => ({
      t,
      truth: c.p_true_kw[i],
      est: c.p_elec_kw[i],
      band: c.p_lo_kw[i] != null && c.p_hi_kw[i] != null ? [c.p_lo_kw[i], c.p_hi_kw[i]] : null,
    }))
  }, [v])

  if (error) return <ErrorBox message={error} />
  if (!v) return <Loading label="Re-running the known-truth case on the server…" />
  const strict = v.checks.filter((c) => !c.known_limitation)
  return (
    <>
      <PageHeader eyebrow="Known-truth validation" title="Does the model recover a known answer?">
        The server simulates a straight with a scripted MGU-K program (12 s at +350 kW, ICE only, 3 s at
        −120 kW, braking), samples it like FastF1 (~3.7 Hz, timing jitter, 1 km/h speed steps), then runs
        the same pipeline as for real laps. This page is computed live on every load.
      </PageHeader>
      <div className="mb-6 grid grid-cols-2 gap-3 md:grid-cols-3">
        <Stat label="Criteria passed" value={`${strict.filter((c) => c.passed).length}/${strict.length}`} color="#1f9e5a" hint="specification tests" />
        <Stat label="Known limitation" value={v.checks.filter((c) => c.known_limitation && c.passed).length ? 'reported' : 'missing'} hint="pre-braking harvest bias" color="#E69F00" />
        <Stat label="Total checks" value={`${v.passed}/${v.total}`} hint="all green = behaving as documented" />
      </div>
      <Card title="Estimated vs true MGU-K power" subtitle="Time axis of the simulated straight. Gaps = braking / part throttle (not observable).">
        <div className="h-80">
          <ResponsiveContainer>
            <ComposedChart data={data} margin={{ top: 8, right: 16, bottom: 16, left: 8 }}>
              <CartesianGrid stroke="#1b2740" />
              <XAxis dataKey="t" type="number" domain={[0, 'dataMax']} stroke="#24314d" tickFormatter={(x: number) => x.toFixed(0)} label={{ value: 'Time [s]', position: 'insideBottom', offset: -8, fill: '#8b98b3', fontSize: 11 }} />
              <YAxis width={52} domain={[-280, 380]} ticks={[-250, -120, 0, 100, 200, 350]} stroke="#24314d" label={{ value: 'MGU-K [kW]', angle: -90, position: 'insideLeft', fill: '#8b98b3', fontSize: 11 }} />
              <Tooltip contentStyle={{ background: '#0b1220', border: '1px solid #24314d', borderRadius: 8, fontSize: 12 }} labelFormatter={(t) => `${Number(t).toFixed(1)} s`} formatter={(val, n) => Array.isArray(val) ? [`${Number(val[0]).toFixed(0)} … ${Number(val[1]).toFixed(0)} kW`, n] : [`${Number(val).toFixed(0)} kW`, n]} />
              <Area dataKey="band" name="80 % band" stroke="none" fill="#1f9e5a" fillOpacity={0.22} isAnimationActive={false} />
              <Line dataKey="truth" name="Truth (simulator input)" stroke="#E69F00" strokeWidth={2} strokeDasharray="6 4" dot={false} isAnimationActive={false} connectNulls={false} />
              <Line dataKey="est" name="Estimate from telemetry" stroke="#e6ebf5" strokeWidth={1.5} dot={false} isAnimationActive={false} connectNulls={false} />
              <ReferenceLine y={0} stroke="#3a4a6b" />
              <Legend verticalAlign="top" height={26} iconType="plainline" />
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      </Card>
      <Card title="Criteria" className="mt-6">
        <div className="overflow-x-auto">
          <table className="w-full min-w-[44rem] text-sm">
            <thead className="text-left text-[11px] uppercase tracking-wider text-muted">
              <tr><th className="py-2">Spec</th><th>Check</th><th>Truth</th><th>Estimate</th><th>Criterion</th><th>Result</th></tr>
            </thead>
            <tbody>
              {v.checks.map((c) => (
                <tr key={c.id} className="border-t border-line align-top">
                  <td className="py-2.5 font-mono text-xs text-muted">{c.spec}</td>
                  <td>{c.label}</td>
                  <td className="num">{c.truth}</td>
                  <td className="num">{c.estimate}</td>
                  <td className="text-xs text-muted">{c.criterion}</td>
                  <td>{c.known_limitation ? <Pill tone="warn">{c.passed ? 'reported' : 'not reported'}</Pill> : <Pill tone={c.passed ? 'good' : 'bad'}>{c.passed ? 'pass' : 'fail'}</Pill>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </>
  )
}
