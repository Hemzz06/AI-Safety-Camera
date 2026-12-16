import { describe, expect, it, vi } from 'vitest'
import { createFrameMetadata, encodeVideoFrame, listVideoDevices, liveSocketUrl, mapLiveBoundingBox, parseLiveFrameResult, requestVideoOnlyStream, scaledFrameDimensions } from './liveCamera.js'
import { connectLiveCameraSocket } from './websocket.js'

describe('live camera protocol helpers', () => {
  it('requests video only and classifies available browser cameras', async () => {
    const media = { getUserMedia: vi.fn().mockResolvedValue('stream'), enumerateDevices: vi.fn().mockResolvedValue([
      { kind: 'audioinput', deviceId: 'mic' }, { kind: 'videoinput', deviceId: 'camera-a', label: '' },
    ]) }
    await expect(requestVideoOnlyStream(media, 'camera-a')).resolves.toBe('stream')
    expect(media.getUserMedia).toHaveBeenCalledWith({ audio: false, video: { deviceId: { exact: 'camera-a' } } })
    await expect(listVideoDevices(media)).resolves.toEqual([{ deviceId: 'camera-a', label: 'Camera 1' }])
  })

  it('bounds encoded frame dimensions and rejects invalid sources', () => {
    expect(scaledFrameDimensions(3840, 2160)).toEqual({ width: 1280, height: 720 })
    expect(scaledFrameDimensions(640, 360)).toEqual({ width: 640, height: 360 })
    expect(scaledFrameDimensions(0, 360)).toBeNull()
  })

  it('maps backend pixel coordinates to an aspect-preserving preview canvas', () => {
    expect(mapLiveBoundingBox([10, 20, 30, 60], 640, 360, 1280, 720)).toEqual({ x: 20, y: 40, width: 40, height: 80 })
    expect(mapLiveBoundingBox([0, 0, 10, 10], 100, 100, 200, 100)).toEqual({ x: 50, y: 0, width: 10, height: 10 })
  })

  it('encodes matching JPEG dimensions and enforces the byte limit', async () => {
    const canvas = { getContext: () => ({ drawImage: vi.fn() }), toBlob: callback => callback(new Blob(['jpeg'], { type: 'image/jpeg' })) }
    await expect(encodeVideoFrame({ videoWidth: 1920, videoHeight: 1080 }, canvas)).resolves.toMatchObject({ width: 1280, height: 720, blob: { type: 'image/jpeg' } })
    await expect(encodeVideoFrame({ videoWidth: 1, videoHeight: 1 }, { ...canvas, toBlob: callback => callback(new Blob(['x'], { type: 'image/png' })) })).rejects.toThrow(/JPEG/)
  })

  it('validates real frame results and their detection metadata', () => {
    const response = { type: 'frame_result', session_id: 's1', sequence: 3, capture_timestamp: 'now', width: 640, height: 480, processing_ms: 12.5, detections: [
      { category: 'person', confidence: 0.7, bbox: [1, 2, 3, 4], frame_sequence: 3, frame_timestamp: 'now', processing_ms: 12.5 },
      { category: 'smoke', confidence: 0.9, bbox: [1, 2, 3, 4], frame_sequence: 3, frame_timestamp: 'now', processing_ms: 12.5 },
      { category: 'unknown', confidence: 0.99, bbox: [1, 2, 3, 4], frame_sequence: 3, frame_timestamp: 'now', processing_ms: 1 },
    ] }
    expect(parseLiveFrameResult(response, 's1')?.detections).toHaveLength(1)
    expect(parseLiveFrameResult(response, 's1')?.detections[0].category).toBe('person')
    expect(parseLiveFrameResult(response, 'other')).toBeNull()
    expect(createFrameMetadata(3, 640, 480, 'now')).toEqual({ sequence: 3, capture_timestamp: 'now', width: 640, height: 480, mime_type: 'image/jpeg' })
  })

  it('builds the dedicated ingest endpoint and sends each frame as metadata then binary', async () => {
    expect(liveSocketUrl('http://host:8001/api', 's/1')).toBe('ws://host:8001/api/ws/live-camera/s%2F1')
    class FakeSocket {
      static OPEN = 1
      static last
      constructor(url) { this.url = url; this.readyState = 0; FakeSocket.last = this }
      send(value) { (this.sent ||= []).push(value) }
      close() {}
    }
    const connected = connectLiveCameraSocket('s1', { WebSocketImpl: FakeSocket })
    FakeSocket.last.readyState = 1
    FakeSocket.last.onopen()
    const socket = await connected
    const blob = new Blob(['frame'], { type: 'image/jpeg' })
    socket.sendFrame({ sequence: 1 }, blob)
    expect(FakeSocket.last.url).toMatch(/\/ws\/live-camera\/s1$/)
    expect(FakeSocket.last.sent).toEqual([JSON.stringify({ sequence: 1 }), blob])
  })
})
