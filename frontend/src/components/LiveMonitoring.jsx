import { useCallback, useEffect, useRef, useState } from 'react'
import { AlertTriangle, Camera, CircleStop, RotateCcw, Shield, Video } from 'lucide-react'
import { API_BASE_URL, api } from '../services/api.js'
import { connectLiveCameraSocket } from '../services/websocket.js'
import { createFrameMetadata, delay, encodeVideoFrame, listVideoDevices, LIVE_CAMERA_LIMITS, liveSocketUrl, mapLiveBoundingBox, parseLiveFrameResult, requestVideoOnlyStream } from '../services/liveCamera.js'

const initial = { camera: 'idle', socket: 'offline', processing: 'idle', error: '', sessionId: '', models: null, frame: null }
const noop = () => {}

function cameraError(error) {
  if (error?.name === 'NotAllowedError' || error?.name === 'SecurityError') return 'Camera permission was denied. Allow video access in the browser and try again.'
  if (error?.name === 'NotFoundError' || error?.name === 'DevicesNotFoundError') return 'No camera is available. Connect a camera and try again.'
  if (error?.name === 'NotReadableError' || error?.name === 'TrackStartError') return 'The selected camera could not be opened. It may be in use by another application.'
  return error?.message || 'Unable to start camera monitoring.'
}

function readyModels(payload) {
  const models = payload?.models
  return Array.isArray(models) && ['person_detector', 'fire_smoke_detector', 'dangerous_item_detector', 'fall_detector'].every(name => models.some(model => model.name === name && model.ready === true))
}

function DetectionCanvas({ result, videoRef }) {
  const canvasRef = useRef(null)
  useEffect(() => {
    const canvas = canvasRef.current
    const video = videoRef.current
    const context = canvas?.getContext('2d')
    if (!canvas || !context || !video) return
    const width = video.clientWidth
    const height = video.clientHeight
    const ratio = window.devicePixelRatio || 1
    canvas.width = Math.max(1, Math.round(width * ratio))
    canvas.height = Math.max(1, Math.round(height * ratio))
    context.clearRect(0, 0, canvas.width, canvas.height)
    if (!result || !width || !height || !result.width || !result.height) return
    context.scale(ratio, ratio)
    result.detections.forEach(detection => {
      const [x1, y1, x2, y2] = detection.bbox
      const mapped = mapLiveBoundingBox([x1, y1, x2, y2], result.width, result.height, width, height)
      if (!mapped) return
      const x = mapped.x
      const y = mapped.y
      const boxWidth = mapped.width
      const boxHeight = mapped.height
      if (![x, y, boxWidth, boxHeight].every(Number.isFinite) || boxWidth <= 0 || boxHeight <= 0) return
      const color = detection.category === 'fire' ? '#ff805e' : detection.category === 'smoke' ? '#b7a4ff' : detection.category === 'fall' ? '#ff64b4' : ['machete', 'knife', 'baseball bat', 'rifle', 'gun'].includes(detection.category) ? '#ff4d5e' : '#54d9ad'
      context.strokeStyle = color
      context.lineWidth = 2
      context.strokeRect(x, y, boxWidth, boxHeight)
      const label = `${detection.category} · ${(detection.confidence * 100).toFixed(1)}%`
      context.font = '12px sans-serif'
      const labelWidth = context.measureText(label).width + 12
      context.fillStyle = color
      context.fillRect(x, Math.max(0, y - 21), labelWidth, 20)
      context.fillStyle = '#101318'
      context.fillText(label, x + 6, Math.max(14, y - 7))
    })
  }, [result, videoRef])
  return <canvas ref={canvasRef} className="live-overlay" aria-hidden="true" />
}

