import { useCallback, useEffect, useRef, useState } from 'react'
import { NavLink, Route, Routes, useLocation } from 'react-router-dom'
import { Activity, AlertTriangle, ArrowRight, Bell, Camera, ChevronDown, CircleHelp, Cpu, LayoutDashboard, Menu, Settings, Shield, Wifi, WifiOff, X } from 'lucide-react'
import { api } from './services/api.js'
import { connectEvents } from './services/websocket.js'
import DemoMode from './components/DemoMode.jsx'
import LiveMonitoring from './components/LiveMonitoring.jsx'
import { IncidentDetail, IncidentHistory } from './components/Incidents.jsx'
import { IncidentAnalytics, ModelsHealthPage, SettingsPage, SystemHealthPanel } from './components/SystemPages.jsx'
import { parseModelResponse } from './services/system.js'

const navigation = [
  { label: 'Dashboard', to: '/', icon: LayoutDashboard },
  { label: 'Live Monitoring', to: '/monitoring', icon: Camera },
  { label: 'Demo Mode', to: '/demo', icon: Activity, simulation: true },
  { label: 'Incidents', to: '/incidents', icon: AlertTriangle },
  { label: 'Models / Health', to: '/models', icon: Cpu },
  { label: 'Settings', to: '/settings', icon: Settings },
]

function getGreeting() {
  const hour = new Date().getHours()
  if (hour < 12) return 'Good morning, Operator'
  if (hour < 18) return 'Good afternoon, Operator'
  return 'Good evening, Operator'
}

function useSystemData() {
  const [health, setHealth] = useState({ state: 'loading', data: null, error: '' })
  const [models, setModels] = useState({ state: 'loading', data: [], error: '' })
  const [incidents, setIncidents] = useState({ state: 'loading', data: [], error: '' })
  const [socketStatus, setSocketStatus] = useState('connecting')
  const [incidentNotifications, setIncidentNotifications] = useState([])
  const [unreadNotifications, setUnreadNotifications] = useState(0)
  const [incidentRevision, setIncidentRevision] = useState(0)
  const [lastSuccessfulUpdate, setLastSuccessfulUpdate] = useState(null)
  const [liveCamera, setLiveCamera] = useState({ camera: 'idle', socket: 'offline', sessionId: '' })
  const load = useCallback(async () => {
    setHealth(s => ({ ...s, state: s.data ? 'refreshing' : 'loading', error: '' }))
    setModels(s => ({ ...s, state: s.data.length ? 'refreshing' : 'loading', error: '' }))
    setIncidents(s => ({ ...s, state: s.data.length ? 'refreshing' : 'loading', error: '' }))
    const results = await Promise.allSettled([api.health(), api.models(), api.incidents({ limit: 8 })])
    const [h, m, i] = results
    if (results.some(result => result.status === 'fulfilled')) setLastSuccessfulUpdate(new Date().toISOString())
    setHealth(h.status === 'fulfilled' ? { state: 'ready', data: h.value, error: '' } : { state: 'error', data: null, error: h.reason.message })
    if (m.status === 'fulfilled') {
      try { const modelList = parseModelResponse(m.value); setModels({ state: modelList.length ? 'ready' : 'empty', data: modelList, error: '' }) }
      catch (error) { setModels({ state: 'error', data: [], error: error.message }) }
    } else setModels({ state: 'error', data: [], error: m.reason.message })
    setIncidents(i.status === 'fulfilled' ? { state: i.value.length ? 'ready' : 'empty', data: i.value, error: '' } : { state: 'error', data: [], error: i.reason.message })
  }, [])
  useEffect(() => { load() }, [load])
  useEffect(() => connectEvents({ onStatus: (status) => {
    setSocketStatus(status)
    if (status === 'connected') load()
  }, onEvent: (event) => {
    if (event.type === 'incident_created') {
      setIncidentRevision(value => value + 1)
      setUnreadNotifications(count => Math.min(99, count + 1))
      setIncidentNotifications(current => [event.data ? { ...event.data, type: event.type } : event, ...current].slice(0, 5))
      api.incidents({ limit: 8 }).then(data => setIncidents({ state: data.length ? 'ready' : 'empty', data, error: '' })).catch(() => {})
    }
    if (event.type?.startsWith('incident_') && event.type !== 'incident_created') setIncidentRevision(value => value + 1)
    if (event.type === 'model_readiness') api.models().then(payload => { const modelList = parseModelResponse(payload); setModels({ state: modelList.length ? 'ready' : 'empty', data: modelList, error: '' }) }).catch(error => setModels({ state: 'error', data: [], error: error.message }))
  } }), [load])
  const clearNotifications = useCallback(() => {
    setIncidentNotifications([])
    setUnreadNotifications(0)
  }, [])
  const markNotificationsRead = useCallback(() => {
    setUnreadNotifications(0)
  }, [])
  return { health, models, incidents, incidentNotifications, unreadNotifications, clearNotifications, markNotificationsRead, incidentRevision, socketStatus, lastSuccessfulUpdate, liveCamera, setLiveCamera, refresh: load }
}

