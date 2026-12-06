// Mirror of backend/app/schemas.py (the API contract).

export type Status = 'queued' | 'running' | 'done' | 'failed'
export type EnergyState = 'deploy' | 'ice_only' | 'harvest_ft' | 'brake_part'
export type Source = 'auto' | 'fastf1' | 'tracinginsights'

export interface VehicleOverrides {
  mass_kg?: number
  cda_m2?: number
  p_ice_kw?: number
  eta_drive?: number
}

export interface AnalysisCreate {
  year: number
  gp: string
  session: string
  drivers: string
  source: Source
  synthetic: boolean
  monte_carlo?: boolean
  adaptive?: boolean
  overrides?: VehicleOverrides | null
}

export interface LapKpis {
  deployed_mj: number
  harvested_ft_mj: number
  harvested_ft_pre_brake_mj: number
  pct_deploy: number
  pct_ice_only: number
  pct_harvest_ft: number
  pct_brake_part: number
  lap_time_s: number
  deployed_p10_mj: number | null
  deployed_p50_mj: number | null
  deployed_p90_mj: number | null
  harvested_ft_p10_mj: number | null
  harvested_ft_p90_mj: number | null
  valid_data_pct: number
}

export interface LapSummary {
  rank: number
  driver: string
  team: string
  lap_number: number | null
  lap_time_s: number | null
  fastest_lap_number: number | null
  fastest_lap_time_s: number | null
  clean_air: boolean | null
  lap_description: string
  kpis: LapKpis
  warnings: string[]
  notes: string[]
  cut_points_m: number[]
  elapsed_s: number
}

export interface AnalysisSummary {
  id: number
  created_at: string
  finished_at: string | null
  year: number
  gp: string
  session: string
  drivers: string
  source_requested: string
  synthetic: boolean
  status: Status
  progress: string
  source_used: string | null
  context: string | null
  error: string | null
}

export interface Analysis extends AnalysisSummary {
  params: {
    overrides?: VehicleOverrides
    monte_carlo?: boolean
    adaptive?: boolean
    effective_config?: Record<string, number>
  }
  laps: LapSummary[]
  headline: string | null
}

export interface TraceColumns {
  t: number[]
  dist: number[]
  v: number[]
  a: number[]
  throttle: number[]
  brake: number[]
  p_elec_kw: (number | null)[]
  p_lo_kw: (number | null)[]
  p_hi_kw: (number | null)[]
  state: EnergyState[]
  x?: number[]
  y?: number[]
}

export interface Limits {
  p_deploy_max_kw: number
  p_harvest_ft_max_kw: number
  delta_soc_max_mj: number
  harvest_per_lap_max_mj: number
  min_mass_kg: number
}

export interface LapTrace {
  driver: string
  context: string | null
  synthetic: boolean
  limits: Limits
  columns: TraceColumns
}

export interface SensitivityRow {
  parameter: string
  low: number
  high: number
  dp_low_kw: number
  dp_high_kw: number
  span_kw: number
}

export interface SensitivityOut {
  v_kmh: number
  a: number
  p_nominal_kw: number
  rows: SensitivityRow[]
}

export interface ValidationCheck {
  id: string
  spec: string
  label: string
  truth: string
  estimate: string
  criterion: string
  passed: boolean
  known_limitation: boolean
}

export interface ValidationOut {
  checks: ValidationCheck[]
  passed: number
  total: number
  columns: {
    t: number[]
    dist: number[]
    v: number[]
    p_elec_kw: (number | null)[]
    p_lo_kw: (number | null)[]
    p_hi_kw: (number | null)[]
    p_true_kw: (number | null)[]
    state: EnergyState[]
  }
  phases: Record<string, [number, number]>
}

export interface Meta {
  version: string
  disclaimer: string
  year: number
  era: string
  limits: Limits
  vehicle: Record<string, number | number[]>
  notes: Record<string, string>
  model: Record<string, number>
  states: Record<EnergyState, { label: string; color: string }>
  sources: string[]
  admin_token_required: boolean
}
