import { afterEach, describe, expect, it, vi } from 'vitest'
import { api } from './api.js'
import { applyProcessingEvent, isDrawableDetection, mapBoundingBox, parseSessionResponse, synchronizedDetections, uploadAndStart, validateDemoFile } from './demo.js'

const detection = (overrides = {}) => ({
  category: 'person', confidence: 0.83, bbox: [100, 50, 300, 250], frame_number: 12,
  timestamp_seconds: 2, coordinate_space: 'original_decoded_frame_pixels', ...overrides,
})

afterEach(() => vi.restoreAllMocks())

describe('demo workflow contracts', () => {
  it('accepts only nonempty MP4 videos the backend accepts', () => {
    expect(validateDemoFile(new File(['video'], 'sample.MP4', { type: 'video/mp4' }))).toBe('')
    expect(validateDemoFile(new File([], 'empty.mp4', { type: 'video/mp4' }))).toMatch(/empty/)
    expect(validateDemoFile(new File(['data'], 'sample.mov', { type: 'video/quicktime' }))).toMatch(/MP4/)
    expect(validateDemoFile(new File(['data'], 'sample.mp4', { type: 'video/quicktime' }))).toMatch(/type is not supported/)
  })

  it('parses actual session responses and rejects incomplete or unknown responses', () => {
    const response = { session_id: 'session-1', status: 'queued', progress: 0, detections: [] }
    expect(parseSessionResponse(response)).toBe(response)
    expect(() => parseSessionResponse({ status: 'queued', detections: [] })).toThrow(/session ID/)
    expect(() => parseSessionResponse({ session_id: 'session-1', status: 'starting', detections: [] })).toThrow(/unknown processing state/)
    expect(() => parseSessionResponse({ session_id: 'session-1', status: 'queued' })).toThrow(/detection metadata/)
  })

  it('reports upload progress and parses the backend upload response', async () => {
    class FakeXHR {
      static last
      constructor() { this.upload = {}; FakeXHR.last = this }
      open(method, url) { this.method = method; this.url = url }
      setRequestHeader(name, value) { this.header = [name, value] }
      send(body) { this.body = body }
    }
    vi.stubGlobal('XMLHttpRequest', FakeXHR)
    const progress = vi.fn()
    const file = new File(['video'], 'demo.mp4', { type: 'video/mp4' })
    const result = api.uploadVideo(file, progress)
    const xhr = FakeXHR.last
    expect(xhr.method).toBe('POST')
    expect(xhr.url).toMatch(/\/api\/videos$/)
    expect(xhr.body.get('file')).toBe(file)
    xhr.upload.onprogress({ lengthComputable: true, loaded: 25, total: 100 })
    expect(progress).toHaveBeenCalledWith(25)
    xhr.status = 201
    xhr.responseText = JSON.stringify({ video_id: 'video-1', filename: 'demo.mp4', size_bytes: 5, path: 'server-only' })
    xhr.onload()
    await expect(result).resolves.toMatchObject({ video_id: 'video-1', filename: 'demo.mp4' })
  })

  it('surfaces upload API error details', async () => {
    class FakeXHR {
      constructor() { this.upload = {}; FakeXHR.last = this }
      open() {}
      setRequestHeader() {}
      send() {}
    }
    vi.stubGlobal('XMLHttpRequest', FakeXHR)
    const result = api.uploadVideo(new File(['video'], 'demo.mp4', { type: 'video/mp4' }))
    FakeXHR.last.status = 415
    FakeXHR.last.responseText = JSON.stringify({ detail: 'Only MP4 video uploads are supported' })
    FakeXHR.last.onload()
    await expect(result).rejects.toMatchObject({ status: 415, message: 'Only MP4 video uploads are supported' })
  })

  it('starts a fresh backend session from the upload ID', async () => {
    vi.spyOn(api, 'uploadVideo').mockResolvedValue({ video_id: 'video-7', filename: 'a.mp4' })
    vi.spyOn(api, 'createSession').mockResolvedValue({ session_id: 'session-7', status: 'queued', detections: [] })
    const result = await uploadAndStart(new File(['video'], 'a.mp4'), vi.fn())
    expect(api.createSession).toHaveBeenCalledWith('video-7')
    expect(result.session.session_id).toBe('session-7')
  })
})

describe('timestamp synchronization and canvas mapping', () => {
  it('draws only valid actual detection records close to the playback timestamp', () => {
    const rows = [detection(), detection({ frame_number: 13, timestamp_seconds: 2.5 }), detection({ timestamp_seconds: null }), detection({ confidence: 2 })]
    expect(synchronizedDetections(rows, 2.02, 640, 360, 100, 10)).toEqual([rows[0]])
    expect(synchronizedDetections(rows, 2.3, 640, 360, 100, 10)).toEqual([])
    expect(isDrawableDetection(detection({ coordinate_space: 'unknown' }))).toBe(false)
  })

  it('temporarily excludes smoke detections from Demo Mode overlays and results', () => {
    const smokeDetection = detection({ category: 'smoke' })
    expect(isDrawableDetection(smokeDetection)).toBe(false)
    expect(synchronizedDetections([smokeDetection], 2, 640, 360, 100, 10)).toEqual([])
  })

  it('maps source pixel boxes proportionally and centers letterboxed video', () => {
    expect(mapBoundingBox([100, 50, 300, 250], 640, 360, 1280, 720)).toEqual({ x: 200, y: 100, width: 400, height: 400 })
    expect(mapBoundingBox([0, 0, 100, 100], 100, 100, 200, 100)).toEqual({ x: 50, y: 0, width: 100, height: 100 })
    expect(mapBoundingBox([0, 0, 10, 10], 0, 10, 20, 20)).toBeNull()
  })
})

describe('incremental backend progress events', () => {
  it('applies only matching session progress and genuine drawable detections', () => {
    const current = { session_id: 'session-1', status: 'queued', progress: 0, frames_processed: 0, detections: [], last_detections: [] }
    const event = { type: 'processing_progress', session_id: 'session-1', data: { progress: 0.2, frames_processed: 20, detections: [detection(), detection({ coordinate_space: 'unknown' })] } }
    expect(applyProcessingEvent(current, event)).toMatchObject({ status: 'processing', progress: 0.2, frames_processed: 20, detections: [detection()], last_detections: [detection()] })
    expect(applyProcessingEvent(current, { ...event, session_id: 'other' })).toBeNull()
  })

  it('applies backend terminal states and errors without making up detections', () => {
    const current = { session_id: 'session-1', status: 'processing', progress: 0.5, frames_processed: 5, detections: [], last_detections: [] }
    expect(applyProcessingEvent(current, { type: 'processing_completed', session_id: 'session-1', data: { status: 'completed', frames_processed: 10 } })).toMatchObject({ status: 'completed', progress: 1, detections: [] })
    expect(applyProcessingEvent(current, { type: 'processing_failed', session_id: 'session-1', data: { error: 'decoder failed' } })).toMatchObject({ status: 'failed', error: 'decoder failed', detections: [] })
  })
})
