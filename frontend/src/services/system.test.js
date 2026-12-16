import { describe, expect, it } from 'vitest'
import { buildIncidentAnalytics, modelReadiness, modelsWithRegistryState, parseModelResponse } from './system.js'

describe('model health response handling', () => {
  it('validates model registry payloads', () => {
    expect(parseModelResponse({ models: [{ name: 'person_detector', ready: true, error: null }] })).toHaveLength(1)
    expect(() => parseModelResponse({})).toThrow(/unexpected response/)
    expect(() => parseModelResponse({ models: [{ name: 'bad', ready: 'yes' }] })).toThrow(/invalid model/)
  })

  it('maps only API readiness/error/experimental fields to visible statuses', () => {
    expect(modelReadiness({ name: 'm', ready: true })).toBe('READY')
    expect(modelReadiness({ name: 'm', ready: false, error: 'checkpoint missing' })).toBe('LOAD_FAILED')
    expect(modelReadiness({ name: 'm', ready: false, error: null })).toBe('NOT_CONFIGURED')
    expect(modelReadiness({ name: 'm', ready: false, experimental: true })).toBe('EXPERIMENTAL')
    const normalized = modelsWithRegistryState([{ name: 'person_detector', ready: true }])
    expect(normalized.find(model => model.name === 'fire_smoke_detector')).toMatchObject({ registry_missing: true })
    expect(modelReadiness(normalized.find(model => model.name === 'fire_smoke_detector'))).toBe('NOT_CONFIGURED')
  })
})

describe('incident record aggregates', () => {
  it('groups actual incident records by category, recorded mode, and valid date', () => {
    const report = buildIncidentAnalytics([
      { incident_id: 1, category: 'fire', confidence: 0.8, timestamp: '2026-11-20T12:00:00Z', mode: 'live', review_status: 'pending' },
      { incident_id: 2, category: 'smoke', confidence: null, timestamp: '2026-11-20T13:00:00Z', mode: 'simulation', review_status: 'reviewed' },
      { incident_id: 3, category: 'fire', confidence: 0.7, timestamp: 'not-a-date', mode: 'unclassified', review_status: 'pending' },
    ])
    expect(report.total).toBe(3)
    expect(report.categories).toEqual([{ category: 'fire', count: 2 }, { category: 'smoke', count: 1 }])
    expect(report.modes).toEqual({ live: 1, simulation: 1, unspecified: 1 })
    expect(report.daily).toEqual([{ date: '2026-11-20', live: 1, simulation: 1, unspecified: 0 }])
    expect(report.missingTimestamp).toBe(1)
  })

  it('returns no fabricated metrics for an empty list', () => {
    expect(buildIncidentAnalytics([])).toEqual({ total: 0, categories: [], modes: { live: 0, simulation: 0, unspecified: 0 }, daily: [], missingTimestamp: 0 })
  })
})
