const configuredBase = import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8001/api'
export const API_BASE_URL = configuredBase.replace(/\/$/, '')

export class ApiError extends Error {
  constructor(message, { status, cause } = {}) {
    super(message, { cause })
    this.name = 'ApiError'
    this.status = status
  }
}

async function responseError(response) {
  let detail = `Request failed (${response.status})`
  try {
    const body = await response.json()
    if (typeof body.detail === 'string') detail = body.detail
    else if (body.detail && typeof body.detail.message === 'string') detail = body.detail.message
    else if (Array.isArray(body.detail)) detail = 'The API rejected the request. Check the supplied values.'
  } catch { /* response may not contain JSON */ }
  return new ApiError(detail, { status: response.status })
}

async function request(path, options = {}) {
  let response
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...options,
      headers: { Accept: 'application/json', ...options.headers },
    })
  } catch (cause) {
    throw new ApiError('The API is unreachable. Check that the backend is running.', { cause })
  }
  if (!response.ok) throw await responseError(response)
  return response.status === 204 ? null : response.json()
}

async function requestBlob(path) {
  let response
  try { response = await fetch(`${API_BASE_URL}${path}`, { headers: { Accept: 'video/mp4' } }) }
  catch (cause) { throw new ApiError('The API is unreachable. Check that the backend is running.', { cause }) }
  if (!response.ok) throw await responseError(response)
  return response.blob()
}

function uploadWithProgress(file, onProgress = () => {}) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('POST', `${API_BASE_URL}/videos`)
    xhr.setRequestHeader('Accept', 'application/json')
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) onProgress(Math.min(100, Math.round((event.loaded / event.total) * 100)))
    }
    xhr.onerror = () => reject(new ApiError('The API is unreachable. Check that the backend is running.'))
    xhr.onabort = () => reject(new ApiError('The upload was cancelled.'))
    xhr.onload = async () => {
      if (xhr.status < 200 || xhr.status >= 300) {
        const response = { status: xhr.status, json: async () => JSON.parse(xhr.responseText || '{}') }
        reject(await responseError(response))
        return
      }
      try {
        resolve(JSON.parse(xhr.responseText))
      } catch (cause) {
        reject(new ApiError('The API returned an unreadable upload response.', { cause }))
      }
    }
    const body = new FormData()
    body.append('file', file)
    xhr.send(body)
  })
}

export const api = {
  health: () => request('/health'),
  models: () => request('/models'),
  incidents: ({ limit = 100, offset = 0 } = {}) => request(`/incidents?limit=${limit}&offset=${offset}`),
  updateIncidentReview: (id, reviewStatus) => request(`/incidents/${encodeURIComponent(id)}/review`, {
    method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ review_status: reviewStatus }),
  }),
  annotatedVideo: (sessionId) => requestBlob(`/sessions/${encodeURIComponent(sessionId)}/annotated-video`),
  session: (id) => request(`/sessions/${encodeURIComponent(id)}`),
  createLiveCameraSession: () => request('/live-camera/sessions', { method: 'POST' }),
  liveCameraSession: (id) => request(`/live-camera/sessions/${encodeURIComponent(id)}`),
  liveCameraDetections: (id) => request(`/live-camera/sessions/${encodeURIComponent(id)}/detections`),
  stopLiveCameraSession: (id) => request(`/live-camera/sessions/${encodeURIComponent(id)}/stop`, { method: 'POST' }),
  uploadVideo: uploadWithProgress,
  createSession: (videoId) => request('/sessions', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ video_id: videoId }),
  }),
  stopSession: (id) => request(`/sessions/${encodeURIComponent(id)}/stop`, { method: 'POST' }),
  loadModel: (name) => request(`/models/${encodeURIComponent(name)}/load`, { method: 'POST' }),
}
