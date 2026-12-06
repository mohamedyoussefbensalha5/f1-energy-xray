import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api/client'
import type { Meta, SensitivityOut, VehicleOverrides } from '../api/types'
import Tornado from '../components/charts/Tornado'
import { Card, ErrorBox, Loading, PageHeader } from '../components/ui'
import { fmt } from '../lib/format'

const PARAMS: { key: keyof VehicleOverrides; label: string; unit: string; min: number; max: number; step: number }[] = [
  { key: 'cda_m2', label: 'Drag area CdA', unit: 'm²', min: 0.6, max: 1.3, step: 0.01 },
  { key: 'p_ice_kw', label: 'ICE power', unit: 'kW', min: 300, max: 500, step: 5 },
  { key: 'eta_drive', label: 'Driveline efficiency η', unit: '', min: 0.85, max: 0.97, step: 0.005 },
  { key: 'mass_kg', label: 'Car mass', unit: 'kg', min: 760, max: 820, step: 1 },
]

export default function AssumptionsPage() {
  const navigate = useNavigate()
  const [meta, setMeta] = useState<Meta | null>(null)
  const [values, setValues] = useState<Required<VehicleOverrides> | null>(null)
  const [point, setPoint] = useState({ v_kmh: 300, a: 2 })
  const [sens, setSens] = useState<SensitivityOut | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    api.meta().then((m) => {
      setMeta(m)
      setValues({
        cda_m2: m.vehicle.cda_m2 as number, p_ice_kw: m.vehicle.p_ice_kw as number,
        eta_drive: m.vehicle.eta_drive as number, mass_kg: m.vehicle.mass_kg as number,
      })
    }).catch((e: Error) => setError(e.message))
  }, [])

  useEffect(() => {
    if (!values) return
    const t = setTimeout(() => {
      api.sensitivity(point.v_kmh, point.a, values).then(setSens).catch((e: Error) => setError(e.message))
    }, 250)
    return () => clearTimeout(t)
  }, [values, point])

  async function run(synthetic: boolean) {
    if (!meta || !values) return
    const changed = Object.fromEntries(
      Object.entries(values).filter(([k, v]) => v !== meta.vehicle[k]),
    ) as VehicleOverrides
    try {
      const a = await api.createAnalysis({
        year: 2026, gp: 'Monza', session: 'Q', drivers: 'top4', source: 'auto', synthetic,
        overrides: Object.keys(changed).length ? changed : null,
      })
      navigate(`/analyses/${a.id}`)
    } catch (e) {
      setError((e as Error).message)
    }
  }

  if (error) return <ErrorBox message={error} />
  if (!meta || !values) return <Loading />
  const v = meta.vehicle
  const rows = [
    { k: 'mass_kg', name: 'Mass m', val: `${v.mass_kg} kg`, range: `${(v.mass_kg_range as number[]).join(' / +')} kg` },
    { k: 'rho', name: 'Air density ρ', val: `${v.rho} kg/m³`, range: 'fixed' },
    { k: 'cda_m2', name: 'Drag area CdA', val: `${v.cda_m2} m²`, range: `±${Math.abs((v.cda_rel_range as number[])[0] * 100)} %` },
    { k: 'crr', name: 'Rolling resistance Crr', val: `${v.crr}`, range: 'fixed' },
    { k: 'eta_drive', name: 'Driveline efficiency η', val: `${v.eta_drive}`, range: `±${Math.abs((v.eta_range as number[])[0])}` },
    { k: 'p_ice_kw', name: 'ICE power', val: `${v.p_ice_kw} kW`, range: `±${Math.abs((v.p_ice_kw_range as number[])[0])} kW` },
  ]
  return (
    <>
      <PageHeader eyebrow="Assumptions & sensitivity" title="What the estimate depends on">
        Mass, drag, ICE power and efficiency are not published. Each assumption carries its source or
        justification; the Monte Carlo draws 300 combinations within the ranges below. Move the sliders
        to see how much each one moves the estimate, then re-run an analysis with your values.
      </PageHeader>
      <div className="grid gap-6 lg:grid-cols-2">
        <Card title={`Vehicle assumptions (${meta.era} era)`}>
          <table className="w-full text-sm">
            <thead className="text-left text-[11px] uppercase tracking-wider text-muted"><tr><th className="py-2">Parameter</th><th>Nominal</th><th>MC range</th></tr></thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.k} className="border-t border-line align-top">
                  <td className="py-2 pr-4">{r.name}<div className="text-xs text-muted">{meta.notes[r.k]}</div></td>
                  <td className="num whitespace-nowrap pr-4">{r.val}</td>
                  <td className="num whitespace-nowrap text-muted">{r.range}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
        <Card title="Regulation limits used by the model">
          <table className="w-full text-sm">
            <tbody>
              {[
                ['MGU-K deploy power', `${meta.limits.p_deploy_max_kw} kW`],
                ['Full-throttle harvest ("super clipping")', `${meta.limits.p_harvest_ft_max_kw} kW`],
                ['State-of-charge swing per lap', `${meta.limits.delta_soc_max_mj} MJ`],
                ['Recoverable energy per lap', `${meta.limits.harvest_per_lap_max_mj} MJ`],
                ['Minimum mass', `${meta.limits.min_mass_kg} kg`],
              ].map(([k, val]) => (
                <tr key={k} className="border-t border-line first:border-t-0"><td className="py-2">{k}</td><td className="num text-right">{val}</td></tr>
              ))}
            </tbody>
          </table>
          <p className="mt-3 text-xs text-muted">Model: full throttle ≥ {meta.model.full_throttle_pct} %, state dead-band ±{meta.model.state_deadband_kw} kW, {meta.model.sg_window_s} s Savitzky-Golay filter.</p>
        </Card>
      </div>

      <Card title="Sensitivity (tornado)" subtitle="Change of estimated MGU-K power when one parameter moves to the end of its range." className="mt-6">
        <div className="grid gap-6 lg:grid-cols-[18rem_1fr]">
          <div className="space-y-4 text-sm">
            {PARAMS.map((p) => (
              <label key={p.key} className="block">
                <span className="flex justify-between text-xs text-muted"><span>{p.label}</span><span className="num text-text">{fmt(values[p.key], p.step < 0.01 ? 3 : p.step < 1 ? 2 : 0, p.unit)}</span></span>
                <input type="range" aria-label={p.label} min={p.min} max={p.max} step={p.step} value={values[p.key]} onChange={(e) => setValues({ ...values, [p.key]: Number(e.target.value) })} className="w-full accent-sky-400" />
              </label>
            ))}
            <div className="grid grid-cols-2 gap-3 border-t border-line pt-3">
              <label className="block text-xs text-muted">Speed [km/h]<input type="number" min={50} max={380} value={point.v_kmh} onChange={(e) => setPoint({ ...point, v_kmh: Number(e.target.value) })} className="mt-1 w-full rounded-md border border-line bg-ink px-2 py-1 text-text" /></label>
              <label className="block text-xs text-muted">Accel. [m/s²]<input type="number" min={-5} max={15} step={0.5} value={point.a} onChange={(e) => setPoint({ ...point, a: Number(e.target.value) })} className="mt-1 w-full rounded-md border border-line bg-ink px-2 py-1 text-text" /></label>
            </div>
            <div className="space-y-2 border-t border-line pt-3">
              <button onClick={() => run(false)} className="w-full rounded-lg bg-accent px-3 py-2 text-sm font-semibold text-ink hover:brightness-110">Re-run Monza 2026 Q with these values</button>
              <button onClick={() => run(true)} className="w-full rounded-lg border border-line px-3 py-2 text-sm text-muted hover:text-text">Re-run the synthetic lap (known truth)</button>
            </div>
          </div>
          <div>
            {sens ? (
              <>
                <p className="mb-2 text-xs text-muted">Estimated P_K at {sens.v_kmh} km/h, {sens.a} m/s²: <span className="num font-semibold text-text">{fmt(sens.p_nominal_kw, 0, 'kW')}</span></p>
                <Tornado rows={sens.rows} />
              </>
            ) : <Loading />}
          </div>
        </div>
      </Card>
    </>
  )
}
