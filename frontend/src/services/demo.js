import { api } from './api.js'

const SESSION_STATES = new Set(['queued', 'processing', 'completed', 'failed', 'stopped'])
// Smoke display is temporarily disabled in the frontend. The backend protocol
// remains unchanged and may still return smoke detections.
const CATEGORIES = new Set(['person', 'fire', 'smoke', 'machete', 'knife', 'baseball bat', 'rifle', 'gun', 'fall'])

export function validateDemoFile(file) {
  if (!file) return 'Choose an MP4 video to begin.'
  if (file.size === 0) return 'This video file is empty.'
  if (!/\.mp4$/i.test(file.name || '')) return 'Only MP4 video files are supported by the backend.'
  if (file.type && !['video/mp4', 'application/octet-stream'].includes(file.type)) {
    return 'This file type is not supported. Choose an MP4 video.'
  }
  return ''
}

export function parseSessionResponse(payload) {
  if (!payload || typeof payload !== 'object' || typeof payload.session_id !== 'string' || !payload.session_id) {
    throw new Error('The API response did not include a valid session ID.')
  }
  if (!SESSION_STATES.has(payload.status)) throw new Error('The API returned an unknown processing state.')
  if (!Array.isArray(payload.detections)) throw new Error('The API response did not include detection metadata.')
  return payload
}

export function applyProcessingEvent(session, event) {
  if (!session || !event || event.session_id !== session.session_id) return null
  const data = event.data && typeof event.data === 'object' ? event.data : {}
  if (event.type === 'processing_started') return { ...session, status: 'processing' }
  if (event.type === 'processing_progress') {
    const incoming = Array.isArray(data.detections) ? data.detections.filter(isDrawableDetection) : []
    const existingKeys = new Set(session.detections.map(item => `${item.frame_number}:${item.category}:${item.confidence}:${item.bbox.join(',')}`))
    const fresh = incoming.filter(item => !existingKeys.has(`${item.frame_number}:${item.category}:${item.confidence}:${item.bbox.join(',')}`))
    return {
      ...session,
      status: 'processing',
      progress: Number.isFinite(data.progress) ? Math.max(0, Math.min(1, data.progress)) : session.progress,
      frames_processed: Number.isInteger(data.frames_processed) ? data.frames_processed : session.frames_processed,
      detections: fresh.length ? [...session.detections, ...fresh] : session.detections,
      last_detections: incoming,
    }
  }
  if (event.type === 'processing_completed' && ['completed', 'stopped'].includes(data.status)) {
    return { ...session, status: data.status, progress: data.status === 'completed' ? 1 : session.progress,
      frames_processed: Number.isInteger(data.frames_processed) ? data.frames_processed : session.frames_processed }
  }
  if (event.type === 'processing_failed') {
    return { ...session, status: 'failed', error: typeof data.error === 'string' ? data.error : 'Backend processing failed.' }
  }
  return null
}

export function isDrawableDetection(detection) {
  return Boolean(
    detection &&
    CATEGORIES.has(detection.category) &&
    Number.isFinite(detection.confidence) && detection.confidence >= 0 && detection.confidence <= 1 &&
    Array.isArray(detection.bbox) && detection.bbox.length === 4 && detection.bbox.every(Number.isFinite) &&
    Number.isInteger(detection.frame_number) && detection.frame_number >= 1 &&
    Number.isFinite(detection.timestamp_seconds) && detection.timestamp_seconds >= 0 &&
    detection.coordinate_space === 'original_decoded_frame_pixels'
  )
}

export function synchronizedDetections(detections, currentTime, videoWidth, videoHeight, totalFrames, duration) {
  if (!Array.isArray(detections) || !Number.isFinite(currentTime) || videoWidth <= 0 || videoHeight <= 0) return []
  const fps = totalFrames > 0 && duration > 0 ? totalFrames / duration : 0
  const tolerance = fps > 0 ? Math.min(0.12, Math.max(0.035, 0.5 / fps)) : 0.08
  return detections.filter(detection => isDrawableDetection(detection) && Math.abs(detection.timestamp_seconds - currentTime) <= tolerance)
}

export function mapBoundingBox(bbox, videoWidth, videoHeight, canvasWidth, canvasHeight) {
  if (!Array.isArray(bbox) || bbox.length !== 4 || !bbox.every(Number.isFinite) ||
      videoWidth <= 0 || videoHeight <= 0 || canvasWidth <= 0 || canvasHeight <= 0) return null
  const scale = Math.min(canvasWidth / videoWidth, canvasHeight / videoHeight)
  const offsetX = (canvasWidth - videoWidth * scale) / 2
  const offsetY = (canvasHeight - videoHeight * scale) / 2
  const [x1, y1, x2, y2] = bbox
  return {
    x: offsetX + x1 * scale,
    y: offsetY + y1 * scale,
    width: (x2 - x1) * scale,
    height: (y2 - y1) * scale,
  }
}

export async function uploadAndStart(file, onProgress) {
  const upload = await api.uploadVideo(file, onProgress)
  if (typeof upload?.video_id !== 'string' || !upload.video_id) {
    throw new Error('The API response did not include a valid video ID.')
  }
  // A new POST /sessions creates a fresh backend inference state for every uploaded video.
  return { upload, session: parseSessionResponse(await api.createSession(upload.video_id)) }
}
