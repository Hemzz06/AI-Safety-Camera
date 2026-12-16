import { describe, expect, it, vi } from 'vitest'
import { availableSeverities, filterIncidents, loadAllIncidents, paginateIncidents, parseEvidenceReference, parseIncidentList } from './incidents.js'

const records = [
  { incident_id: 1, category: 'fire', timestamp: '2026-11-20T12:00:00Z', confidence: 0.81, mode: 'live', review_status: 'pending' },
  { incident_id: 2, category: 'smoke', timestamp: '2026-11-21T12:00:00Z', confidence: null, mode: 'simulation', review_status: 'reviewed' },
  { incident_id: 3, category: 'fire', timestamp: '2026-11-22T12:00:00Z', confidence: 0.9, mode: 'simulation', review_status: 'dismissed' },
]

describe('incident data handling', () => {
  it('parses actual list responses and rejects unexpected records', () => {
    expect(parseIncidentList(records)).toHaveLength(3)
    expect(() => parseIncidentList({ items: records })).toThrow(/unexpected response/)
    expect(() => parseIncidentList([{ incident_id: 'bad' }])).toThrow(/invalid record/)
  })

  it('walks the backend limit/offset pages until the result set ends', async () => {
    const fetchPage = vi.fn(({ limit, offset }) => offset === 0 ? [...records, ...Array.from({ length: 497 }, (_, index) => ({ ...records[0], incident_id: index + 4 }))] : [])
    const all = await loadAllIncidents(fetchPage)
    expect(all).toHaveLength(500)
    expect(fetchPage).toHaveBeenNthCalledWith(1, { limit: 500, offset: 0 })
    expect(fetchPage).toHaveBeenNthCalledWith(2, { limit: 500, offset: 500 })
  })

  it('filters event category, date, source and review status using returned fields', () => {
    expect(filterIncidents(records, { category: 'fire', from: '2026-11-21', to: '', severity: '', mode: '', reviewStatus: '' }).map(x => x.incident_id)).toEqual([3])
    expect(filterIncidents(records, { ...{}, category: '', from: '', to: '', severity: '', mode: 'demo', reviewStatus: 'reviewed' }).map(x => x.incident_id)).toEqual([2])
    expect(filterIncidents(records, { category: '', from: '', to: '', severity: '', mode: 'live', reviewStatus: '' }).map(x => x.incident_id)).toEqual([1])
    expect(availableSeverities(records)).toEqual([])
    expect(availableSeverities([{ severity: 'high' }, { severity: 'low' }, { severity: 'high' }])).toEqual(['high', 'low'])
  })

  it('paginates filtered records and clamps page boundaries', () => {
    expect(paginateIncidents(records, 2, 2)).toMatchObject({ items: [records[2]], page: 2, pageCount: 2, total: 3 })
    expect(paginateIncidents(records, 9, 2).page).toBe(2)
    expect(paginateIncidents([], 1)).toMatchObject({ items: [], pageCount: 1, total: 0 })
  })

  it('parses only verifiable session frame references', () => {
    expect(parseEvidenceReference('session:abc-123:frames:8-19')).toEqual({ sessionId: 'abc-123', firstFrame: 8, lastFrame: 19 })
    expect(parseEvidenceReference('session:abc:frames:20-2')).toBeNull()
    expect(parseEvidenceReference('/private/path/image.jpg')).toBeNull()
  })
})
