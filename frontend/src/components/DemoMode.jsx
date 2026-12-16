import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Activity, AlertTriangle, CheckCircle2, Clock3, FileVideo2, LoaderCircle, Pause, Play, RotateCcw, Upload, WifiOff } from 'lucide-react'
import { api } from '../services/api.js'
import { applyProcessingEvent, isDrawableDetection, mapBoundingBox, parseSessionResponse, synchronizedDetections, uploadAndStart, validateDemoFile } from '../services/demo.js'
import { subscribeProcessingEvents } from '../services/websocket.js'

const POLL_INTERVAL_MS = 4000
const TERMINAL_STATES = new Set(['completed', 'failed', 'stopped'])
const stateLabel = { queued: 'Queued', processing: 'Processing', completed: 'Completed', failed: 'Failed', stopped: 'Stopped' }

function drawOverlay(canvas, video, detections) {
  if (!canvas || !video) return
  const width = canvas.clientWidth
  const height = canvas.clientHeight
  if (!width || !height) return
  const pixelRatio = window.devicePixelRatio || 1
  if (canvas.width !== Math.round(width * pixelRatio) || canvas.height !== Math.round(height * pixelRatio)) {
    canvas.width = Math.round(width * pixelRatio)
    canvas.height = Math.round(height * pixelRatio)
  }
  const context = canvas.getContext('2d')
  if (!context) return
  context.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0)
  context.clearRect(0, 0, width, height)
  if (!video.videoWidth || !video.videoHeight) return
  for (const detection of detections) {
    const rect = mapBoundingBox(detection.bbox, video.videoWidth, video.videoHeight, width, height)
    if (!rect) continue
    const color = detection.category === 'fire' ? '#ff805e' : detection.category === 'smoke' ? '#b7a4ff' : detection.category === 'fall' ? '#ff64b4' : ['machete', 'knife', 'baseball bat', 'rifle', 'gun'].includes(detection.category) ? '#ff4d5e' : '#54d9ad'
    context.strokeStyle = color
    context.lineWidth = 2
    context.strokeRect(rect.x, rect.y, rect.width, rect.height)
    const label = `${detection.category} · ${(detection.confidence * 100).toFixed(1)}%`
    context.font = '600 12px sans-serif'
    const labelWidth = context.measureText(label).width + 12
    context.fillStyle = color
    context.fillRect(rect.x, Math.max(0, rect.y - 22), labelWidth, 20)
    context.fillStyle = '#0b0e12'
    context.fillText(label, rect.x + 6, Math.max(0, rect.y - 8))
  }
}

function formatBytes(size) {
  if (size < 1024 * 1024) return `${Math.max(1, Math.round(size / 1024))} KB`
  return `${(size / (1024 * 1024)).toFixed(1)} MB`
}

