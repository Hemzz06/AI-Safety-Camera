import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { AlertTriangle, ArrowLeft, Check, ExternalLink, Filter, RefreshCw, Shield, X } from 'lucide-react'
import { api } from '../services/api.js'
import { availableSeverities, filterIncidents, INCIDENT_PAGE_SIZE, loadAllIncidents, paginateIncidents, parseEvidenceReference } from '../services/incidents.js'

const emptyFilters = { category: '', from: '', to: '', severity: '', mode: '', reviewStatus: '' }

function IncidentSource({ incident }) {
  const isSimulation = incident.mode === 'simulation'
  return <span className={`incident-source ${isSimulation ? 'incident-source-simulation' : 'incident-source-live'}`}>{isSimulation ? 'SIMULATION · DEMO' : incident.mode === 'live' ? 'LIVE' : 'MODE UNSPECIFIED'}</span>
}

function IncidentState({ state, error, retry, emptyMessage = 'No incidents match this view' }) {
  if (state === 'loading' || state === 'refreshing') return <p className="state-message" role="status"><span className="loader" />{state === 'refreshing' ? 'Refreshing incidents…' : 'Loading incidents from FastAPI…'}</p>
  if (state === 'error') return <div className="incident-state-error" role="alert"><AlertTriangle size={18} /><div><strong>Incident records are unavailable</strong><span>{error}</span></div><button className="button" onClick={retry}>Retry</button></div>
  if (state === 'empty') return <div className="incident-empty"><AlertTriangle size={22} /><strong>{emptyMessage}</strong><span>{emptyMessage === 'No incidents match this view' ? 'Try changing or clearing the filters. The API has not returned matching records.' : 'This record was not returned by the incidents API.'}</span><button className="button" onClick={retry}>Refresh incidents</button></div>
  return null
}