function StatusPill({ status, children }) {
  return <span className={`status-pill status-${status}`}><span className="status-dot" />{children}</span>
}

function StateMessage({ state, error, empty = 'No records are available.' }) {
  if (state === 'loading' || state === 'refreshing') return <p className="state-message" role="status"><span className="loader" />Loading from API…</p>
  if (state === 'error') return <p className="state-message state-error" role="alert"><WifiOff size={16} />{error || 'Unable to load data.'}</p>
  if (state === 'empty') return <p className="state-message">{empty}</p>
  return null
}

function Dashboard({ data }) {
  const { health, models, incidents, refresh } = data
  const readyCount = models.data.filter(model => model.ready).length
  const isRefreshing = health.state === 'refreshing' || models.state === 'refreshing' || incidents.state === 'refreshing'
  return <div className="page-stack">
    <section className="welcome-row">
      <div>
        <p className="eyebrow">OPERATIONS OVERVIEW</p>
        <h1>{getGreeting()}</h1>
        <p className="subheading">System status, model readiness, and monitored activity at a glance.</p>
      </div>
      <div className="welcome-actions">
        <NavLink className="button button-primary" to="/monitoring"><Camera size={15} />Live Monitoring</NavLink>
        <NavLink className="button" to="/demo"><Activity size={15} />Demo Mode</NavLink>
        <button className="button button-quiet" onClick={refresh} disabled={isRefreshing} aria-label="Refresh dashboard">
          <Activity size={15} className={isRefreshing ? 'spin-icon' : ''} />{isRefreshing ? 'Refreshing…' : 'Refresh data'}
        </button>
      </div>
    </section>
    <section className="metric-grid" aria-label="System summary">
      <article className="metric-card"><div className="metric-top"><span>API status</span><span className="metric-icon"><Wifi size={17} /></span></div><div className="metric-value">{health.state === 'loading' ? '—' : health.data?.status === 'ok' ? 'Online' : 'Offline'}</div><div className="metric-foot"><StatusPill status={health.data?.status === 'ok' ? 'good' : health.state === 'error' ? 'bad' : 'muted'}>{health.data?.status === 'ok' ? 'Process healthy' : health.state === 'error' ? 'Unreachable' : 'Checking'}</StatusPill></div>{health.state === 'error' && <div className="metric-error">{health.error}</div>}</article>
      <article className="metric-card"><div className="metric-top"><span>Registered models</span><span className="metric-icon"><Cpu size={17} /></span></div><div className="metric-value">{models.state === 'loading' || models.state === 'error' ? '—' : models.data.length}</div><div className="metric-foot"><StatusPill status={models.state === 'error' ? 'bad' : readyCount === models.data.length && models.data.length > 0 ? 'good' : 'muted'}>{models.state === 'error' ? 'Status unavailable' : `${readyCount} ready · readiness from API`}</StatusPill></div>{models.state === 'error' && <div className="metric-error">{models.error}</div>}</article>
      <article className="metric-card"><div className="metric-top"><span>Recent incidents</span><span className="metric-icon"><AlertTriangle size={17} /></span></div><div className="metric-value">{incidents.state === 'loading' || incidents.state === 'error' ? '—' : incidents.data.length}</div><div className="metric-foot"><StatusPill status={incidents.state === 'error' ? 'bad' : 'muted'}>{incidents.state === 'error' ? 'Unable to retrieve' : incidents.state === 'empty' ? 'No incident records' : 'Latest API records'}</StatusPill></div>{incidents.state === 'error' && <div className="metric-error">{incidents.error}</div>}</article>
    </section>
    <section className="panel-grid">
      <article className="panel"><div className="panel-heading"><div><p className="eyebrow">SERVICE</p><h2>System health</h2></div><NavLink className="text-link" to="/models">Details <span aria-hidden="true">→</span></NavLink></div><div className="service-row"><span className="service-mark"><Activity size={17} /></span><div className="service-copy"><strong>Backend API</strong><span>Process health endpoint</span></div><StatusPill status={health.data?.status === 'ok' ? 'good' : health.state === 'error' ? 'bad' : 'muted'}>{health.state === 'loading' ? 'Checking' : health.data?.status === 'ok' ? 'Online' : health.state === 'error' ? 'Offline' : 'Unknown'}</StatusPill></div><div className="service-row"><span className="service-mark"><Cpu size={17} /></span><div className="service-copy"><strong>Model readiness</strong><span>Reported separately from process health</span></div><StatusPill status={models.state === 'error' ? 'bad' : readyCount === models.data.length && models.data.length > 0 ? 'good' : 'muted'}>{models.state === 'loading' ? 'Checking' : models.state === 'error' ? 'Unavailable' : `${readyCount} / ${models.data.length} ready`}</StatusPill></div><StateMessage state={models.state} error={models.error} empty="No registered models were returned by the API." /></article>
      <article className="panel"><div className="panel-heading"><div><p className="eyebrow">LATEST ACTIVITY</p><h2>Recent incidents</h2></div><NavLink className="text-link" to="/incidents">View all <span aria-hidden="true">→</span></NavLink></div><StateMessage state={incidents.state} error={incidents.error} empty="No incidents have been returned by the API." />{incidents.state === 'ready' && <div className="incident-list">{incidents.data.slice(0, 5).map((incident, index) => {
        const rowContent = <>
          <span className={`incident-marker ${incident.mode === 'simulation' ? 'marker-sim' : ''}`}><AlertTriangle size={15} /></span>
          <div className="incident-copy">
            <strong>{incident.category}</strong>
            <span>{incident.timestamp ? new Date(incident.timestamp).toLocaleString() : 'Timestamp unavailable'}{incident.mode === 'simulation' ? ' · Simulation' : ''}</span>
          </div>
          <span className={`review-tag review-${incident.review_status || 'unknown'}`}>{incident.review_status || 'Unknown'}</span>
        </>
        return incident.incident_id != null
          ? <NavLink className="incident-row incident-row-link" key={incident.incident_id} to={`/incidents/${incident.incident_id}`}>{rowContent}<ArrowRight size={14} className="incident-row-arrow" aria-hidden="true" /></NavLink>
          : <div className="incident-row" key={`${incident.timestamp}-${index}`}>{rowContent}</div>
      })}</div>}</article>
    </section>
    <SystemHealthPanel health={health} lastSuccessfulUpdate={data.lastSuccessfulUpdate} liveCamera={data.liveCamera} websocketStatus={data.socketStatus} />
    <IncidentAnalytics revision={data.incidentRevision} />
    <p className="data-note"><Shield size={14} /> Values shown here come from the connected API. Health does not indicate model readiness.</p>
  </div>
}

