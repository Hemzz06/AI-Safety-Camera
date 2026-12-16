import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Activity, AlertTriangle, BarChart3, CheckCircle2, Clock3, Cpu, RefreshCw, Server, Shield, Wifi, WifiOff } from 'lucide-react'
import { api } from '../services/api.js'
import { loadAllIncidents } from '../services/incidents.js'
import { buildIncidentAnalytics, modelReadiness, modelsWithRegistryState } from '../services/system.js'

const stateClass = value => value === 'READY' ? 'status-good' : value === 'LOAD_FAILED' ? 'status-bad' : value === 'EXPERIMENTAL' ? 'status-experimental' : 'status-muted'
const formatDateTime = value => value ? new Date(value).toLocaleString() : 'No successful update yet'

export function SystemHealthPanel({ health, lastSuccessfulUpdate, liveCamera, websocketStatus }) {
  const online = health.state !== 'error' && health.data?.status === 'ok'
  return <article className="panel system-health-panel"><div className="panel-heading"><div><p className="eyebrow">SYSTEM HEALTH</p><h2>Service connections</h2></div><Server size={17} /></div>
    <div className="system-health-grid">
      <div className="system-health-tile"><span>Backend connectivity</span><strong className={online ? 'health-value-good' : health.state === 'error' ? 'health-value-bad' : ''}>{health.state === 'loading' ? 'Checking' : health.state === 'error' ? 'Offline' : health.data?.status === 'ok' ? 'Connected' : 'Unknown'}</strong><small>{health.data?.service || health.error || 'Process health only'}</small></div>
      <div className="system-health-tile"><span>Active processing jobs</span><strong>Unavailable</strong><small>The API does not expose a session list or active-job count.</small></div>
      <div className="system-health-tile"><span>Live camera</span><strong className={liveCamera?.socket === 'connected' ? 'health-value-good' : ''}>{liveCamera?.camera === 'active' ? `Camera ${liveCamera.socket}` : liveCamera?.camera === 'requesting' || liveCamera?.camera === 'connecting' ? liveCamera.camera : 'Not active'}</strong><small>{liveCamera?.sessionId ? `Session ${liveCamera.sessionId}` : 'Live connection status from the monitoring page'}</small></div>
      <div className="system-health-tile"><span>Events WebSocket</span><strong className={websocketStatus === 'connected' ? 'health-value-good' : websocketStatus === 'offline' ? 'health-value-bad' : ''}>{websocketStatus || 'Unknown'}</strong><small>Incident and processing notifications</small></div>
      <div className="system-health-tile system-update-tile"><span>Last successful update</span><strong><Clock3 size={14} />{formatDateTime(lastSuccessfulUpdate)}</strong><small>Most recent successful frontend health, model, or incident API response</small></div>
    </div>
    {health.state === 'error' && <p className="state-message state-error" role="alert"><WifiOff size={15} />{health.error || 'Backend health endpoint is unavailable.'}</p>}
  </article>
}

function ModelStatus({ model, busy, actionError, retry }) {
  const readiness = modelReadiness(model)
  const metadata = Object.entries(model).filter(([key, value]) => !['name', 'ready', 'error', 'registry_missing'].includes(key) && (typeof value === 'string' || typeof value === 'number' || typeof value === 'boolean'))
  return <article className="model-health-card"><div className="model-health-head"><div className="model-health-title"><span className="service-mark"><Cpu size={17} /></span><div><strong>{model.name}</strong><span>{model.registry_missing ? 'Not returned by the backend model registry' : 'Backend model registry entry'}</span></div></div><span className={`model-state-badge ${stateClass(readiness)}`}><span className="status-dot" />{readiness}</span></div>
    {model.error && <p className="model-load-error" role="status"><AlertTriangle size={14} />{model.error}</p>}
    {metadata.length > 0 && <dl className="model-metadata">{metadata.map(([key, value]) => <div key={key}><dt>{key.replaceAll('_', ' ')}</dt><dd>{String(value)}</dd></div>)}</dl>}
    {model.metadata && typeof model.metadata === 'object' && <details className="model-extra-metadata"><summary>Additional metadata returned by API</summary><pre>{JSON.stringify(model.metadata, null, 2)}</pre></details>}
    {!model.registry_missing && readiness !== 'READY' && readiness !== 'EXPERIMENTAL' && <div className="model-retry-row"><button className="button" onClick={() => retry(model.name)} disabled={busy}>{busy ? 'Loading model…' : 'Retry model load'}</button>{actionError && <span role="alert">{actionError}</span>}</div>}
  </article>
}

