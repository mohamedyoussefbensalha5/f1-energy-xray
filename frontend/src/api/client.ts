// Typed client for the F1 Energy X-Ray API.
import type {
  Analysis,
  AnalysisCreate,
  AnalysisSummary,
  LapTrace,
  Meta,
  SensitivityOut,
  ValidationOut,
  VehicleOverrides,
} from './types'

const BASE = (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/$/, '') ?? ''
const TOKEN_KEY = 'xray-admin-token'

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

export function getAdminToken(): string {
  return localStorage.getItem(TOKEN_KEY) ?? ''
}

export function setAdminToken(token: string): void {
  if (token) localStorage.setItem(TOKEN_KEY, token)
  else localStorage.removeItem(TOKEN_KEY)
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  if (init.body) headers.set('Content-Type', 'application/json')
  const token = getAdminToken()
  if (token && init.method && init.method !== 'GET') headers.set('X-Admin-Token', token)
  const res = await fetch(`${BASE}${path}`, { ...init, headers })
  if (!res.ok) {
    let detail = res.statusText
    try {
      const body = await res.json()
      detail = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail)
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(res.status, detail || `HTTP ${res.status}`)
  }
  return (res.status === 204 ? undefined : await res.json()) as T
}

export const api = {
  meta: (year = 2026) => request<Meta>(`/api/meta?year=${year}`),
  listAnalyses: () => request<AnalysisSummary[]>('/api/analyses'),
  getAnalysis: (id: number) => request<Analysis>(`/api/analyses/${id}`),
  createAnalysis: (body: AnalysisCreate) =>
    request<Analysis>('/api/analyses', { method: 'POST', body: JSON.stringify(body) }),
  deleteAnalysis: (id: number) => request<void>(`/api/analyses/${id}`, { method: 'DELETE' }),
  getTrace: (id: number, driver: string) =>
    request<LapTrace>(`/api/analyses/${id}/laps/${encodeURIComponent(driver)}`),
  validation: () => request<ValidationOut>('/api/validation'),
  sensitivity: (v_kmh: number, a: number, overrides?: VehicleOverrides) =>
    request<SensitivityOut>('/api/sensitivity', {
      method: 'POST',
      body: JSON.stringify({ v_kmh, a, overrides: overrides ?? null }),
    }),
}