export default function DemoMode() {
  const inputRef = useRef(null)
  const videoRef = useRef(null)
  const canvasRef = useRef(null)
  const objectUrlRef = useRef('')
  const sessionRef = useRef(null)
  const [file, setFile] = useState(null)
  const [videoUrl, setVideoUrl] = useState('')
  const [videoSize, setVideoSize] = useState({ width: 0, height: 0 })
  const [uploadState, setUploadState] = useState('idle')
  const [uploadProgress, setUploadProgress] = useState(0)
  const [uploadInfo, setUploadInfo] = useState(null)
  const [session, setSession] = useState(null)
  const [playhead, setPlayhead] = useState(0)
  const [isSeeking, setIsSeeking] = useState(false)
  const [isPlaying, setIsPlaying] = useState(false)
  const [error, setError] = useState('')
  const [videoError, setVideoError] = useState('')
  const [pollError, setPollError] = useState('')

  const saveSession = useCallback((next) => {
    sessionRef.current = next
    setSession(next)
  }, [])

  const clearPlayback = useCallback(() => {
    const video = videoRef.current
    if (video) {
      video.pause()
      video.currentTime = 0
    }
    setPlayhead(0)
    setIsPlaying(false)
    setIsSeeking(false)
  }, [])

  const handleFile = (candidate) => {
    const validation = validateDemoFile(candidate)
    setError(validation)
    setVideoError('')
    setPollError('')
    if (session && !TERMINAL_STATES.has(session.status)) api.stopSession(session.session_id).catch(() => {})
    saveSession(null)
    setUploadInfo(null)
    setUploadState('idle')
    setUploadProgress(0)
    clearPlayback()
    setVideoSize({ width: 0, height: 0 })
    if (!candidate || validation) {
      setFile(null)
      setVideoUrl('')
      if (objectUrlRef.current) URL.revokeObjectURL(objectUrlRef.current)
      objectUrlRef.current = ''
      return
    }
    const url = URL.createObjectURL(candidate)
    if (objectUrlRef.current) URL.revokeObjectURL(objectUrlRef.current)
    objectUrlRef.current = url
    setVideoUrl(url)
    setFile(candidate)
  }

  useEffect(() => () => {
    if (objectUrlRef.current) URL.revokeObjectURL(objectUrlRef.current)
  }, [saveSession])

  useEffect(() => {
    if (!session || TERMINAL_STATES.has(session.status)) return undefined
    let active = true
    let timer
    const sessionId = session.session_id
    const poll = async () => {
      try {
        const current = parseSessionResponse(await api.session(sessionId))
        if (active && sessionRef.current?.session_id === sessionId) {
          saveSession(current)
          setPollError('')
        }
      } catch (pollFailure) {
        if (active && sessionRef.current?.session_id === sessionId) setPollError(pollFailure.message || 'Could not refresh processing status.')
      }
      if (active && sessionRef.current?.session_id === sessionId && !TERMINAL_STATES.has(sessionRef.current.status)) {
        timer = window.setTimeout(poll, POLL_INTERVAL_MS)
      }
    }
    poll()
    return () => { active = false; window.clearTimeout(timer) }
  }, [session?.session_id, session?.status, saveSession])

  useEffect(() => subscribeProcessingEvents((event) => {
    const current = sessionRef.current
    if (!current || current.session_id !== event.session_id) return
    const next = applyProcessingEvent(current, event)
    if (!next) return
    saveSession(next)
    setPollError('')
    if (TERMINAL_STATES.has(next.status)) {
      api.session(next.session_id).then(parseSessionResponse).then((fresh) => {
        if (sessionRef.current?.session_id === fresh.session_id) saveSession(fresh)
      }).catch((refreshError) => {
        if (sessionRef.current?.session_id === next.session_id) setPollError(refreshError.message || 'Could not refresh final session details.')
      })
    }
  }), [saveSession])

  const activeDetections = useMemo(() => {
    if (isSeeking || !session || !videoSize.width || !videoSize.height) return []
    return synchronizedDetections(session.detections, playhead, videoSize.width, videoSize.height, session.total_frames, videoRef.current?.duration)
  }, [isSeeking, playhead, session, videoSize])

  useEffect(() => {
    drawOverlay(canvasRef.current, videoRef.current, activeDetections)
  }, [activeDetections, videoUrl, videoSize])

  const submit = async () => {
    const validation = validateDemoFile(file)
    if (validation) { setError(validation); return }
    setError('')
    setPollError('')
    setVideoError('')
    saveSession(null)
    setUploadInfo(null)
    setUploadState('uploading')
    setUploadProgress(0)
    clearPlayback()
    try {
      const result = await uploadAndStart(file, setUploadProgress)
      setUploadInfo(result.upload)
      setUploadState('uploaded')
      saveSession(result.session)
      setUploadState('processing')
    } catch (uploadFailure) {
      setUploadState('failed')
      setError(uploadFailure.message || 'The video could not be uploaded or processed.')
    }
  }

  const replay = () => {
    const video = videoRef.current
    if (!video) return
    setIsSeeking(true)
    setPlayhead(0)
    video.currentTime = 0
    if (video.currentTime === 0) setIsSeeking(false)
    video.play().catch(() => {})
  }

  const togglePlayback = () => {
    const video = videoRef.current
    if (!video) return
    if (video.paused) video.play().catch(() => {})
    else video.pause()
  }

  const seek = (value) => {
    const video = videoRef.current
    if (!video || !Number.isFinite(video.duration)) return
    const nextTime = Number(value)
    if (Math.abs(video.currentTime - nextTime) < 0.001) {
      setPlayhead(nextTime)
      setIsSeeking(false)
      return
    }
    setIsSeeking(true)
    setPlayhead(nextTime)
    video.currentTime = nextTime
  }

  return <div className="page-stack demo-page">
    <div className="demo-header"><div><p className="eyebrow">CONTROLLED VIDEO WORKFLOW</p><h1>Demo Mode</h1><p className="subheading">Review real backend detections in sync with your video.</p></div><span className="simulation-badge" aria-label="Simulation mode indicator"><span className="status-dot" />SIMULATION</span></div>
    <div className="simulation-ribbon"><span className="simulation-ribbon-icon"><Activity size={16} /></span><span className="simulation-ribbon-label">SIMULATION</span><span className="simulation-ribbon-copy">A controlled video workflow. Detection results appear only when the backend returns them.</span></div>

    <section className="demo-grid">
      <div className="demo-main-column">
        <section className="panel demo-player-panel" aria-label="Simulation video player">
          <div className="demo-panel-heading"><div><p className="eyebrow">VIDEO REVIEW</p><h2>{file?.name || 'Choose a video to begin'}</h2></div>{file && <span className="file-size">{formatBytes(file.size)}</span>}</div>
          {videoUrl ? <>
            <div className="video-stage" style={videoSize.width && videoSize.height ? { aspectRatio: `${videoSize.width} / ${videoSize.height}` } : undefined}>
              <video ref={videoRef} src={videoUrl} preload="metadata" aria-label="Uploaded simulation video" onLoadedMetadata={(event) => { const video = event.currentTarget; setVideoSize({ width: video.videoWidth, height: video.videoHeight }); setVideoError('') }} onTimeUpdate={(event) => setPlayhead(event.currentTarget.currentTime)} onSeeking={() => setIsSeeking(true)} onSeeked={(event) => { setPlayhead(event.currentTarget.currentTime); setIsSeeking(false) }} onPlay={() => setIsPlaying(true)} onPause={() => setIsPlaying(false)} onEnded={() => setIsPlaying(false)} onError={() => setVideoError('This MP4 could not be decoded by the browser. Choose a valid, playable MP4 file.')} />
              <canvas ref={canvasRef} className="detection-overlay" aria-hidden="true" />
              {!videoSize.width && !videoError && <div className="video-loading"><LoaderCircle size={22} />Loading video metadata…</div>}
              {videoError && <div className="video-error" role="alert"><AlertTriangle size={19} />{videoError}</div>}
            </div>
            <div className="video-controls">
              <div className="playback-buttons"><button className="icon-button control-button" onClick={togglePlayback} disabled={!videoSize.width || Boolean(videoError)} aria-label={isPlaying ? 'Pause video' : 'Play video'}>{isPlaying ? <Pause size={17} /> : <Play size={17} />}</button><button className="icon-button control-button" onClick={replay} disabled={!videoSize.width || Boolean(videoError)} aria-label="Replay video"><RotateCcw size={16} /></button><span className="playback-time">{playhead.toFixed(1)}s <span>/</span> {Number.isFinite(videoRef.current?.duration) ? `${videoRef.current.duration.toFixed(1)}s` : '—'}</span></div>
              <label className="seek-control"><span className="sr-only">Seek video</span><input aria-label="Seek video" type="range" min="0" max={Number.isFinite(videoRef.current?.duration) ? videoRef.current.duration : 0} step="0.01" value={Math.min(playhead, Number.isFinite(videoRef.current?.duration) ? videoRef.current.duration : 0)} onChange={(event) => seek(event.target.value)} disabled={!videoSize.width || !Number.isFinite(videoRef.current?.duration)} /></label>
            </div>
          </> : <div className="video-empty"><span className="empty-video-icon"><FileVideo2 size={23} /></span><strong>No video selected</strong><span>Select a supported MP4 file to preview it here.</span><button type="button" className="button" onClick={() => inputRef.current?.click()}><Upload size={15} />Choose video</button></div>}
          <div className="file-picker-row"><input ref={inputRef} type="file" accept=".mp4,video/mp4" aria-label="Choose an MP4 video" onChange={(event) => handleFile(event.target.files?.[0] || null)} /><button className="button" type="button" onClick={() => inputRef.current?.click()}><Upload size={15} />{file ? 'Choose another' : 'Choose video'}</button><span>MP4 · up to 500 MiB</span></div>
        </section>

          <section className="panel detection-panel" aria-label="Detection metadata">
          <div className="demo-panel-heading"><div><p className="eyebrow">FRAME ANALYSIS</p><h2>Detection metadata</h2></div><span className="detection-count">{activeDetections.length} at playhead</span></div>
          {!session && <p className="demo-state-message">Upload a video to request backend analysis. No detections are displayed until returned by the API.</p>}
          {session && activeDetections.length === 0 && <p className="demo-state-message">{isSeeking ? 'Seeking… waiting for timestamp synchronization.' : 'No enabled detections match this video time.'}</p>}
          {activeDetections.length > 0 && <div className="detection-list">{activeDetections.map((detection, index) => <div className="detection-row" key={`${detection.frame_number}-${detection.category}-${index}`}><span className={`category-dot category-${detection.category}`} /><strong>{detection.category}</strong><span>{(detection.confidence * 100).toFixed(1)}% confidence</span><time>{detection.timestamp_seconds.toFixed(2)}s · frame {detection.frame_number}</time></div>)}</div>}
        </section>
      </div>

      <aside className="demo-side-column">
        <section className="panel upload-panel"><div className="demo-panel-heading"><div><p className="eyebrow">ANALYSIS SESSION</p><h2>Upload & process</h2></div><span className="panel-symbol"><Activity size={17} /></span></div><p className="upload-description">Upload a video to create a new processing session.</p><button className="button button-primary upload-action" onClick={submit} disabled={!file || uploadState === 'uploading'}>{uploadState === 'uploading' ? <><LoaderCircle className="spin-icon" size={15} />Uploading…</> : uploadState === 'processing' && session && !TERMINAL_STATES.has(session.status) ? <><Activity size={15} />Analysis running</> : <><Upload size={15} />Upload and process</>}</button>
          {uploadState === 'uploading' && <div className="upload-progress-wrap" role="status"><div className="progress-label"><span>Uploading video</span><span>{uploadProgress}%</span></div><progress max="100" value={uploadProgress} aria-label="Upload progress" /><span className="progress-caption">Sending video to the backend</span></div>}
          {error && <p className="demo-error" role="alert"><AlertTriangle size={15} />{error}</p>}
          {uploadInfo && <div className="upload-result"><CheckCircle2 size={15} /><span>Video uploaded</span><span className="upload-id">{uploadInfo.video_id}</span></div>}
        </section>

        <section className="panel session-panel"><div className="demo-panel-heading"><div><p className="eyebrow">BACKEND STATUS</p><h2>Processing state</h2></div><Clock3 size={17} className="subtle-icon" /></div>
          {!session && <div className="session-empty"><span className="status-dot" />Waiting for a video upload</div>}
          {session && <><div className="session-id-block"><span>SESSION ID</span><code>{session.session_id}</code></div><div className="session-status-row"><span className={`session-state state-${session.status}`}><span className="status-dot" />{stateLabel[session.status]}</span>{session.status === 'queued' || session.status === 'processing' ? <span className="live-indicator">BACKEND UPDATES</span> : null}</div>
            <div className="session-progress-label"><span>Processing progress</span><strong>{Math.round((session.progress || 0) * 100)}%</strong></div><progress max="1" value={Math.max(0, Math.min(1, session.progress || 0))} aria-label="Processing progress" className="session-progress" />
            <div className="session-stats"><span>Frames processed<strong>{session.frames_processed}</strong></span><span>Total frames<strong>{session.total_frames || '—'}</strong></span></div>
            {(session.status === 'queued' || session.status === 'processing') && <p className="processing-hint" role="status"><Activity size={14} />Analysis runs on the backend. Progress and detections update as frames are processed; longer or higher-resolution clips can take more time.</p>}
            {session.status === 'failed' && <p className="demo-error" role="alert"><AlertTriangle size={15} />{session.error || 'Backend processing failed.'}</p>}
            {session.status === 'completed' && <p className="session-complete"><CheckCircle2 size={15} />Processing completed</p>}
            {session.status === 'stopped' && <p className="demo-state-message">Processing was stopped by the backend.</p>}
          </>}
          {pollError && <p className="demo-error" role="alert"><WifiOff size={15} />{pollError}</p>}
        </section>
        <p className="demo-trust-note"><Activity size={14} /> Status and detections are supplied by the backend API. Smoke detections are temporarily hidden in this view.</p>
      </aside>
    </section>
  </div>
}