export function ModelsHealthPage({ data }) {
  const { models } = data
  const [busyModel, setBusyModel] = useState('')
  const [errors, setErrors] = useState({})
  const registered = useMemo(() => models.state === 'ready' || models.state === 'empty' ? modelsWithRegistryState(models.data) : [], [models.state, models.data])
  const retry = async name => {
    setBusyModel(name)
    setErrors(current => ({ ...current, [name]: '' }))
    try { await api.loadModel(name); await data.refresh() }
    catch (error) { setErrors(current => ({ ...current, [name]: error.message || 'Model load failed.' })) }
    finally { setBusyModel('') }
  }
  const readyCount = registered.filter(model => modelReadiness(model) === 'READY').length
  return <div className="page-stack system-page">
    <div className="welcome-row"><div><p className="eyebrow">PLATFORM STATUS</p><h1>Models / Health</h1><p className="subheading">Readiness and errors reported by the connected backend.</p></div><button className="button" onClick={data.refresh}><RefreshCw size={14} />Refresh status</button></div>
    <SystemHealthPanel health={data.health} lastSuccessfulUpdate={data.lastSuccessfulUpdate} liveCamera={data.liveCamera} websocketStatus={data.socketStatus} />
    <section className="panel model-health-panel"><div className="panel-heading"><div><p className="eyebrow">MODEL REGISTRY</p><h2>Readiness</h2></div><span className="count-label">{models.state === 'ready' || models.state === 'empty' ? `${readyCount} READY · ${registered.length} tracked entries` : '—'}</span></div>
      {models.state === 'loading' || models.state === 'refreshing' ? <p className="state-message" role="status"><span className="loader" />Loading model readiness from API…</p> : models.state === 'error' ? <p className="state-message state-error" role="alert"><WifiOff size={15} />{models.error}</p> : registered.length ? <div className="model-health-list">{registered.map(model => <ModelStatus key={model.name} model={model} busy={busyModel === model.name} actionError={errors[model.name]} retry={retry} />)}</div> : <p className="state-message">No registered models were returned by the model API.</p>}
      <p className="data-note"><Shield size={14} />Status labels are determined from model registry fields. EXPERIMENTAL appears only if the API marks a model experimental.</p>
    </section>
  </div>
}

function TrendChart({ rows }) {
  if (!rows.length) return <p className="state-message">No valid incident timestamps were returned; date trends are unavailable.</p>
  const width = 720; const height = 230; const left = 28; const right = 16; const top = 22; const bottom = 37
  const innerWidth = width - left - right; const innerHeight = height - top - bottom
  const maxValue = Math.max(1, ...rows.map(row => row.live + row.simulation + row.unspecified))
  const slot = innerWidth / rows.length
  const barWidth = Math.min(30, slot * 0.58)
  return <div className="trend-chart-wrap"><svg className="incident-trend-chart" viewBox={`0 0 ${width} ${height}`} role="img" aria-label={`Incident counts by date for ${rows.length} dates, separated into live, simulation and unspecified mode`}>
    <line x1={left} y1={top + innerHeight} x2={width - right} y2={top + innerHeight} stroke="currentColor" className="chart-axis" />
    {rows.map((row, index) => {
      const total = row.live + row.simulation + row.unspecified
      const x = left + index * slot + (slot - barWidth) / 2
      let y = top + innerHeight
      const values = [
        { key: 'live', value: row.live, color: '#37c993' },
        { key: 'simulation', value: row.simulation, color: '#d8a64f' },
        { key: 'unspecified', value: row.unspecified, color: '#818c99' },
      ]
      const bars = values.map(segment => {
        const segmentHeight = segment.value / maxValue * innerHeight
        y -= segmentHeight
        return segment.value ? <rect key={segment.key} x={x} y={y} width={barWidth} height={segmentHeight} rx="2" fill={segment.color}><title>{row.date}: {segment.value} {segment.key}</title></rect> : null
      })
      return <g key={row.date}>{bars}<text x={x + barWidth / 2} y={Math.max(top + 9, y - 5)} textAnchor="middle" className="chart-count">{total}</text><text x={x + barWidth / 2} y={height - 13} textAnchor="middle" className="chart-date">{row.date.slice(5)}</text></g>
    })}
  </svg><div className="chart-legend"><span><i className="legend-live" />Live</span><span><i className="legend-simulation" />SIMULATION</span><span><i className="legend-unspecified" />Mode unspecified</span></div></div>
}