function HelpModal({ open, onClose }) {
  useEffect(() => {
    if (!open) return undefined
    const onKeyDown = (event) => { if (event.key === 'Escape') onClose() }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [open, onClose])
  if (!open) return null
  return <div className="modal-backdrop" role="presentation" onClick={onClose}>
    <div className="modal-card" role="dialog" aria-modal="true" aria-labelledby="help-modal-title" onClick={e => e.stopPropagation()}>
      <div className="modal-header">
        <div>
          <p className="eyebrow">QUICK REFERENCE</p>
          <h2 id="help-modal-title">Sentinel Operations Guide</h2>
        </div>
        <button className="icon-button" onClick={onClose} aria-label="Close help dialog"><X size={18} /></button>
      </div>
      <div className="modal-body">
        <div className="help-item">
          <strong>Live Monitoring</strong>
          <p>Streams video-only frames from a local camera over WebSocket to run person and fire/smoke detection in real time.</p>
        </div>
        <div className="help-item">
          <strong>Demo Mode (SIMULATION)</strong>
          <p>Upload an MP4 clip to run backend detection, view synchronized bounding-box overlays, and inspect session progress.</p>
        </div>
        <div className="help-item">
          <strong>Incidents &amp; Review</strong>
          <p>Filter reported incidents by category, date, source mode, or review status, inspect annotated evidence clips, and mark records reviewed or dismissed.</p>
        </div>
        <div className="help-item">
          <strong>Models / Health</strong>
          <p>Inspect backend connectivity, WebSocket status, and per-model readiness independently. Retry failed model loads without restarting the API.</p>
        </div>
      </div>
    </div>
  </div>
}

function Sidebar({ open, close, health, socketStatus, onOpenHelp }) {
  const apiOnline = health.state !== 'error' && health.data?.status === 'ok'
  const wsConnected = socketStatus === 'connected'
  return <>
    <button className={`mobile-scrim ${open ? 'scrim-visible' : ''}`} aria-label="Close navigation" onClick={close} />
    <aside className={`sidebar ${open ? 'sidebar-open' : ''}`}>
      <div className="brand">
        <span className="brand-mark"><Shield size={20} strokeWidth={2.2} /></span>
        <div><strong>Sentinel</strong><span>AI SAFETY CAMERA</span></div>
        <button className="icon-button sidebar-close" onClick={close} aria-label="Close navigation"><X size={19} /></button>
      </div>
      <div className="workspace-picker">
        <span className="workspace-avatar">N</span>
        <span className="workspace-copy"><strong>North operations</strong><span>Local workspace</span></span>
        <ChevronDown size={15} />
      </div>
      <p className="nav-label">WORKSPACE</p>
      <nav aria-label="Main navigation">
        {navigation.map(({ label, to, icon: Icon, simulation }) => (
          <NavLink key={to} to={to} end={to === '/'} onClick={close} className={({ isActive }) => `nav-item ${isActive ? 'nav-active' : ''}`}>
            <Icon size={18} strokeWidth={1.8} />
            <span>{label}</span>
            {simulation && <span className="nav-sim">SIM</span>}
          </NavLink>
        ))}
      </nav>
      <div className="sidebar-bottom">
        <div className="connection-card">
          <div className="connection-heading">
            <span className={`connection-light ${apiOnline && wsConnected ? 'connection-live' : health.state === 'error' ? 'connection-bad' : ''}`} />
            {health.state === 'loading' ? 'Checking backend…' : apiOnline ? 'API Connected' : 'API Offline'}
          </div>
          <span>{wsConnected ? 'Live event stream active' : socketStatus === 'connecting' ? 'Connecting event stream…' : 'Event stream offline'}</span>
        </div>
        <button className="help-link" onClick={() => { close(); onOpenHelp() }}>
          <CircleHelp size={17} />Help &amp; documentation
        </button>
        <div className="profile">
          <span className="profile-avatar">OP</span>
          <span className="profile-copy"><strong>Operator</strong><span>Local session</span></span>
        </div>
      </div>
    </aside>
  </>
}

function NotificationPopover({ open, notifications, onClose, onClear }) {
  if (!open) return null
  return <div className="notification-popover" role="dialog" aria-label="Recent notifications">
    <div className="notification-popover-head">
      <strong>Recent notifications</strong>
      {notifications.length > 0 && <button className="text-link-button" onClick={onClear}>Clear</button>}
    </div>
    {notifications.length === 0
      ? <p className="notification-empty">No new incident notifications in this session.</p>
      : <div className="notification-list">
          {notifications.map((item, idx) => (
            <NavLink key={item.incident_id ?? idx} className="notification-item" to={item.incident_id != null ? `/incidents/${item.incident_id}` : '/incidents'} onClick={onClose}>
              <AlertTriangle size={14} className={item.mode === 'simulation' ? 'notif-icon-sim' : 'notif-icon-live'} />
              <div className="notification-item-copy">
                <strong>{item.category || 'Incident'}</strong>
                <span>{item.mode === 'simulation' ? 'SIMULATION' : 'LIVE'}{item.timestamp ? ` · ${new Date(item.timestamp).toLocaleTimeString()}` : ''}</span>
              </div>
            </NavLink>
          ))}
        </div>
    }
  </div>
}

function App() {
  const data = useSystemData()
  const location = useLocation()
  const [menuOpen, setMenuOpen] = useState(false)
  const [helpOpen, setHelpOpen] = useState(false)
  const [notifOpen, setNotifOpen] = useState(false)
  const notifRef = useRef(null)

  useEffect(() => { setMenuOpen(false); setNotifOpen(false) }, [location.pathname])
  useEffect(() => {
    if (!notifOpen) return undefined
    const handleOutside = (event) => {
      if (notifRef.current && !notifRef.current.contains(event.target)) setNotifOpen(false)
    }
    const handleEsc = (event) => { if (event.key === 'Escape') setNotifOpen(false) }
    document.addEventListener('mousedown', handleOutside)
    window.addEventListener('keydown', handleEsc)
    return () => {
      document.removeEventListener('mousedown', handleOutside)
      window.removeEventListener('keydown', handleEsc)
    }
  }, [notifOpen])

  const current = navigation.find(item => item.to === location.pathname)
  const toggleNotifications = () => {
    setNotifOpen(open => {
      const next = !open
      if (next) data.markNotificationsRead()
      return next
    })
  }

  return <div className="app-shell">
    <Sidebar open={menuOpen} close={() => setMenuOpen(false)} health={data.health} socketStatus={data.socketStatus} onOpenHelp={() => setHelpOpen(true)} />
    <div className="main-column">
      <header className="topbar">
        <button className="icon-button menu-toggle" onClick={() => setMenuOpen(true)} aria-label="Open navigation"><Menu size={20} /></button>
        <div className="breadcrumb"><span>Workspace</span><span className="crumb-slash">/</span><strong>{current?.label || (location.pathname.startsWith('/incidents/') ? 'Incident Detail' : 'Dashboard')}</strong></div>
        <div className="topbar-actions">
          <div className="event-connection">
            <span className={`connection-light ${data.socketStatus === 'connected' ? 'connection-live' : data.socketStatus === 'offline' ? 'connection-bad' : ''}`} />
            <span>{data.socketStatus === 'connected' ? 'Events connected' : data.socketStatus === 'connecting' ? 'Connecting events' : 'Events offline'}</span>
          </div>
          <div className="notification-wrap" ref={notifRef}>
            <button className="icon-button notification-button" onClick={toggleNotifications} aria-label="Notifications" aria-expanded={notifOpen}>
              <Bell size={18} />
              {data.unreadNotifications > 0 && <span className="notification-dot" />}
            </button>
            <NotificationPopover open={notifOpen} notifications={data.incidentNotifications} onClose={() => setNotifOpen(false)} onClear={data.clearNotifications} />
          </div>
          <span className="topbar-divider" />
          <span className="top-avatar">OP</span>
        </div>
      </header>
      <main className="main-content">
        <Routes>
          <Route path="/" element={<Dashboard data={data} />} />
          <Route path="/monitoring" element={<LiveMonitoring incidentNotifications={data.incidentNotifications} onConnectionState={data.setLiveCamera} />} />
          <Route path="/demo" element={<DemoMode />} />
          <Route path="/incidents" element={<IncidentHistory revision={data.incidentRevision} />} />
          <Route path="/incidents/:incidentId" element={<IncidentDetail />} />
          <Route path="/models" element={<ModelsHealthPage data={data} />} />
          <Route path="/settings" element={<SettingsPage />} />
          <Route path="*" element={<Dashboard data={data} />} />
        </Routes>
        <footer className="page-footer">
          <span>AI Safety Camera <span className="footer-dot">·</span> Foundation</span>
          <span>API and event stream status reflect the connected service</span>
        </footer>
      </main>
    </div>
    <HelpModal open={helpOpen} onClose={() => setHelpOpen(false)} />
  </div>
}

export default App