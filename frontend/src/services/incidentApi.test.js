import { afterEach, describe, expect, it, vi } from 'vitest'
import { API_BASE_URL, api } from './api.js'

afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals() })

describe('incident API client', () => {
  it('uses the documented list and review routes with the supported statuses', async () => {
    const fetch = vi.fn().mockResolvedValue({ ok: true, status: 200, json: async () => ({ incident_id: 12, review_status: 'dismissed' }) })
    vi.stubGlobal('fetch', fetch)
    await expect(api.updateIncidentReview(12, 'dismissed')).resolves.toMatchObject({ incident_id: 12, review_status: 'dismissed' })
    expect(fetch).toHaveBeenCalledWith(`${API_BASE_URL}/incidents/12/review`, expect.objectContaining({
      method: 'PATCH', headers: { Accept: 'application/json', 'Content-Type': 'application/json' }, body: JSON.stringify({ review_status: 'dismissed' }),
    }))
  })

  it('reads only the backend annotated-video evidence route', async () => {
    const media = new Blob(['video'], { type: 'video/mp4' })
    const fetch = vi.fn().mockResolvedValue({ ok: true, status: 200, blob: async () => media })
    vi.stubGlobal('fetch', fetch)
    await expect(api.annotatedVideo('session-9')).resolves.toBe(media)
    expect(fetch).toHaveBeenCalledWith(`${API_BASE_URL}/sessions/session-9/annotated-video`, { headers: { Accept: 'video/mp4' } })
  })
})