export function IncidentHistory({ revision = 0 }) {
  const [records, setRecords] = useState([])
  const [state, setState] = useState('loading')
  const [error, setError] = useState('')
  const [filters, setFilters] = useState(emptyFilters)
  const [page, setPage] = useState(1)
  const [reloadKey, setReloadKey] = useState(0)
  const hasRecordsRef = useRef(false)
  const load = useCallback(async () => {
    setState(hasRecordsRef.current ? 'refreshing' : 'loading')
    setError('')
    try {
      const data = await loadAllIncidents(api.incidents)
      setRecords(data)
      hasRecordsRef.current = data.length > 0
      setState(data.length ? 'ready' : 'empty')
    } catch (reason) {
      setError(reason?.message || 'Unable to retrieve incident records.')
      setState('error')
    }
  }, [])
  useEffect(() => { load() }, [load, revision, reloadKey])

  const categories = useMemo(() => [...new Set(records.map(record => record.category))].sort(), [records])
  const severities = useMemo(() => availableSeverities(records), [records])
  const filtered = useMemo(() => filterIncidents(records, filters), [records, filters])
  const pagination = paginateIncidents(filtered, page, INCIDENT_PAGE_SIZE)
  const updateFilter = (name, value) => { setFilters(current => ({ ...current, [name]: value })); setPage(1) }
  const resetFilters = () => { setFilters(emptyFilters); setPage(1) }
  const refresh = () => setReloadKey(key => key + 1)

  return <div className="page-stack incident-page">
    <div className="welcome-row"><div><p className="eyebrow">EVENT REVIEW</p><h1>Incident history</h1><p className="subheading">Records and review state reported by the FastAPI incidents API.</p></div><button className="button" onClick={refresh}><RefreshCw size={14} />Refresh</button></div>
    <section className="incident-filter-panel panel" aria-label="Incident filters"><div className="incident-filter-heading"><span><Filter size={15} />Filters</span><button className="incident-clear" onClick={resetFilters}>Clear filters</button></div><div className="incident-filters">
      <label>Event type<select aria-label="Filter by event type" value={filters.category} onChange={event => updateFilter('category', event.target.value)}><option value="">All event types</option>{categories.map(category => <option key={category} value={category}>{category}</option>)}</select></label>
      <label>From date<input aria-label="Filter from date" type="date" value={filters.from} onChange={event => updateFilter('from', event.target.value)} /></label>
      <label>To date<input aria-label="Filter to date" type="date" value={filters.to} onChange={event => updateFilter('to', event.target.value)} /></label>
      <label>Severity<select aria-label="Filter by severity" value={filters.severity} onChange={event => updateFilter('severity', event.target.value)} disabled={!severities.length}><option value="">{severities.length ? 'All severities' : 'Not supplied by API'}</option>{severities.map(severity => <option key={severity} value={severity}>{severity}</option>)}</select></label>
      <label>Source<select aria-label="Filter by mode" value={filters.mode} onChange={event => updateFilter('mode', event.target.value)}><option value="">Live and Demo</option><option value="live">Live</option><option value="demo">Demo · SIMULATION</option></select></label>
      <label>Review status<select aria-label="Filter by review status" value={filters.reviewStatus} onChange={event => updateFilter('reviewStatus', event.target.value)}><option value="">All review states</option><option value="pending">Pending</option><option value="reviewed">Reviewed</option><option value="dismissed">Dismissed</option></select></label>
    </div>{!severities.length && <p className="incident-contract-note">Severity is not a field in the current incident contract, so severity filtering is unavailable until the API returns it.</p>}</section>
    <section className="panel incident-history-panel"><div className="panel-heading"><div><p className="eyebrow">API RECORDS</p><h2>Incidents</h2></div><span className="count-label">{state === 'ready' || state === 'refreshing' ? `${pagination.total} matching` : '—'}</span></div>
      {state === 'loading' || state === 'error' ? <IncidentState state={state} error={error} retry={refresh} /> : pagination.total === 0 ? <IncidentState state="empty" retry={refresh} /> : <>
        <div className="incident-history-list">{pagination.items.map(incident => <article className="incident-history-row" key={incident.incident_id}><span className={`incident-marker ${incident.mode === 'simulation' ? 'marker-sim' : ''}`}><AlertTriangle size={16} /></span><div className="incident-history-main"><div className="incident-row-title"><strong>{incident.category}</strong><IncidentSource incident={incident} /></div><span>{new Date(incident.timestamp).toLocaleString()}{incident.session_id ? ` · Session ${incident.session_id}` : ''}</span><small>{incident.evidence_reference ? `Evidence: ${incident.evidence_reference}` : 'No evidence reference supplied'}</small></div><div className="incident-row-meta"><span className={`review-tag review-${incident.review_status}`}>{incident.review_status}</span><span className="incident-confidence">{incident.confidence == null ? 'Confidence unavailable' : `${(incident.confidence * 100).toFixed(1)}% confidence`}</span></div><Link className="button incident-open-link" to={`/incidents/${incident.incident_id}`}>Review <ExternalLink size={13} /></Link></article>)}</div>
        <nav className="incident-pagination" aria-label="Incident pages"><span>Page {pagination.page} of {pagination.pageCount} · {pagination.total} records</span><div><button className="button" onClick={() => setPage(current => Math.max(1, current - 1))} disabled={pagination.page <= 1}>Previous</button><button className="button" onClick={() => setPage(current => Math.min(pagination.pageCount, current + 1))} disabled={pagination.page >= pagination.pageCount}>Next</button></div></nav>
      </>}
    </section>
  </div>
}

