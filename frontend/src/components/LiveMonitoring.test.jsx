import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import LiveMonitoring from './LiveMonitoring.jsx'
import { api } from '../services/api.js'
import * as sockets from '../services/websocket.js'

const models = { models: [{ name: 'person_detector', ready: true }, { name: 'fire_smoke_detector', ready: true }] }
let tracks
let socketHandlers
let sessionNumber

function setupMedia({ reject, noDevices = false } = {}) {
  tracks = [{ stop: vi.fn() }]
  Object.defineProperty(navigator, 'mediaDevices', { configurable: true, value: {
    getUserMedia: reject ? vi.fn().mockRejectedValue(reject) : vi.fn().mockResolvedValue({ getTracks: () => tracks }),
    enumerateDevices: vi.fn().mockResolvedValue(noDevices ? [] : [{ kind: 'videoinput', deviceId: 'cam1', label: 'Camera A' }]),
  } })
}

function setupApis() {
  vi.spyOn(api, 'models').mockResolvedValue(models)
  sessionNumber = 0
  vi.spyOn(api, 'createLiveCameraSession').mockImplementation(async () => ({ session_id: `live-${++sessionNumber}`, status: 'active', last_sequence: 0 }))
  vi.spyOn(api, 'liveCameraSession').mockResolvedValue({ session_id: 'live-1', status: 'stopped' })
  vi.spyOn(api, 'stopLiveCameraSession').mockResolvedValue({ status: 'stopped' })
  socketHandlers = []
  vi.spyOn(sockets, 'connectLiveCameraSocket').mockImplementation(async (_id, handlers) => {
    socketHandlers.push(handlers)
    return { readyState: 1, sendFrame: vi.fn(() => true), close: vi.fn() }
  })
}

afterEach(() => { cleanup(); vi.restoreAllMocks(); delete navigator.mediaDevices })

function stubCanvas() {
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue({ clearRect: vi.fn(), scale: vi.fn(), strokeRect: vi.fn(), fillRect: vi.fn(), fillText: vi.fn(), measureText: text => ({ width: text.length * 6 }) })
}

describe('Live Monitoring', () => {
  it('keeps the SIMULATION indicator visible and reports denied camera permission', async () => {
    setupApis()
    setupMedia({ reject: Object.assign(new Error('denied'), { name: 'NotAllowedError' }) })
    render(<LiveMonitoring />)
    expect(screen.getByText('SIMULATION')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Start Camera/i }))
    expect(await screen.findByRole('alert')).toHaveTextContent(/permission was denied/i)
    expect(screen.getByText('SIMULATION')).toBeInTheDocument()
  })

  it('reports an unavailable camera and lists actual video inputs', async () => {
    setupApis()
    setupMedia({ reject: Object.assign(new Error('missing'), { name: 'NotFoundError' }), noDevices: true })
    render(<LiveMonitoring />)
    fireEvent.click(screen.getByRole('button', { name: /Start Camera/i }))
    expect(await screen.findByRole('alert')).toHaveTextContent(/No camera is available/)
  })

  it('starts a backend session, displays person/fire results, hides smoke and stops tracks/session', async () => {
    setupApis()
    setupMedia()
    stubCanvas()
    render(<LiveMonitoring incidentNotifications={[{ type: 'incident_created', category: 'person', timestamp: '2026-01-01' }]} />)
    expect(await screen.findByRole('option', { name: 'Camera A' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Start Camera/i }))
    expect(await screen.findByText('live-1')).toBeInTheDocument()
    expect(screen.getByText(/SIMULATION/)).toBeInTheDocument()
    expect(screen.getAllByText(/person/).length).toBeGreaterThan(0)
    expect(sockets.connectLiveCameraSocket).toHaveBeenCalledWith('live-1', expect.any(Object))
    const timestamp = new Date().toISOString()
    socketHandlers[0].onMessage({ type: 'frame_result', session_id: 'live-1', sequence: 1, capture_timestamp: timestamp, width: 640, height: 480, processing_ms: 14.2, detections: ['person', 'fire', 'smoke'].map((category, index) => ({ category, confidence: 0.6 + index / 10, bbox: [10, 10, 50, 70], frame_sequence: 1, frame_timestamp: timestamp, processing_ms: 14.2 })) })
    expect(await screen.findAllByText('14.2 ms')).toHaveLength(2)
    expect(screen.getByText('60.0%')).toBeInTheDocument()
    expect(screen.getByText('fire')).toBeInTheDocument()
    expect(screen.queryByText('smoke')).not.toBeInTheDocument()
    expect(screen.getByText(/Smoke detections are temporarily hidden/)).toBeInTheDocument()
    expect(HTMLCanvasElement.prototype.getContext).toHaveBeenCalled()
    expect(screen.getByText('Incident notifications')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Stop Camera/i }))
    await waitFor(() => expect(api.stopLiveCameraSession).toHaveBeenCalledWith('live-1'))
    expect(tracks[0].stop).toHaveBeenCalledOnce()
    expect(await screen.findByText('Camera is off')).toBeInTheDocument()
  })

  it('reconnects by waiting for the old session to stop and creating a fresh session', async () => {
    setupApis()
    setupMedia()
    stubCanvas()
    render(<LiveMonitoring />)
    fireEvent.click(screen.getByRole('button', { name: /Start Camera/i }))
    await screen.findByText('live-1')
    socketHandlers[0].onClose({ code: 1006 })
    await waitFor(() => expect(api.createLiveCameraSession).toHaveBeenCalledTimes(2), { timeout: 4000 })
    expect(sockets.connectLiveCameraSocket).toHaveBeenCalledTimes(2)
    expect(sockets.connectLiveCameraSocket).toHaveBeenLastCalledWith('live-2', expect.any(Object))
  })
})
