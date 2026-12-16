export const INCIDENT_PAGE_SIZE = 20
const API_MAX_LIMIT = 500

export function parseIncidentList(payload) {
  if (!Array.isArray(payload)) throw new Error('The incidents API returned an unexpected response.')
  return payload.map((item, index) => {
    if (!item || !Number.isInteger(item.incident_id) || typeof item.category !== 'string' || typeof item.timestamp !== 'string') {
      throw new Error(`The incidents API returned an invalid record at position ${index + 1}.`)
    }
    return item
  })
}

export async function loadAllIncidents(fetchPage) {
  const all = []
  for (let offset = 0; ; offset += API_MAX_LIMIT) {
    const page = parseIncidentList(await fetchPage({ limit: API_MAX_LIMIT, offset }))
    all.push(...page)
    if (page.length < API_MAX_LIMIT) return all
  }
}

export function filterIncidents(records, filters) {
  const from = filters.from ? new Date(`${filters.from}T00:00:00`).getTime() : -Infinity
  const to = filters.to ? new Date(`${filters.to}T23:59:59.999`).getTime() : Infinity
  return records.filter(record => {
    const timestamp = Date.parse(record.timestamp)
    if (filters.category && record.category !== filters.category) return false
    if (filters.mode && (filters.mode === 'demo' ? record.mode !== 'simulation' : record.mode !== filters.mode)) return false
    if (filters.reviewStatus && record.review_status !== filters.reviewStatus) return false
    if (filters.severity && record.severity !== filters.severity) return false
    if (filters.from && (!Number.isFinite(timestamp) || timestamp < from)) return false
    if (filters.to && (!Number.isFinite(timestamp) || timestamp > to)) return false
    return true
  })
}

export function paginateIncidents(records, page, pageSize = INCIDENT_PAGE_SIZE) {
  const pageCount = Math.max(1, Math.ceil(records.length / pageSize))
  const currentPage = Math.min(Math.max(1, page), pageCount)
  return { items: records.slice((currentPage - 1) * pageSize, currentPage * pageSize), page: currentPage, pageCount, total: records.length }
}

export function parseEvidenceReference(reference) {
  if (typeof reference !== 'string') return null
  const match = /^session:([^:]+):frames:(\d+)-(\d+)$/.exec(reference)
  if (!match) return null
  const firstFrame = Number(match[2])
  const lastFrame = Number(match[3])
  if (!Number.isSafeInteger(firstFrame) || !Number.isSafeInteger(lastFrame) || firstFrame < 1 || lastFrame < firstFrame) return null
  return { sessionId: match[1], firstFrame, lastFrame }
}

export function availableSeverities(records) {
  return [...new Set(records.map(record => record.severity).filter(value => typeof value === 'string' && value.length > 0))].sort()
}
