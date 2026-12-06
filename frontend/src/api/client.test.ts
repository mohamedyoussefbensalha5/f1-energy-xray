import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, api, setAdminToken } from './client'

function mockFetch(status: number, body: unknown) {
  const fn = vi.fn().mockResolvedValue({
    ok: status >= 200 && status < 300,
    status,
    statusText: 'status',
    json: () => Promise.resolve(body),
  })
  vi.stubGlobal('fetch', fn)
  return fn
}

afterEach(() => {
  setAdminToken('')
  vi.unstubAllGlobals()
})

describe('api client', () => {
  it('GETs JSON from the API', async () => {
    const f = mockFetch(200, [{ id: 1 }])
    await expect(api.listAnalyses()).resolves.toEqual([{ id: 1 }])
    expect(f.mock.calls[0][0]).toBe('/api/analyses')
  })

  it('POSTs a JSON body and sends the operator token on writes only', async () => {
    setAdminToken('tok')
    const f = mockFetch(202, { id: 7 })
    await api.createAnalysis({ year: 2026, gp: 'Monza', session: 'Q', drivers: 'top4', source: 'auto', synthetic: false })
    const [, init] = f.mock.calls[0]
    expect(init.method).toBe('POST')
    expect(JSON.parse(init.body).gp).toBe('Monza')
    expect((init.headers as Headers).get('X-Admin-Token')).toBe('tok')
    expect((init.headers as Headers).get('Content-Type')).toBe('application/json')

    mockFetch(200, {})
    await api.meta()
    const getInit = (fetch as unknown as ReturnType<typeof vi.fn>).mock.calls[0][1]
    expect((getInit.headers as Headers).get('X-Admin-Token')).toBeNull()
  })

  it('raises ApiError with the server detail', async () => {
    mockFetch(404, { detail: 'Analysis 9 not found.' })
    const err = await api.getAnalysis(9).catch((e) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect(err.status).toBe(404)
    expect(err.message).toBe('Analysis 9 not found.')
  })

  it('handles 204 No Content', async () => {
    mockFetch(204, null)
    await expect(api.deleteAnalysis(3)).resolves.toBeUndefined()
  })
})
