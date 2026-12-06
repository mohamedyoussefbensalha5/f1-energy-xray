import { useCallback, useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../api/client'
import type { AnalysisSummary, Source } from '../api/types'
import { Card, ErrorBox, Loading, PageHeader, StatusPill } from '../components/ui'
import { fmtDate } from '../lib/format'

const VENUES_2026 = [
  'Melbourne', 'Shanghai', 'Suzuka', 'Bahrain', 'Jeddah', 'Miami', 'Montreal', 'Monaco', 'Barcelona',
  'Spielberg', 'Silverstone', 'Spa', 'Budapest', 'Zandvoort', 'Monza', 'Madrid', 'Baku', 'Singapore',
  'Austin', 'Mexico City', 'Sao Paulo', 'Las Vegas', 'Qatar', 'Abu Dhabi',
]

export default function Dashboard() {
  const navigate = useNavigate()
  const [items, setItems] = useState<AnalysisSummary[] | null>(null)
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [form, setForm] = useState({
    year: 2026, gp: 'Monza', session: 'Q', drivers: 'top4', source: 'auto' as Source, synthetic: false,
  })

  const refresh = useCallback(() => {
    api.listAnalyses().then(setItems).catch((e: Error) => setError(e.message))
  }, [])

  useEffect(() => {
    refresh()
  }, [refresh])

  // Poll only while something is queued or running.
  useEffect(() => {
    const busy = items?.some((a) => a.status === 'queued' || a.status === 'running')
    if (!busy) return
    const t = setTimeout(refresh, 2500)
    return () => clearTimeout(t)
  }, [refresh, items])

  async function submit(e: FormEvent) {
    e.preventDefault()
    setSubmitting(true)
    setError('')
    try {
      const a = await api.createAnalysis({ ...form, monte_carlo: true })
      navigate(`/analyses/${a.id}`)
    } catch (err) {
      setError((err as Error).message)
      setSubmitting(false)
    }
  }

  async function remove(id: number) {
    try {
      await api.deleteAnalysis(id)
      refresh()
    } catch (err) {
      setError((err as Error).message)
    }
  }

  const input = 'w-full rounded-lg border border-line bg-ink px-3 py-2 text-sm text-text disabled:opacity-40'
  return (
    <>
      <PageHeader eyebrow="Energy X-Ray" title="Analyses">
        Estimate where each car deploys and harvests MGU-K energy, from public speed, throttle and brake
        telemetry, with an inverse longitudinal model and a Monte Carlo uncertainty band.
      </PageHeader>

      <div className="grid gap-6 lg:grid-cols-[22rem_1fr]">
        <Card title="Run an analysis" subtitle="Runs on the server in the background (≈1 min for a new session).">
          <form onSubmit={submit} className="space-y-3 text-sm" aria-label="Run an analysis">
            <label className="flex items-center gap-2 text-muted">
              <input type="checkbox" checked={form.synthetic} onChange={(e) => setForm({ ...form, synthetic: e.target.checked })} />
              Synthetic demo lap (offline, known truth)
            </label>
            <div className="grid grid-cols-2 gap-3">
              <label className="block"><span className="mb-1 block text-xs text-muted">Season</span>
                <input type="number" min={2018} max={2030} className={input} disabled={form.synthetic} value={form.year} onChange={(e) => setForm({ ...form, year: Number(e.target.value) })} />
              </label>
              <label className="block"><span className="mb-1 block text-xs text-muted">Session</span>
                <select className={input} disabled={form.synthetic} value={form.session} onChange={(e) => setForm({ ...form, session: e.target.value })}>
                  {['Q', 'R', 'SQ', 'S', 'FP1', 'FP2', 'FP3'].map((s) => <option key={s}>{s}</option>)}
                </select>
              </label>
            </div>
            <label className="block"><span className="mb-1 block text-xs text-muted">Grand Prix (name or circuit)</span>
              <input list="venues" className={input} disabled={form.synthetic} value={form.gp} onChange={(e) => setForm({ ...form, gp: e.target.value })} required minLength={2} />
              <datalist id="venues">{VENUES_2026.map((v) => <option key={v} value={v} />)}</datalist>
            </label>
            <label className="block"><span className="mb-1 block text-xs text-muted">Drivers (top4, or VER,LEC…)</span>
              <input className={input} value={form.drivers} onChange={(e) => setForm({ ...form, drivers: e.target.value })} pattern="(top([1-9]|1\d|2[0-2])|[A-Za-z]{3}(,[A-Za-z]{3})*)" required />
            </label>
            <label className="block"><span className="mb-1 block text-xs text-muted">Data source</span>
              <select className={input} disabled={form.synthetic} value={form.source} onChange={(e) => setForm({ ...form, source: e.target.value as Source })}>
                <option value="auto">Auto (FastF1, then TracingInsights archive)</option>
                <option value="fastf1">FastF1 only</option>
                <option value="tracinginsights">TracingInsights archive only</option>
              </select>
            </label>
            <button type="submit" disabled={submitting} className="w-full rounded-lg bg-accent px-4 py-2.5 text-sm font-semibold text-ink transition hover:brightness-110 disabled:opacity-50">
              {submitting ? 'Queuing…' : 'Run analysis'}
            </button>
          </form>
        </Card>

        <Card title="History" subtitle="Every run is stored with its parameters, KPIs and traces.">
          {error && <div className="mb-3"><ErrorBox message={error} /></div>}
          {items === null ? <Loading /> : items.length === 0 ? (
            <p className="text-sm text-muted">No analysis yet.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[36rem] text-sm">
                <thead className="text-left text-[11px] uppercase tracking-wider text-muted">
                  <tr><th className="py-2">#</th><th>Session</th><th>Source</th><th>Status</th><th>Created</th><th /></tr>
                </thead>
                <tbody>
                  {items.map((a) => (
                    <tr key={a.id} className="border-t border-line">
                      <td className="num py-2.5 text-muted">{a.id}</td>
                      <td>
                        <Link to={`/analyses/${a.id}`} className="font-medium text-text hover:text-accent">
                          {a.context ?? `${a.year} ${a.gp} ${a.session}`}
                        </Link>
                        <div className="text-xs text-muted">{a.drivers}</div>
                      </td>
                      <td className="max-w-[14rem] truncate text-xs text-muted" title={a.source_used ?? ''}>
                        {a.source_used ? a.source_used.replace(/^.*\(/, '').replace(/\)$/, '') : a.source_requested}
                      </td>
                      <td><StatusPill status={a.status} /></td>
                      <td className="text-xs text-muted">{fmtDate(a.created_at)}</td>
                      <td className="text-right">
                        <button onClick={() => remove(a.id)} disabled={a.status === 'running'} className="rounded px-2 py-1 text-xs text-muted hover:bg-red-500/15 hover:text-red-300 disabled:opacity-30" aria-label={`Delete analysis ${a.id}`}>
                          Delete
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      </div>
    </>
  )
}