export function IncidentAnalytics({ revision = 0 }) {
  const [analytics, setAnalytics] = useState(null)
  const [state, setState] = useState('loading')
  const [error, setError] = useState('')
  const [updatedAt, setUpdatedAt] = useState(null)
  const [retryKey, setRetryKey] = useState(0)
  const hasAnalyticsRef = useRef(false)
  const load = useCallback(async () => {
    setState(hasAnalyticsRef.current ? 'refreshing' : 'loading')
    setError('')
    try {
      const records = await loadAllIncidents(api.incidents)
      setAnalytics(buildIncidentAnalytics(records))
      setUpdatedAt(new Date().toISOString())
      hasAnalyticsRef.current = true
      setState(records.length ? 'ready' : 'empty')
    } catch (reason) { setError(reason.message || 'Unable to load incident analytics.'); setState('error') }
  }, [])
  useEffect(() => { load() }, [load, revision, retryKey])
  const refresh = () => setRetryKey(key => key + 1)
  const maxCategoryCount = Math.max(1, ...(analytics?.categories || []).map(item => item.count))
  return <section className="panel analytics-panel"><div className="panel-heading"><div><p className="eyebrow">INCIDENT ANALYTICS</p><h2>Reported incident activity</h2></div><button className="icon-button" aria-label="Refresh incident analytics" onClick={refresh}><RefreshCw size={15} /></button></div>
    {state === 'loading' ? <p className="state-message" role="status"><span className="loader" />Loading incident records…</p> : state === 'error' ? <p className="state-message state-error" role="alert"><WifiOff size={15} />{error}</p> : state === 'empty' ? <p className="state-message">The incident API returned no records. Analytics will appear when real incidents are available.</p> : <>
      <div className="analytics-mode-cards"><div><span>Live incidents</span><strong>{analytics.modes.live}</strong></div><div className="analytics-sim-card"><span>SIMULATION incidents</span><strong>{analytics.modes.simulation}</strong></div><div><span>Mode unspecified</span><strong>{analytics.modes.unspecified}</strong></div><div><span>Records returned</span><strong>{analytics.total}</strong></div></div>
      <div className="analytics-split"><section aria-labelledby="category-counts-title"><div className="analytics-subheading"><h3 id="category-counts-title">Incidents by category</h3><span>Record count</span></div><div className="category-count-list">{analytics.categories.map(item => <div className="category-count-row" key={item.category}><span>{item.category}</span><div className="category-count-track" aria-hidden="true"><i style={{ width: `${item.count / maxCategoryCount * 100}%` }} /></div><strong>{item.count}</strong></div>)}</div></section>
        <section aria-labelledby="incident-trend-title"><div className="analytics-subheading"><h3 id="incident-trend-title">Incident trend by date</h3><span>Last {analytics.daily.length} dates with records</span></div><TrendChart rows={analytics.daily} /></section></div>
      <p className="data-note"><BarChart3 size={14} />Counts describe incident records only; the backend provides no aggregate endpoint, detection accuracy, or model performance metrics.{analytics.missingTimestamp ? ` ${analytics.missingTimestamp} incident timestamp(s) were excluded from the date chart.` : ''}</p>
      <p className="analytics-updated">Based on API records · Last successful incident refresh: {formatDateTime(updatedAt)}</p>
    </>}
  </section>
}

const requestOptions = [
  ['sampling_mode', 'frame_stride or elapsed_time'],
  ['frame_stride', 'Positive integer used with frame_stride sampling'],
  ['elapsed_interval_seconds', 'Positive interval required by elapsed_time sampling'],
  ['verification_mode', 'frame or timestamp'],
  ['timestamp_min_observations', 'Required for timestamp verification'],
  ['timestamp_verification_duration_seconds', 'Required for timestamp verification'],
  ['timestamp_max_gap_seconds', 'Required for timestamp verification'],
  ['timestamp_consolidation_gap_seconds', 'Optional timestamp verification parameter'],
]

export function SettingsPage() {
  return <div className="page-stack settings-page"><div className="welcome-row"><div><p className="eyebrow">SYSTEM CONFIGURATION</p><h1>Settings</h1><p className="subheading">Configuration capabilities documented by the connected backend API.</p></div><span className="model-state-badge status-muted"><span className="status-dot" />READ ONLY</span></div>
    <section className="panel settings-unavailable"><div className="settings-icon"><Shield size={19} /></div><div><h2>Current backend configuration is unavailable</h2><p>The API does not expose a settings read or update endpoint. No configuration values can be read or changed from this page.</p></div></section>
    <section className="panel settings-options-panel"><div className="panel-heading"><div><p className="eyebrow">SUPPORTED PROCESSING REQUEST OPTIONS</p><h2>Per-session API fields</h2></div><span className="count-label">POST /api/sessions</span></div><p className="settings-description">These are request fields accepted by the processing endpoint. This page is a contract reference only; it does not change defaults, model configuration, thresholds, or active sessions.</p><dl className="settings-option-list">{requestOptions.map(([name, description]) => <div key={name}><dt><code>{name}</code></dt><dd>{description}</dd></div>)}</dl></section>
    <p className="data-note"><Shield size={14} />The API exposes model loading as a separate explicit model endpoint. It does not provide backend threshold or runtime-settings editing.</p>
  </div>
}
