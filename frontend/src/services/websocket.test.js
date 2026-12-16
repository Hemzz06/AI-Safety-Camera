import { describe, expect, it, vi } from 'vitest'
import { connectEvents, EVENT_SOCKET_URL, subscribeProcessingEvents } from './websocket.js'

class FakeSocket {
  static instances = []
  constructor(url) { this.url = url; this.close = vi.fn(); FakeSocket.instances.push(this) }
}

describe('event socket service', () => {
  it('connects to the documented event endpoint and parses event messages', () => {
    FakeSocket.instances = []
    const onEvent = vi.fn()
    const onStatus = vi.fn()
    const disconnect = connectEvents({ onEvent, onStatus, WebSocketImpl: FakeSocket })
    const socket = FakeSocket.instances[0]
    expect(socket.url).toBe(EVENT_SOCKET_URL)
    socket.onopen()
    socket.onmessage({ data: JSON.stringify({ type: 'processing_progress', data: {} }) })
    socket.onmessage({ data: 'invalid json' })
    expect(onStatus).toHaveBeenLastCalledWith('connected')
    expect(onEvent).toHaveBeenCalledTimes(1)
    disconnect()
    expect(socket.close).toHaveBeenCalledOnce()
  })

  it('fans processing events out to Demo Mode subscribers without another socket', () => {
    FakeSocket.instances = []
    const progress = vi.fn()
    const unsubscribe = subscribeProcessingEvents(progress)
    const disconnect = connectEvents({ WebSocketImpl: FakeSocket })
    const socket = FakeSocket.instances[0]
    socket.onmessage({ data: JSON.stringify({ type: 'processing_progress', session_id: 'session-1', data: { progress: 0.25 } }) })
    socket.onmessage({ data: JSON.stringify({ type: 'incident_created', session_id: 'session-1', data: {} }) })
    expect(progress).toHaveBeenCalledTimes(1)
    expect(progress).toHaveBeenCalledWith(expect.objectContaining({ type: 'processing_progress', session_id: 'session-1' }))
    unsubscribe()
    disconnect()
  })
})
