import type { Analysis, LapTrace, Meta, ValidationOut } from '../api/types'

export const lap = (driver: string, warnings: string[] = []) => ({
  rank: 1, driver, team: 'Team', lap_number: 15, lap_time_s: 81.966, fastest_lap_number: 15,
  fastest_lap_time_s: 81.966, clean_air: true, lap_description: `lap 15 (81.966 s, clean air)`,
  kpis: {
    deployed_mj: 5.03, harvested_ft_mj: 1.28, harvested_ft_pre_brake_mj: 0.68, pct_deploy: 33,
    pct_ice_only: 22, pct_harvest_ft: 14, pct_brake_part: 31, lap_time_s: 81.966,
    deployed_p10_mj: 3.7, deployed_p50_mj: 5.0, deployed_p90_mj: 7.09, harvested_ft_p10_mj: 1,
    harvested_ft_p90_mj: 1.5, valid_data_pct: 100,
  },
  warnings, notes: ['0.68 MJ of the full-throttle harvest lies within 1.0 s before a brake onset'],
  cut_points_m: [450, 1494], elapsed_s: 0.02,
})

export const analysis = (over: Partial<Analysis> = {}): Analysis => ({
  id: 2, created_at: '2026-12-06T18:00:00Z', finished_at: '2026-12-06T18:01:00Z', year: 2026,
  gp: 'Monza', session: 'Q', drivers: 'top4', source_requested: 'auto', synthetic: false,
  status: 'done', progress: 'Done.', source_used: '2026 Italian Grand Prix Qualifying (TracingInsights archive)',
  context: '2026 Italian Grand Prix Qualifying', error: null, params: { overrides: {} },
  laps: [lap('PIA'), { ...lap('RUS', ['Possible inconsistency: ΔSoC']), rank: 2 }],
  headline: 'I estimate PIA used about 5.0 MJ (80 % range 3.7-7.1 MJ).',
  ...over,
})

export const trace = (driver: string): LapTrace => ({
  driver, context: 'ctx', synthetic: false,
  limits: { p_deploy_max_kw: 350, p_harvest_ft_max_kw: 250, delta_soc_max_mj: 4, harvest_per_lap_max_mj: 9, min_mass_kg: 768 },
  columns: {
    t: [0, 0.1, 0.2], dist: [0, 10, 20], v: [200, 210, 220], a: [1, 1, 1], throttle: [100, 100, 100],
    brake: [0, 0, 0], p_elec_kw: [300, 310, 320], p_lo_kw: [250, 260, 270], p_hi_kw: [340, 345, 350],
    state: ['deploy', 'deploy', 'deploy'], x: [0, 5, 10], y: [0, 5, 0],
  },
})

export const meta: Meta = {
  version: '0.1.0', disclaimer: 'Independent project, not affiliated with Formula 1.', year: 2026, era: '2026',
  limits: { p_deploy_max_kw: 350, p_harvest_ft_max_kw: 250, delta_soc_max_mj: 4, harvest_per_lap_max_mj: 9, min_mass_kg: 768 },
  vehicle: { mass_kg: 778, rho: 1.18, cda_m2: 0.95, crr: 0.012, eta_drive: 0.92, p_ice_kw: 400, mc_n: 300, seed: 0,
    mass_kg_range: [-8, 12], cda_rel_range: [-0.15, 0.15], p_ice_kw_range: [-25, 25], eta_range: [-0.03, 0.03] },
  notes: { cda_m2: 'assumption: low-drag mode' }, model: { full_throttle_pct: 98, state_deadband_kw: 30, sg_window_s: 1.5 },
  states: {
    deploy: { label: 'Deploy', color: '#1f9e5a' }, harvest_ft: { label: 'Harvest', color: '#d62728' },
    ice_only: { label: 'ICE', color: '#7f7f7f' }, brake_part: { label: 'Brake', color: '#c7c7c7' },
  },
  sources: ['FastF1'], admin_token_required: false,
}

export const validation: ValidationOut = {
  checks: [
    { id: 'deploy_power', spec: 'TV-01', label: 'Deploy-phase median', truth: '350 kW', estimate: '350.0 kW', criterion: '±5 %', passed: true, known_limitation: false },
    { id: 'deploy_energy', spec: 'TV-01', label: 'Deployed energy', truth: '4.20 MJ', estimate: '4.19 MJ', criterion: '±5 %', passed: true, known_limitation: false },
    { id: 'pre_brake_harvest', spec: 'Known limitation', label: 'Harvest before braking', truth: '0.36 MJ', estimate: '0.48 MJ', criterion: 'reported', passed: true, known_limitation: true },
  ],
  passed: 3, total: 3,
  columns: { t: [0, 1], dist: [0, 50], v: [100, 150], p_elec_kw: [350, 350], p_lo_kw: [300, 300], p_hi_kw: [350, 350], p_true_kw: [350, 350], state: ['deploy', 'deploy'] },
  phases: { deploy: [0, 12] },
}