export function IncidentDetail() {
  const { incidentId } = useParams()
  const [incident, setIncident] = useState(null)
  const [recordState, setRecordState] = useState('loading')
  const [error, setError] = useState('')
  const [session, setSession] = useState(null)
  const [sessionState, setSessionState] = useState('idle')
  const [actionState, setActionState] = useState('idle')
  const [actionError, setActionError] = useState('')
  const [clipUrl, setClipUrl] = useState('')
  const [clipState, setClipState] = useState('idle')
  const recordRequestRef = useRef(0)
  const reference = parseEvidenceReference(incident?.evidence_reference)
  const linkedSession = incident?.session_id || reference?.sessionId

  const loadRecord = useCallback(async () => {
    const requestId = ++recordRequestRef.current
    setRecordState('loading')
    setError('')
    try {
      const all = await loadAllIncidents(api.incidents)
      if (requestId !== recordRequestRef.current) return
      const found = all.find(item => String(item.incident_id) === incidentId)
    if (!found) { setIncident(null); setRecordState('empty'); return }
      setIncident(found)
      setRecordState('ready')
    } catch (reason) { if (requestId === recordRequestRef.current) { setError(reason?.message || 'Unable to load incident.'); setRecordState('error') } }
  }, [incidentId])
  useEffect(() => { loadRecord() }, [loadRecord])
  useEffect(() => { setClipUrl(''); setClipState('idle'); setActionError(''); setError(''); setSession(null); setSessionState('idle') }, [incidentId])
  useEffect(() => {
    let current = true
    if (!linkedSession) { setSession(null); setSessionState('empty'); return () => { current = false } }
    setSessionState('loading')
    api.session(linkedSession).then(data => { if (current) { setSession(data); setSessionState('ready') } }).catch(reason => { if (current) { setSession(null); setError(reason.message); setSessionState('error') } })
    return () => { current = false }
  }, [linkedSession])
  useEffect(() => () => { if (clipUrl) URL.revokeObjectURL(clipUrl) }, [clipUrl])

  const updateReview = async status => {
    if (!incident) return
    setActionState(status)
    setActionError('')
    try {
      const updated = await api.updateIncidentReview(incident.incident_id, status)
      setIncident(updated)
      setActionState('idle')
    } catch (reason) { setActionError(reason.message || 'Review update failed.'); setActionState('error') }
  }
  const loadClip = async () => {
    if (!linkedSession) return
    setClipState('loading')
    try {
      const blob = await api.annotatedVideo(linkedSession)
      const url = URL.createObjectURL(blob)
      setClipUrl(url)
      setClipState('ready')
    } catch (reason) { setClipState('error'); setActionError(reason.message || 'Annotated video is unavailable.') }
  }
  const evidenceRows = useMemo(() => {
    if (!Array.isArray(session?.detections)) return []
    return session.detections.filter(item => !reference || (item.frame_number >= reference.firstFrame && item.frame_number <= reference.lastFrame))
  }, [session, reference?.firstFrame, reference?.lastFrame])

  if (recordState === 'loading') return <div className="page-stack"><p role="status" className="state-message"><span className="loader" />Loading incident details…</p></div>
  if (recordState === 'error' || recordState === 'empty') return <div className="page-stack"><Link className="text-link" to="/incidents"><ArrowLeft size={14} /> Back to incident history</Link><IncidentState state={recordState === 'empty' ? 'empty' : 'error'} emptyMessage="Incident not found" error={error || 'This incident was not returned by the API.'} retry={loadRecord} /></div>

  const modelInfo = incident.model_name || incident.model || evidenceRows.find(item => item.model_name || item.model)?.model_name || evidenceRows.find(item => item.model)?.model
  const verificationReason = incident.verification_reason || incident.verification_details || null
  return <div className="page-stack incident-detail-page">
    <Link className="text-link incident-back" to="/incidents"><ArrowLeft size={14} /> Back to incident history</Link>
    <div className="welcome-row"><div><p className="eyebrow">INCIDENT REVIEW · #{incident.incident_id}</p><h1>{incident.category}</h1><p className="subheading">{new Date(incident.timestamp).toLocaleString()}</p></div><IncidentSource incident={incident} /></div>
    <div className="incident-detail-grid"><div className="incident-detail-main">
      <section className="panel"><div className="panel-heading"><div><p className="eyebrow">INCIDENT RECORD</p><h2>Summary</h2></div><span className={`review-tag review-${incident.review_status}`}>{incident.review_status}</span></div>
        <dl className="incident-facts"><div><dt>Event type</dt><dd>{incident.category}</dd></div><div><dt>Confidence</dt><dd>{incident.confidence == null ? 'Not supplied by API' : `${(incident.confidence * 100).toFixed(1)}%`}</dd></div><div><dt>Severity</dt><dd>{incident.severity || 'Not supplied by API'}</dd></div><div><dt>Mode</dt><dd>{incident.mode === 'simulation' ? 'SIMULATION · DEMO' : incident.mode === 'live' ? 'LIVE' : 'Not supplied by API'}</dd></div><div><dt>Model</dt><dd>{modelInfo || 'Not supplied by incident or detection metadata'}</dd></div><div><dt>Session</dt><dd>{linkedSession || 'No linked session'}</dd></div><div><dt>Evidence reference</dt><dd>{incident.evidence_reference || 'No evidence reference supplied'}</dd></div></dl>
      </section>
      <section className="panel"><div className="panel-heading"><div><p className="eyebrow">VERIFICATION</p><h2>Verification reason</h2></div><Shield size={17} /></div>{verificationReason ? <p className="incident-reason">{verificationReason}</p> : <p className="incident-reason unavailable">The incidents API does not include a verification reason.{reference ? ` It links to session ${reference.sessionId}, frames ${reference.firstFrame}–${reference.lastFrame}.` : ''}</p>}{sessionState === 'error' && <p className="state-message state-error" role="alert">Linked session metadata could not be loaded: {error}</p>}</section>
      <section className="panel"><div className="panel-heading"><div><p className="eyebrow">LINKED DETECTIONS</p><h2>Evidence metadata</h2></div><span className="count-label">{sessionState === 'ready' ? `${evidenceRows.length} records` : '—'}</span></div>{sessionState === 'loading' ? <p className="state-message" role="status"><span className="loader" />Loading linked session metadata…</p> : !linkedSession ? <p className="state-message">This incident has no linked session evidence.</p> : sessionState === 'error' ? <p className="state-message state-error">Linked session records are unavailable.</p> : evidenceRows.length ? <div className="incident-evidence-list">{evidenceRows.map((item, index) => <div className="detection-row" key={item.detection_id || `${item.frame_number}-${item.category}-${index}`}><span className={`category-dot category-${item.category}`} /><strong>{item.category}</strong><span>{Number.isFinite(item.confidence) ? `${(item.confidence * 100).toFixed(1)}%` : 'Confidence unavailable'}</span><time>{Number.isFinite(item.timestamp_seconds) ? `${item.timestamp_seconds.toFixed(3)}s` : item.timestamp || `Frame ${item.frame_number ?? '—'}`}</time></div>)}</div> : <p className="state-message">The API returned no linked detection metadata for this evidence reference.</p>}</section>
      <section className="panel"><div className="panel-heading"><div><p className="eyebrow">EVIDENCE MEDIA</p><h2>Available clip</h2></div></div>{clipUrl ? <video aria-label="Annotated source session" className="incident-evidence-video" controls src={clipUrl}>Annotated source session</video> : session?.status === 'completed' && linkedSession ? <><p className="incident-media-note">The backend can provide the annotated source session. It is the full session video; the API does not crop an incident-only clip or expose evidence still images.</p><button className="button button-primary" onClick={loadClip} disabled={clipState === 'loading'}><ExternalLink size={14} />{clipState === 'loading' ? 'Loading annotated video…' : 'Load annotated session video'}</button>{clipState === 'error' && <p role="alert" className="demo-error">{actionError}</p>}</> : <p className="state-message">{sessionState === 'loading' ? 'Checking linked session…' : 'No evidence image or completed video is available from the current API response.'}</p>}</section>
    </div><aside className="incident-detail-side"><section className="panel"><div className="panel-heading"><div><p className="eyebrow">REVIEW ACTIONS</p><h2>Update review status</h2></div></div><p className="incident-review-help">Actions below map directly to the backend review status values.</p><div className="incident-review-actions"><button className="button button-primary" onClick={() => updateReview('reviewed')} disabled={incident.review_status === 'reviewed' || actionState === 'reviewed'}><Check size={14} />{actionState === 'reviewed' ? 'Saving…' : 'Acknowledge'}</button><button className="button button-danger" onClick={() => updateReview('dismissed')} disabled={incident.review_status === 'dismissed' || actionState === 'dismissed'}><X size={14} />{actionState === 'dismissed' ? 'Saving…' : 'Mark false positive'}</button></div><p className="incident-contract-note">Resolve is not supported by the current backend API. Only pending, reviewed, and dismissed are accepted.</p>{actionError && clipState !== 'error' && <p className="demo-error" role="alert">{actionError}</p>}</section></aside></div>
  </div>
}
