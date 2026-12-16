import { parseIncidentList } from './incidents.js'

// These are the model names registered by the backend's current integration contract.
export const CURRENT_BACKEND_MODELS = Object.freeze(['person_detector', 'fire_smoke_detector', 'dangerous_item_detector', 'fall_detector'])

export function parseModelResponse(payload) {
  if (!payload || !Array.isArray(payload.models)) throw new Error('The models API returned an unexpected response.')
  if (payload.models.some(model => !model || typeof model.name !== 'string' || typeof model.ready !== 'boolean')) {
    throw new Error('The models API returned an invalid model record.')
  }
  return payload.models
}

export function modelReadiness(model) {
  if (model?.experimental === true || String(model?.status || '').toLowerCase() === 'experimental') return 'EXPERIMENTAL'
  if (model?.ready === true) return 'READY'
  if (model?.ready === false && typeof model.error === 'string' && model.error.trim()) return 'LOAD_FAILED'
  return 'NOT_CONFIGURED'
}

export function modelsWithRegistryState(models) {
  const returned = new Map(models.map(model => [model.name, model]))
  const names = [...new Set([...CURRENT_BACKEND_MODELS, ...models.map(model => model.name)])]
  return names.map(name => returned.get(name) || { name, ready: false, error: null, registry_missing: true })
}

export function buildIncidentAnalytics(payload) {
  const incidents = parseIncidentList(payload)
  const categories = new Map()
  const modes = { live: 0, simulation: 0, unspecified: 0 }
  const daily = new Map()
  let missingTimestamp = 0

  incidents.forEach(incident => {
    categories.set(incident.category, (categories.get(incident.category) || 0) + 1)
    if (incident.mode === 'live') modes.live += 1
    else if (incident.mode === 'simulation') modes.simulation += 1
    else modes.unspecified += 1
    const date = new Date(incident.timestamp)
    if (!Number.isFinite(date.getTime())) { missingTimestamp += 1; return }
    const day = date.toISOString().slice(0, 10)
    const counts = daily.get(day) || { live: 0, simulation: 0, unspecified: 0 }
    if (incident.mode === 'live') counts.live += 1
    else if (incident.mode === 'simulation') counts.simulation += 1
    else counts.unspecified += 1
    daily.set(day, counts)
  })

  return {
    total: incidents.length,
    categories: [...categories].map(([category, count]) => ({ category, count })).sort((a, b) => b.count - a.count || a.category.localeCompare(b.category)),
    modes,
    daily: [...daily].sort(([a], [b]) => a.localeCompare(b)).slice(-14).map(([date, counts]) => ({ date, ...counts })),
    missingTimestamp,
  }
}
