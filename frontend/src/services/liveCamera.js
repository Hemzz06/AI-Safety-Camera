import { mapBoundingBox } from './demo.js'

export const LIVE_CAMERA_LIMITS = Object.freeze({
  maxDimension: 1280,
  maxJpegBytes: 3.5 * 1024 * 1024,
  jpegQuality: 0.75,
  framesPerSecond: 1,
  frameAckTimeoutMs: 5000,
})

// Smoke display is temporarily disabled in the frontend. The backend protocol
// remains unchanged and may still return smoke detections.
const CATEGORIES = new Set(['person', 'fire', 'smoke', 'machete', 'knife', 'baseball bat', 'rifle', 'gun', 'fall'])

export function requestVideoOnlyStream(mediaDevices, deviceId = '') {
  if (!mediaDevices?.getUserMedia) throw new Error('Camera access is not available in this browser. Use localhost or HTTPS.')
  const video = deviceId ? { deviceId: { exact: deviceId } } : true
  return mediaDevices.getUserMedia({ audio: false, video })
}

export async function listVideoDevices(mediaDevices) {
  if (!mediaDevices?.enumerateDevices) return []
  const devices = await mediaDevices.enumerateDevices()
  return devices.filter(device => device.kind === 'videoinput').map((device, index) => ({
    deviceId: device.deviceId,
    label: device.label || `Camera ${index + 1}`,
  }))
}

export function scaledFrameDimensions(width, height, maxDimension = LIVE_CAMERA_LIMITS.maxDimension) {
  if (!Number.isFinite(width) || !Number.isFinite(height) || width < 1 || height < 1) return null
  const scale = Math.min(1, maxDimension / Math.max(width, height))
  return { width: Math.max(1, Math.round(width * scale)), height: Math.max(1, Math.round(height * scale)) }
}

export function encodeVideoFrame(video, canvas, {
  quality = LIVE_CAMERA_LIMITS.jpegQuality,
  maxDimension = LIVE_CAMERA_LIMITS.maxDimension,
  maxBytes = LIVE_CAMERA_LIMITS.maxJpegBytes,
} = {}) {
  const dimensions = scaledFrameDimensions(video?.videoWidth, video?.videoHeight, maxDimension)
  if (!dimensions || !canvas) return Promise.reject(new Error('Camera video is not ready yet.'))
  canvas.width = dimensions.width
  canvas.height = dimensions.height
  const context = canvas.getContext('2d')
  if (!context) return Promise.reject(new Error('Could not prepare a camera frame.'))
  context.drawImage(video, 0, 0, dimensions.width, dimensions.height)
  return new Promise((resolve, reject) => {
    canvas.toBlob((blob) => {
      if (!blob) { reject(new Error('Could not encode a camera frame as JPEG.')); return }
      if (blob.type !== 'image/jpeg') { reject(new Error('Camera frame encoder did not return JPEG data.')); return }
      if (blob.size > maxBytes) { reject(new Error('Encoded camera frame exceeds the safe size limit.')); return }
      resolve({ blob, ...dimensions })
    }, 'image/jpeg', quality)
  })
}

export function createFrameMetadata(sequence, width, height, captureTimestamp = new Date().toISOString()) {
  if (!Number.isInteger(sequence) || sequence < 1 || width < 1 || height < 1) throw new Error('Invalid live-camera frame metadata.')
  return { sequence, capture_timestamp: captureTimestamp, width, height, mime_type: 'image/jpeg' }
}

export function parseLiveFrameResult(message, expectedSessionId) {
  if (!message || message.type !== 'frame_result' || message.session_id !== expectedSessionId ||
      !Number.isInteger(message.sequence) || message.sequence < 1 ||
      !Number.isFinite(message.width) || !Number.isFinite(message.height) ||
      !Number.isFinite(message.processing_ms) || !Array.isArray(message.detections)) return null
  const detections = message.detections.filter(detection =>
    detection && CATEGORIES.has(detection.category) &&
    Number.isFinite(detection.confidence) && detection.confidence >= 0 && detection.confidence <= 1 &&
    Array.isArray(detection.bbox) && detection.bbox.length === 4 && detection.bbox.every(Number.isFinite) &&
    detection.frame_sequence === message.sequence && detection.frame_timestamp === message.capture_timestamp &&
    Number.isFinite(detection.processing_ms)
  )
  return {
    sequence: message.sequence,
    capture_timestamp: message.capture_timestamp,
    width: message.width,
    height: message.height,
    processing_ms: message.processing_ms,
    detections,
  }
}

export function mapLiveBoundingBox(bbox, frameWidth, frameHeight, canvasWidth, canvasHeight) {
  return mapBoundingBox(bbox, frameWidth, frameHeight, canvasWidth, canvasHeight)
}

export function liveSocketUrl(apiBase, sessionId) {
  return `${apiBase.replace(/\/$/, '').replace(/^http/, 'ws')}/ws/live-camera/${encodeURIComponent(sessionId)}`
}

export function delay(ms) {
  return new Promise(resolve => setTimeout(resolve, ms))
}