export default function LiveMonitoring({ incidentNotifications = [], onConnectionState = noop }) {
  const [state, setState] = useState(initial)
  const [devices, setDevices] = useState([])
  const [deviceId, setDeviceId] = useState('')
  const [stream, setStream] = useState(null)
  const videoRef = useRef(null)
  const canvasRef = useRef(null)
  const socketRef = useRef(null)
  const sessionRef = useRef(null)
  const streamRef = useRef(null)
  const generationRef = useRef(0)
  const sequenceRef = useRef(0)
  const busyRef = useRef(false)
  const intentionalRef = useRef(false)
  const frameTimerRef = useRef(null)
  const ackTimerRef = useRef(null)
  const reconnectRef = useRef(false)
  const reconnectTaskRef = useRef(null)
  const onConnectionStateRef = useRef(onConnectionState)

  useEffect(() => { onConnectionStateRef.current = onConnectionState }, [onConnectionState])

  const set = useCallback((patch) => setState(current => ({ ...current, ...patch })), [])
  const stopCapture = useCallback(() => {
    clearInterval(frameTimerRef.current)
    clearTimeout(ackTimerRef.current)
    frameTimerRef.current = null
    ackTimerRef.current = null
    busyRef.current = false
  }, [])
  const releaseStream = useCallback(() => {
    streamRef.current?.getTracks().forEach(track => track.stop())
    streamRef.current = null
    setStream(null)
  }, [])

  const onSocketMessage = useCallback((message, expectedSession, generation) => {
    if (generation !== generationRef.current || sessionRef.current?.session_id !== expectedSession) return
    clearTimeout(ackTimerRef.current)
    busyRef.current = false
    if (message.type === 'frame_result') {
      const parsed = parseLiveFrameResult(message, expectedSession)
      if (!parsed) { set({ processing: 'error', error: 'The live-camera response did not match the frame protocol.', frame: null }); return }
      set({ processing: 'processing', frame: parsed, error: '' })
    } else if (message.type === 'frame_skipped') {
      set({ processing: 'skipped', frame: null })
    } else if (message.type === 'error') {
      set({ processing: 'error', frame: null, error: message.message || 'The backend rejected a camera frame.' })
      socketRef.current?.close(4000, 'Backend frame error')
    }
  }, [set])

  const startCapture = useCallback((activeSession, generation) => {
    stopCapture()
    const send = async () => {
      const socket = socketRef.current
      const video = videoRef.current
      if (generation !== generationRef.current || busyRef.current || !socket || socket.readyState !== 1 || !video || video.readyState < 2) return
      busyRef.current = true
      const sequence = ++sequenceRef.current
      try {
        const encoded = await encodeVideoFrame(video, canvasRef.current)
        if (generation !== generationRef.current || socket !== socketRef.current) return
        const metadata = createFrameMetadata(sequence, encoded.width, encoded.height)
        if (!socket.sendFrame(metadata, encoded.blob)) { busyRef.current = false; return }
        ackTimerRef.current = setTimeout(() => {
          if (generation === generationRef.current) socket.close(4001, 'Frame acknowledgement timed out')
        }, LIVE_CAMERA_LIMITS.frameAckTimeoutMs)
      } catch (error) {
        busyRef.current = false
        set({ processing: 'error', error: error.message })
      }
    }
    frameTimerRef.current = setInterval(send, 1000 / LIVE_CAMERA_LIMITS.framesPerSecond)
    void send()
  }, [set, stopCapture])

  const openSessionSocket = useCallback(async (created, generation) => {
    sessionRef.current = created
    sequenceRef.current = created.last_sequence || 0
    set({ sessionId: created.session_id, processing: created.status || 'active', frame: null })
    const connection = await connectLiveCameraSocket(created.session_id, {
      onStatus: status => { if (generation === generationRef.current) set({ socket: status }) },
      onMessage: message => onSocketMessage(message, created.session_id, generation),
      onClose: (_event, { connected = true } = {}) => {
        if (!connected) return
        if (generation !== generationRef.current || intentionalRef.current) return
        socketRef.current = null
        stopCapture()
        set({ socket: 'reconnecting', processing: 'reconnecting', frame: null })
        reconnectTaskRef.current?.(created, generation)
      },
    })
    if (generation !== generationRef.current || intentionalRef.current) { connection.close(); return false }
    socketRef.current = connection
    set({ socket: 'connected', processing: 'active' })
    startCapture(created, generation)
    return true
  }, [onSocketMessage, set, startCapture, stopCapture])

  const reconnect = useCallback(async (oldSession, generation) => {
    if (reconnectRef.current) return
    reconnectRef.current = true
    try {
      for (let attempt = 0; attempt < 4; attempt += 1) {
        if (generation !== generationRef.current || intentionalRef.current) return
        try {
          const status = await api.liveCameraSession(oldSession.session_id)
          if (status.status === 'active') { await delay(350 * (attempt + 1)); continue }
          if (status.status === 'failed' || status.status === 'stopped' || status.status === 'completed') {
            const created = await api.createLiveCameraSession()
            if (await openSessionSocket(created, generation)) return
          }
        } catch (error) {
          if (attempt === 3) set({ socket: 'offline', processing: 'error', error: `Reconnect failed: ${error.message}` })
        }
        await delay(350 * (attempt + 1))
      }
      if (generation === generationRef.current && !intentionalRef.current) {
        releaseStream()
        sessionRef.current = null
        try { await api.stopLiveCameraSession(oldSession.session_id) } catch { /* terminal backend state may already be unavailable */ }
        set({ camera: 'stopped', socket: 'offline', processing: 'error', sessionId: '', frame: null, error: 'Live monitoring could not reconnect. Start a new session to continue.' })
      }
    } finally { reconnectRef.current = false }
  }, [openSessionSocket, releaseStream, set])
  reconnectTaskRef.current = reconnect

  const refreshDevices = useCallback(async () => {
    try { setDevices(await listVideoDevices(navigator.mediaDevices)) }
    catch { setDevices([]) }
  }, [])

  useEffect(() => {
    let mounted = true
    api.models().then(payload => { if (mounted) set({ models: payload }) }).catch(error => { if (mounted) set({ models: null, error: error.message }) })
    refreshDevices()
    return () => { mounted = false }
  }, [refreshDevices, set])

  useEffect(() => {
    if (videoRef.current) videoRef.current.srcObject = stream
  }, [stream])

  useEffect(() => {
    onConnectionStateRef.current({ camera: state.camera, socket: state.socket, sessionId: state.sessionId })
  }, [state.camera, state.sessionId, state.socket])

  const stop = useCallback(async () => {
    intentionalRef.current = true
    generationRef.current += 1
    stopCapture()
    socketRef.current?.close(1000, 'Operator stopped monitoring')
    socketRef.current = null
    releaseStream()
    const active = sessionRef.current
    sessionRef.current = null
    set({ camera: 'stopped', socket: 'offline', processing: 'stopped', frame: null, sessionId: '' })
    if (active?.session_id) {
      try { await api.stopLiveCameraSession(active.session_id) }
      catch (error) { set({ error: `Camera stopped locally; backend stop failed: ${error.message}` }) }
    }
  }, [releaseStream, set, stopCapture])

  const start = useCallback(async () => {
    intentionalRef.current = false
    const generation = ++generationRef.current
    set({ camera: 'requesting', socket: 'offline', processing: 'checking', error: '', frame: null, sessionId: '' })
    let acquired
    try {
      const models = await api.models()
      if (generation !== generationRef.current) return
      set({ models })
      if (!readyModels(models)) {
        set({ camera: 'idle', processing: 'error', error: 'Live monitoring requires both backend models to report ready.' })
        return
      }
      acquired = await requestVideoOnlyStream(navigator.mediaDevices, deviceId)
      if (generation !== generationRef.current) { acquired.getTracks().forEach(track => track.stop()); return }
      streamRef.current = acquired
      setStream(acquired)
      set({ camera: 'connecting', processing: 'starting' })
      await refreshDevices()
      const created = await api.createLiveCameraSession()
      if (generation !== generationRef.current) { acquired.getTracks().forEach(track => track.stop()); await api.stopLiveCameraSession(created.session_id); return }
      sessionRef.current = created
      await openSessionSocket(created, generation)
      set({ camera: 'active' })
    } catch (error) {
      stopCapture()
      acquired?.getTracks().forEach(track => track.stop())
      streamRef.current = null
      setStream(null)
      if (sessionRef.current && generation === generationRef.current) {
        intentionalRef.current = true
        const failedSession = sessionRef.current
        sessionRef.current = null
        socketRef.current?.close(1000, 'Startup failed')
        socketRef.current = null
        await api.stopLiveCameraSession(failedSession.session_id).catch(() => {})
      }
      set({ camera: 'error', socket: 'offline', processing: 'error', sessionId: '', frame: null, error: cameraError(error) })
    }
  }, [deviceId, openSessionSocket, refreshDevices, set])

  useEffect(() => () => {
    intentionalRef.current = true
    generationRef.current += 1
    stopCapture()
    socketRef.current?.close(1000, 'Live Monitoring unmounted')
    streamRef.current?.getTracks().forEach(track => track.stop())
    if (sessionRef.current?.session_id) api.stopLiveCameraSession(sessionRef.current.session_id).catch(() => {})
    onConnectionStateRef.current({ camera: 'stopped', socket: 'offline', sessionId: '' })
  }, [stopCapture])

  const active = state.camera === 'active' || state.camera === 'connecting' || state.camera === 'requesting'
  const detections = state.frame?.detections || []
  return <div className="page-stack live-page">
    <div className="welcome-row"><div><p className="eyebrow">LIVE CAMERA</p><h1>Live Monitoring</h1><p className="subheading">Backend inference from a local camera stream.</p></div><span className="simulation-badge live-simulation" aria-label="Simulation mode is always active"><span className="status-dot" />SIMULATION</span></div>
    <section className="live-toolbar panel" aria-label="Camera controls">
      <label className="live-device-label" htmlFor="live-camera-select">Camera</label>
      <select id="live-camera-select" value={deviceId} onChange={event => setDeviceId(event.target.value)} disabled={active}>
        <option value="">Default camera</option>{devices.map(device => <option key={device.deviceId} value={device.deviceId}>{device.label}</option>)}
      </select>
      <button className="button button-primary" onClick={start} disabled={active}><Video size={15} />Start Camera</button>
      <button className="button" onClick={stop} disabled={!active && !sessionRef.current}><CircleStop size={15} />Stop Camera</button>
      <button className="button button-quiet" onClick={refreshDevices} disabled={active} aria-label="Refresh camera list"><RotateCcw size={14} />Refresh cameras</button>
    </section>
    {state.error && <p className="live-error" role="alert"><AlertTriangle size={16} />{state.error}</p>}
    <section className="live-grid">
      <div className="live-main-column">
        <article className="panel live-preview-panel"><div className="panel-heading"><div><p className="eyebrow">CAMERA PREVIEW</p><h2>Live feed</h2></div><span className={`status-pill ${state.camera === 'active' ? 'status-good' : state.camera === 'error' ? 'status-bad' : 'status-muted'}`}><span className="status-dot" />Camera {state.camera}</span></div>
          <div className="live-preview"><video ref={videoRef} autoPlay muted playsInline aria-label="Camera preview" /><canvas ref={canvasRef} className="live-capture-canvas" aria-hidden="true" />{stream && <DetectionCanvas result={state.frame ? { ...state.frame, detections } : null} videoRef={videoRef} />}{!stream && <div className="live-preview-empty"><Camera size={26} /><strong>{state.camera === 'error' ? 'Camera unavailable' : 'Camera is off'}</strong><span>Start Camera to request video access.</span></div>}</div>
          <div className="live-status-row"><span><i className={`connection-light ${state.socket === 'connected' ? 'connection-live' : ''}`} />Ingest socket: {state.socket}</span><span>Processing: {state.processing}</span></div>
          {state.sessionId && <div className="session-id-block live-session-id"><span>BACKEND SESSION ID</span><code>{state.sessionId}</code></div>}
        </article>
        <article className="panel live-incidents"><div className="panel-heading"><div><p className="eyebrow">EVENT STREAM</p><h2>Incident notifications</h2></div><span className="count-label">Separate events socket</span></div>{incidentNotifications.length ? incidentNotifications.slice(0, 5).map((event, index) => <div className="incident-row" key={event.incident_id || event.timestamp || index}><span className="incident-marker"><AlertTriangle size={14} /></span><div className="incident-copy"><strong>{event.category || 'Incident notification'}</strong><span>{event.timestamp || 'Event timestamp unavailable'}</span></div></div>) : <p className="state-message">No incident notifications have arrived from the events socket.</p>}</article>
      </div>
      <aside className="live-side-column">
        <article className="panel live-results"><div className="panel-heading"><div><p className="eyebrow">BACKEND RESPONSE</p><h2>Frame detections</h2></div><span className="count-label">{detections.length} results</span></div>
          {!state.frame ? <p className="state-message">{active ? 'Waiting for the first backend frame result…' : 'No frame results yet.'}</p> : detections.length === 0 ? <p className="state-message">No enabled detections are available for this frame.</p> : <div className="detection-list">{detections.map((item, index) => <div className="detection-row" key={`${item.frame_sequence}-${item.category}-${index}`}><span className={`category-dot category-${item.category}`} /><strong>{item.category}</strong><span>{(item.confidence * 100).toFixed(1)}%</span><time>{item.processing_ms.toFixed(1)} ms</time></div>)}</div>}
          {state.frame && <p className="live-frame-time">Frame {state.frame.sequence} · {state.frame.capture_timestamp}</p>}
        </article>
        <article className="panel live-status-panel"><div className="panel-heading"><div><p className="eyebrow">SERVICE STATUS</p><h2>Readiness and connections</h2></div><Shield size={17} /></div>
          <div className="service-row"><span className="service-copy"><strong>Camera</strong><span>{state.camera}</span></span><span className={`review-tag ${state.camera === 'active' ? 'review-reviewed' : 'review-unknown'}`}>{state.camera}</span></div>
          <div className="service-row"><span className="service-copy"><strong>Ingest WebSocket</strong><span>{liveSocketUrl(API_BASE_URL, state.sessionId || '{session_id}')}</span></span><span className={`review-tag ${state.socket === 'connected' ? 'review-reviewed' : 'review-unknown'}`}>{state.socket}</span></div>
          {['person_detector', 'fire_smoke_detector', 'dangerous_item_detector', 'fall_detector'].map(name => { const model = state.models?.models?.find(item => item.name === name); return <div className="service-row" key={name}><span className="service-copy"><strong>{name}</strong><span>{model?.error || (model ? model.ready ? 'Reported ready by API' : 'Reported not ready by API' : 'Readiness unavailable')}</span></span><span className={`review-tag ${model?.ready ? 'review-reviewed' : model ? 'review-dismissed' : 'review-unknown'}`}>{model ? model.ready ? 'Ready' : 'Not ready' : 'Unknown'}</span></div> })}
        </article>
        <p className="data-note"><Shield size={14} /> Smoke detections are temporarily hidden in this view. Other detections shown here come from the backend.</p>
      </aside>
    </section>
  </div>
}


