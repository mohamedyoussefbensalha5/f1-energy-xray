import { Card, PageHeader } from '../components/ui'
import { DISCLAIMER } from '../components/Layout'

const STEPS = [
  ['Public telemetry', 'FastF1 (F1 live timing) or the TracingInsights archive: speed, throttle, brake at ~3.7 Hz. Valid laps only (no in/out, deleted or yellow/SC/VSC laps); clean air preferred.'],
  ['Signal processing', 'Duplicate timestamps dropped, uniform 10 Hz grid (brake resampled without interpolation), Savitzky-Golay filter (1.5 s, order 2, cut-off 0.72 Hz) for speed and acceleration. Frozen-channel artifacts are detected and excluded.'],
  ['Inverse model', 'Force balance gives the power at the wheels; the part above the ICE output at full throttle is attributed to the MGU-K, clipped to the 2026 limits (−250 / +350 kW).'],
  ['Uncertainty', 'Monte Carlo over mass, CdA, ICE power and efficiency (300 draws): an 80 % band on every point and every energy KPI.'],
  ['Checks & decisions', 'State-of-charge and recovery limits flag possible inconsistencies; data-quality notes report known biases; battery cut points locate end-of-straight clipping.'],
]

export default function MethodPage() {
  return (
    <>
      <PageHeader eyebrow="Method" title="From a speed trace to a battery strategy">
        An inverse (backward-facing) longitudinal model: speed is the input, the power the car needed is
        the output. Only full-throttle phases are interpreted; braking is not observable.
      </PageHeader>
      <ol className="grid gap-3 md:grid-cols-5">
        {STEPS.map(([t, d], i) => (
          <li key={t} className="card p-4">
            <div className="font-mono text-xs text-accent">0{i + 1}</div>
            <div className="mt-1 text-sm font-semibold">{t}</div>
            <p className="mt-1 text-xs leading-relaxed text-muted">{d}</p>
          </li>
        ))}
      </ol>
      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        <Card title="Equations">
          <div className="space-y-3 font-mono text-sm">
            <p>P<sub>wheel</sub> = (m·a + ½·ρ·CdA·v² + C<sub>rr</sub>·m·g)·v</p>
            <p>P<sub>K</sub> = P<sub>wheel</sub>/η − P<sub>ICE</sub> &nbsp;<span className="text-muted">(throttle ≥ 98 %, brake off)</span></p>
            <p>−250 kW ≤ P<sub>K</sub> ≤ +350 kW</p>
            <p>E<sub>deployed</sub> = Σ max(P<sub>K</sub>, 0)·Δt &nbsp; E<sub>harvest,FT</sub> = Σ max(−P<sub>K</sub>, 0)·Δt</p>
            <p>E<sub>deployed</sub> − E<sub>harvest</sub> ≤ 4 MJ (ΔSoC) &nbsp; E<sub>harvest</sub> ≤ 9 MJ</p>
          </div>
        </Card>
        <Card title="Limitations (stated, not hidden)">
          <ul className="list-disc space-y-1.5 pl-5 text-sm text-muted">
            <li>Braking harvest is invisible: friction brakes and MGU-K share the deceleration in an unknown ratio.</li>
            <li>CdA dominates the uncertainty (±53 kW at 300 km/h for ±15 %); slipstream lowers real drag and inflates the estimate.</li>
            <li>The filter blends phases: harvest just before braking is over-estimated (0.48 vs 0.36 MJ on the known-truth lap) and reported.</li>
            <li>~4 Hz public data, occasional frozen channels (excluded and reported).</li>
            <li>One generic car for everyone: results are estimates of a method, not team data.</li>
          </ul>
        </Card>
      </div>
      <Card title="Sources" className="mt-6">
        <ul className="space-y-1 text-sm text-muted">
          <li>FIA 2026 Formula 1 Power Unit Technical Regulations; Formula1.com, Honda, Mercedes-AMG F1, ESPN, The Race (super clipping), Red Bull Racing (768 kg).</li>
          <li>Telemetry: FastF1 (github.com/theOehrly/Fast-F1); TracingInsights archive (github.com/TracingInsights/2026, Apache-2.0).</li>
          <li>Method: Dixon, Steffen, Stobart, SAE 2015-01-1215 (backward-facing simulation); comparison: Bopaiah &amp; Samuel, SAE 2020-01-0545.</li>
        </ul>
        <p className="mt-4 text-xs text-muted">{DISCLAIMER}</p>
      </Card>
    </>
  )
}
