import { useEffect, useState } from 'react'
import { NavLink, Outlet } from 'react-router-dom'
import { api, getAdminToken, setAdminToken } from '../api/client'

const NAV = [
  { to: '/', label: 'Analyses', end: true },
  { to: '/validation', label: 'Validation' },
  { to: '/assumptions', label: 'Assumptions & sensitivity' },
  { to: '/method', label: 'Method' },
]

export const DISCLAIMER =
  'Independent project, not affiliated with Formula 1, the FIA or any team. F1 and related marks are trademarks of Formula One Licensing B.V.'

export default function Layout() {
  const [apiUp, setApiUp] = useState<boolean | null>(null)
  const [needsToken, setNeedsToken] = useState(false)
  const [token, setToken] = useState(getAdminToken())

  useEffect(() => {
    api.meta().then((m) => { setApiUp(true); setNeedsToken(m.admin_token_required) })
      .catch(() => setApiUp(false))
  }, [])

  return (
    <div className="flex min-h-full flex-col md:flex-row">
      {/* The coloured column stretches with the page; its content stays in view. */}
      <aside className="border-b border-line bg-panel md:w-64 md:shrink-0 md:border-r md:border-b-0">
        <div className="md:sticky md:top-0">
        <div className="flex items-center gap-3 px-5 py-5">
          <svg viewBox="0 0 32 32" className="h-8 w-8" aria-hidden>
            <rect width="32" height="32" rx="7" fill="#16213a" />
            <path d="M6 22 L12 10 L16 18 L20 8 L26 22" fill="none" stroke="#1f9e5a" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
          <div>
            <div className="text-sm font-semibold">F1 Energy X-Ray</div>
            <div className="text-[11px] text-muted">MGU-K estimates · public data</div>
          </div>
        </div>
        <nav className="flex gap-1 overflow-x-auto px-3 pb-3 md:flex-col md:pb-0" aria-label="Main">
          {NAV.map((n) => (
            <NavLink
              key={n.to}
              to={n.to}
              end={n.end}
              className={({ isActive }) =>
                `whitespace-nowrap rounded-lg px-3 py-2 text-sm transition-colors ${isActive ? 'bg-panel-2 font-semibold text-text' : 'text-muted hover:bg-panel-2/60 hover:text-text'}`
              }
            >
              {n.label}
            </NavLink>
          ))}
        </nav>
        <div className="hidden px-5 pt-6 text-xs text-muted md:block">
          <div className="flex items-center gap-2">
            <span className={`h-2 w-2 rounded-full ${apiUp === null ? 'bg-slate-500' : apiUp ? 'bg-emerald-400' : 'bg-red-400'}`} />
            API {apiUp === null ? 'checking…' : apiUp ? 'online' : 'offline'}
          </div>
          {needsToken && (
            <label className="mt-4 block">
              <span className="mb-1 block">Operator token</span>
              <input
                type="password"
                value={token}
                onChange={(e) => { setToken(e.target.value); setAdminToken(e.target.value) }}
                placeholder="required to run analyses"
                className="w-full rounded-md border border-line bg-ink px-2 py-1 text-text"
              />
            </label>
          )}
        </div>
        </div>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 md:px-8 md:py-8">
          <Outlet />
        </main>
        <footer className="border-t border-line px-4 py-4 text-center text-[11px] text-muted md:px-8">
          {DISCLAIMER} All values are model estimates with uncertainty ranges.
        </footer>
      </div>
    </div>
  )
}
