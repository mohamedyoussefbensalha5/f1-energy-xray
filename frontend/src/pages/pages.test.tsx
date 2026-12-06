import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { api } from '../api/client'
import AppRoutes from '../App'
import { analysis, meta, trace, validation } from '../test/fixtures'

vi.mock('../api/client', async (orig) => {
  const mod = await orig<typeof import('../api/client')>()
  return {
    ...mod,
    api: {
      meta: vi.fn(), listAnalyses: vi.fn(), getAnalysis: vi.fn(), createAnalysis: vi.fn(),
      deleteAnalysis: vi.fn(), getTrace: vi.fn(), validation: vi.fn(), sensitivity: vi.fn(),
    },
  }
})
const m = vi.mocked(api)

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AppRoutes />
    </MemoryRouter>,
  )
}

beforeEach(() => {
  m.meta.mockResolvedValue(meta)
  m.listAnalyses.mockResolvedValue([analysis()])
  m.getAnalysis.mockResolvedValue(analysis())
  m.getTrace.mockImplementation((_id, d) => Promise.resolve(trace(d)))
  m.validation.mockResolvedValue(validation)
  m.sensitivity.mockResolvedValue({ v_kmh: 300, a: 2, p_nominal_kw: 102, rows: [] })
})

describe('Dashboard', () => {
  it('lists stored analyses and shows the API status', async () => {
    renderAt('/')
    expect(await screen.findByRole('link', { name: '2026 Italian Grand Prix Qualifying' })).toHaveAttribute('href', '/analyses/2')
    expect(screen.getByText('done')).toBeInTheDocument()
    expect(await screen.findByText(/API online/)).toBeInTheDocument()
  })

  it('queues an analysis and opens its page', async () => {
    m.createAnalysis.mockResolvedValue(analysis({ id: 5, status: 'queued', laps: [] }))
    m.getAnalysis.mockResolvedValue(analysis({ id: 5, status: 'running', progress: 'Fetching archive…', laps: [] }))
    renderAt('/')
    const form = await screen.findByRole('form', { name: 'Run an analysis' })
    const gp = within(form).getByRole('combobox', { name: /Grand Prix/ })
    await userEvent.clear(gp)
    await userEvent.type(gp, 'Suzuka')
    await userEvent.click(within(form).getByRole('button', { name: 'Run analysis' }))
    expect(m.createAnalysis).toHaveBeenCalledWith(expect.objectContaining({ gp: 'Suzuka', year: 2026, session: 'Q', synthetic: false }))
    expect(await screen.findByText('Fetching archive…')).toBeInTheDocument()
  })

  it('disables session fields for the synthetic demo', async () => {
    renderAt('/')
    const form = await screen.findByRole('form', { name: 'Run an analysis' })
    await userEvent.click(within(form).getByRole('checkbox'))
    expect(within(form).getByRole('combobox', { name: /Grand Prix/ })).toBeDisabled()
  })
})

describe('Analysis page', () => {
  it('shows KPIs with ranges, warnings, notes and the headline', async () => {
    renderAt('/analyses/2')
    expect((await screen.findAllByText('3.70–7.09 MJ', {}, { timeout: 3000 })).length).toBe(2)
    expect(screen.getByText('1 warning')).toBeInTheDocument()
    expect(screen.getByText(/before a brake onset/)).toBeInTheDocument()
    expect(screen.getByText(/80 % range 3.7-7.1 MJ/)).toBeInTheDocument()
    await waitFor(() => expect(m.getTrace).toHaveBeenCalledTimes(2))
    expect(await screen.findByTestId('track-map')).toBeInTheDocument()
  })

  it('switches driver when a row is clicked', async () => {
    renderAt('/analyses/2')
    expect(await screen.findByText('PIA deployed')).toBeInTheDocument()
    await userEvent.click(screen.getAllByText('RUS')[0])
    expect(await screen.findByText('RUS deployed')).toBeInTheDocument()
    expect(screen.getByText(/Regulation check:/)).toBeInTheDocument()
  })

  it('flags a lap with too little valid telemetry as incomplete', async () => {
    const a = analysis()
    a.laps[1] = { ...a.laps[1], warnings: [], kpis: { ...a.laps[1].kpis, valid_data_pct: 68 },
      notes: ['INCOMPLETE LAP: only 68 % of the lap has valid telemetry'] }
    m.getAnalysis.mockResolvedValue(a)
    renderAt('/analyses/2')
    expect(await screen.findByText('incomplete data')).toBeInTheDocument()
    expect(screen.getByText('68 %')).toBeInTheDocument()
    expect(screen.getAllByText('consistent')).toHaveLength(1)
  })

  it('reports a failed run with its error', async () => {
    m.getAnalysis.mockResolvedValue(analysis({ status: 'failed', error: 'SessionUnavailableError: no data', laps: [] }))
    renderAt('/analyses/2')
    expect(await screen.findByRole('alert')).toHaveTextContent('no data')
  })
})

describe('Validation page', () => {
  it('shows the live known-truth results', async () => {
    renderAt('/validation')
    expect(await screen.findByText('2/2')).toBeInTheDocument()
    expect(screen.getByText('Deployed energy')).toBeInTheDocument()
    expect(screen.getAllByText('reported').length).toBeGreaterThan(0)
  })
})

describe('Assumptions page', () => {
  it('lists assumptions with provenance and queries the sensitivity', async () => {
    renderAt('/assumptions')
    expect(await screen.findByText('assumption: low-drag mode')).toBeInTheDocument()
    await waitFor(() => expect(m.sensitivity).toHaveBeenCalled())
  })
})

describe('Routing', () => {
  it('renders the method page and a not-found page', async () => {
    renderAt('/method')
    expect(await screen.findByText('Equations')).toBeInTheDocument()
    render(<MemoryRouter initialEntries={['/nope']}><Routes><Route path="*" element={<AppRoutes />} /></Routes></MemoryRouter>)
    expect(await screen.findByText('Page not found.')).toBeInTheDocument()
  })
})
