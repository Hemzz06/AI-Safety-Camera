const base = (import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8001/api').replace(/\/$/, '')
export const EVENT_SOCKET_URL = `${base.replace(/^http/, 'ws')}/ws/events`
export const LIVE_CAMERA_SOCKET_URL = `${base.replace(/^http/, 'ws')}/ws/live-camera`

const processingEventTypes = new Set(['processing_started', 'processing_progress', 'processing_completed', 'processing_failed'])
const processingListeners = new Set()

export function subscribeProcessingEvents(listener) {
  processingListeners.add(listener)
  return () => processingListeners.delete(listener)
}

function publishProcessingEvent(event) {
  if (!processingEventTypes.has(event.type) || typeof event.session_id !== 'string') return
  processingListeners.forEach(listener => listener(event))
}

export function connectEvents({ onEvent = () => {}, onStatus = () => {}, WebSocketImpl = WebSocket, retryMs = 2500 } = {}) {
  let socket
  let timer
  let stopped = false
  let intentionalClose = false

  const connect = () => {
    if (stopped) return
    intentionalClose = false
    onStatus('connecting')
    try {
      socket = new WebSocketImpl(EVENT_SOCKET_URL)
      socket.onopen = () => onStatus('connected')
      socket.onmessage = ({ data }) => {
        try {
          const message = JSON.parse(data)
          if (message && typeof message.type === 'string') {
            onEvent(message)
            publishProcessingEvent(message)
          }
        } catch { /* ignore malformed broadcast messages */ }
      }
      socket.onerror = () => onStatus('offline')
      socket.onclose = () => {
        onStatus('offline')
        if (!stopped && !intentionalClose) timer = setTimeout(connect, retryMs)
      }
    } catch {
      onStatus('offline')
      if (!stopped) timer = setTimeout(connect, retryMs)
    }
  }
  connect()
  return () => {
    stopped = true
    intentionalClose = true
    clearTimeout(timer)
    socket?.close()
  }
}

export function connectLiveCameraSocket(sessionId, {
  onMessage = () => {}, onStatus = () => {}, onClose = () => {},
  WebSocketImpl = WebSocket,
} = {}) {
  const url = `${LIVE_CAMERA_SOCKET_URL}/${encodeURIComponent(sessionId)}`
  let socket
  let settled = false
  const connection = new Promise((resolve, reject) => {
    try {
      socket = new WebSocketImpl(url)
      onStatus('connecting')
      socket.onopen = () => {
        onStatus('connected')
        settled = true
        resolve({
          sendFrame(metadata, jpegBlob) {
            if (socket.readyState !== (WebSocketImpl.OPEN ?? 1)) return false
            socket.send(JSON.stringify(metadata))
            socket.send(jpegBlob)
            return true
          },
          close(code = 1000, reason = 'Client stopped monitoring') { socket.close(code, reason) },
          get readyState() { return socket.readyState },
        })
      }
      socket.onmessage = ({ data }) => {
        try {
          const message = JSON.parse(data)
          if (message && typeof message.type === 'string') onMessage(message)
        } catch { /* ignore malformed socket messages */ }
      }
      socket.onerror = () => onStatus('offline')
      socket.onclose = (event) => {
        onStatus('offline')
        onClose(event, { connected: settled })
        if (!settled) reject(new Error(`Live camera socket closed before connecting (code ${event.code}).`))
      }
    } catch (error) {
      onStatus('offline')
      reject(error)
    }
  })
  return connection
}
