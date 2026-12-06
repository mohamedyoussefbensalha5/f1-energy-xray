import { useEffect, useMemo, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api } from '../api/client'
import type { Analysis, LapSummary, LapTrace } from '../api/types'
import Comparison from '../components/charts/Comparison'
import LapXray from '../components/charts/LapXray'
import TrackMap from '../components/charts/TrackMap'
import { Card, ErrorBox, Loading, PageHeader, Pill, Stat, StatusPill } from '../components/ui'
import { STATE_COLORS, fmt, fmtLapTime, fmtRange } from '../lib/format'

/** Same threshold as MIN_VALID_DATA_PCT in src/xray/constants.py. */
const MIN_VALID_DATA_PCT = 90
const incomplete = (l: LapSummary) => (l.kpis.valid_data_pct ?? 100) < MIN_VALID_DATA_PCT

function KpiTable({ laps, selected, onSelect }: {
  laps: LapSummary[]
  selected: string
  onSelect: (d: string) => void
}) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[52rem] text-sm">
        <thead className="text-left text-[11px] uppercase tracking-wider text-muted">
          <tr>
            <th className="py-2">Driver</th><th>Lap</th><th className="text-right">Deployed</th>
            <th className="text-right">80 % range</th><th className="text-right">FT harvest</th>
            <th className="text-right">Deploy / ICE / harvest / n.o.</th><th className="text-right">Valid data</th><th className="text-right">Checks</th>
          </tr>
        </thead>
        <tbody>
          {laps.map((l) => (
            <tr
              key={l.driver}
              onClick={() => onSelect(l.driver)}
              className={`cursor-pointer border-t border-line transition-colors hover:bg-panel-2/60 ${selected === l.driver ? 'bg-panel-2' : ''}`}
            >
              <td className="py-2.5">
                <div className="font-semibold">{l.driver}</div>
                <div className="text-xs text-muted">{l.team || '—'}</div>
              </td>
              <td className="num">
                {fmtLapTime(l.lap_time_s)}
                <div className="text-xs text-muted">
                  {l.clean_air === null ? 'synthetic' : l.clean_air ? 'clean air' : 'car < 1 s ahead'}
                </div>
              </td>
              <td className="num text-right font-semibold">{fmt(l.kpis.deployed_mj, 2, 'MJ')}</td>
              <td className="num text-right text-muted">{fmtRange(l.kpis.deployed_p10_mj, l.kpis.deployed_p90_mj, 2, 'MJ')}</td>
              <td className="num text-right">{fmt(l.kpis.harvested_ft_mj, 2, 'MJ')}</td>
              <td className="num text-right text-muted">
                {[l.kpis.pct_deploy, l.kpis.pct_ice_only, l.kpis.pct_harvest_ft, l.kpis.pct_brake_part].map((p) => fmt(p, 0)).join(' / ')} %
              </td>
              <td className={`num text-right ${incomplete(l) ? 'font-semibold text-red-300' : 'text-muted'}`}>{fmt(l.kpis.valid_data_pct, 0, '%')}</td>
              <td className="text-right">
                {incomplete(l) ? <Pill tone="bad">incomplete data</Pill>
                  : l.warnings.length > 0 ? <Pill tone="warn">{l.warnings.length} warning</Pill>
                  : <Pill tone="good">consistent</Pill>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/** Remount per id so no state leaks from one analysis to the next. */
export default function AnalysisRoute() {
  const id = Number(useParams().id)
  return <AnalysisPage key={id} id={id} />
}

function AnalysisPage({ id }: { id: number }) {
  const [analysis, setAnalysis] = useState<Analysis | null>(null)
  const [traces, setTraces] = useState<Record<string, LapTrace>>({})
  const [picked, setPicked] = useState('')
  const [hover, setHover] = useState<number | null>(null)
  const [error, setError] = useState('')
  const [copied, setCopied] = useState(false)

  // Load, then poll while the analysis is queued or running.
  useEffect(() => {
    let cancelled = false
    let timer: ReturnType<typeof setTimeout>
    const load = () =>
      api.getAnalysis(id).then((a) => {
        if (cancelled) return
        setAnalysis(a)
        if (a.status === 'queued' || a.status === 'running') timer = setTimeout(load, 2000)
      }).catch((e: Error) => !cancelled && setError(e.message))
    load()
    return () => { cancelled = true; clearTimeout(timer) }
  }, [id])

  // Once done, fetch every driver's trace (for the X-ray and the comparison).
  useEffect(() => {
    if (analysis?.status !== 'done') return
    Promise.all(analysis.laps.map((l) => api.getTrace(id, l.driver)))
      .then((ts) => setTraces(Object.fromEntries(ts.map((t) => [t.driver, t]))))
      .catch((e: Error) => setError(e.message))
  }, [analysis, id])

  const selected = picked || analysis?.laps[0]?.driver || ''
  const lap = useMemo(() => analysis?.laps.find((l) => l.driver === selected), [analysis, selected])
  const trace = traces[selected]

  if (error) return <ErrorBox message={error} />
  if (!analysis) return <Loading />

  const overrides = analysis.params.overrides ?? {}
  return (
    <>
      <PageHeader eyebrow={`Analysis #${analysis.id}`} title={analysis.context ?? `${analysis.year} ${analysis.gp} ${analysis.session}`}>
        <div className="flex flex-wrap items-center gap-2">
          <StatusPill status={analysis.status} />
          {analysis.synthetic && <Pill tone="neutral">synthetic data — not a real lap</Pill>}
          {analysis.source_used && <span className="text-xs">Source: {analysis.source_used}</span>}
          {Object.keys(overrides).length > 0 && (
            <Pill tone="warn">assumptions changed: {Object.entries(overrides).map(([k, v]) => `${k}=${v}`).join(', ')}</Pill>
          )}
        </div>
      </PageHeader>

      {(analysis.status === 'queued' || analysis.status === 'running') && (
        <Card title="Running on the server…" subtitle="This page refreshes automatically.">
          <pre className="whitespace-pre-wrap font-mono text-xs text-muted">{analysis.progress}</pre>
        </Card>
      )}

      {analysis.status === 'failed' && (
        <div className="space-y-3">
          <ErrorBox message={analysis.error ?? 'Analysis failed.'} />
          <pre className="card whitespace-pre-wrap p-4 font-mono text-xs text-muted">{analysis.progress}</pre>
          <Link to="/" className="text-sm text-accent">← Back to analyses</Link>
        </div>
      )}

      {analysis.status === 'done' && (
        <div className="space-y-6">
          <Card title="Lap energy KPIs (estimates)" subtitle="Click a driver to open the lap X-ray. n.o. = not observed (braking / part throttle).">
            <KpiTable laps={analysis.laps} selected={selected} onSelect={setPicked} />
          </Card>

          {lap && (
            <>
              <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
                <Stat label={`${lap.driver} deployed`} value={fmt(lap.kpis.deployed_mj, 2, 'MJ')} hint={`80 %: ${fmtRange(lap.kpis.deployed_p10_mj, lap.kpis.deployed_p90_mj, 2, 'MJ')}`} color={STATE_COLORS.deploy} />
                <Stat label="Full-throttle harvest" value={fmt(lap.kpis.harvested_ft_mj, 2, 'MJ')} hint={`${fmt(lap.kpis.harvested_ft_pre_brake_mj, 2, 'MJ')} just before braking`} color={STATE_COLORS.harvest_ft} />
                <Stat label="Lap on electric boost" value={fmt(lap.kpis.pct_deploy, 0, '%')} hint={`ICE only ${fmt(lap.kpis.pct_ice_only, 0, '%')}`} />
                <Stat label="Battery cut points" value={lap.cut_points_m.length} hint={lap.cut_points_m.map((c) => `${c.toFixed(0)} m`).join(' · ') || 'none'} />
              </div>

              <p className="text-sm text-muted">{lap.lap_description}</p>
              {(lap.warnings.length > 0 || lap.notes.length > 0) && (
                <ul className="space-y-2 text-sm">
                  {lap.warnings.map((w, i) => (
                    <li key={`w${i}`} className="rounded-lg border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-amber-100"><strong>Regulation check:</strong> {w}</li>
                  ))}
                  {lap.notes.map((n, i) => (
                    <li key={`n${i}`} className={`rounded-lg border px-3 py-2 ${n.startsWith('INCOMPLETE') ? 'border-red-500/40 bg-red-500/10 text-red-100' : 'border-line bg-panel text-muted'}`}><strong className="text-text">Data quality:</strong> {n}</li>
                  ))}
                </ul>
              )}

              <div className="grid gap-6 xl:grid-cols-[1fr_22rem]">
                <Card title={`Lap X-ray — ${lap.driver}`} subtitle="Hover the charts: the cursor also moves on the track map.">
                  {trace ? <LapXray columns={trace.columns} limits={trace.limits} onHover={setHover} /> : <Loading label="Loading trace…" />}
                </Card>
                <Card title="Track map" subtitle="Coloured by estimated energy state.">
                  {trace?.columns.x && trace.columns.y ? (
                    <TrackMap x={trace.columns.x} y={trace.columns.y} state={trace.columns.state} highlight={hover} />
                  ) : <Loading label="Loading map…" />}
                </Card>
              </div>
            </>
          )}

          {Object.keys(traces).length > 1 && (
            <Card title="Driver comparison" subtitle="Estimated MGU-K power vs distance (nominal parameters).">
              <Comparison traces={analysis.laps.map((l) => traces[l.driver]).filter(Boolean)} />
            </Card>
          )}

          {analysis.headline && (
            <Card title="Draft headline" subtitle="Quotes the uncertainty range; review before posting.">
              <p className="text-sm leading-relaxed">{analysis.headline}</p>
              <button
                onClick={() => navigator.clipboard?.writeText(analysis.headline ?? '').then(() => setCopied(true))}
                className="mt-3 rounded-lg border border-line px-3 py-1.5 text-xs text-muted hover:text-text"
              >
                {copied ? 'Copied' : 'Copy'}
              </button>
            </Card>
          )}
        </div>
      )}
    </>
  )
}
