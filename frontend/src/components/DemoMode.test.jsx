import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import DemoMode from './DemoMode.jsx'
import { api } from '../services/api.js'

const session = (status, extra = {}) => ({
  session_id: 'session-abc-123', source_filename: 'demo.mp4', video_path: 'server-only',
  status, progress: status === 'processing' ? 0.4 : 0, total_frames: 20, frames_processed: 8,
  detections: [], last_detections: [], error: null, ...extra,
})

function selectFile(name = 'demo.mp4', type = 'video/mp4', content = 'video') {
  const file = new File([content], name, { type })
  fireEvent.change(screen.getByLabelText('Choose an MP4 video'), { target: { files: [file] } })
  return file
}

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

beforeEach(() => {
  const testUrl = Object.create(URL)
  testUrl.createObjectURL = vi.fn(() => 'blob:demo')
  testUrl.revokeObjectURL = vi.fn()
  vi.stubGlobal('URL', testUrl)
  vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(() => {})
  vi.spyOn(HTMLMediaElement.prototype, 'play').mockImplementation(() => Promise.resolve())
})

describe('Demo Mode simulation workflow', () => {
  it('keeps the SIMULATION label and empty state visible before upload', () => {
    render(<DemoMode />)
    expect(screen.getAllByText('SIMULATION').length).toBeGreaterThan(0)
    expect(screen.getByText('Waiting for a video upload')).toBeInTheDocument()
    expect(screen.getByText(/No detections are displayed until returned by the API/)).toBeInTheDocument()
  })

  it('shows invalid video errors without uploading', () => {
    const uploadSpy = vi.spyOn(api, 'uploadVideo')
    render(<DemoMode />)
    selectFile('unsafe.mov', 'video/quicktime')
    expect(screen.getByRole('alert')).toHaveTextContent(/Only MP4/)
    expect(screen.getAllByText('SIMULATION').length).toBeGreaterThan(0)
    expect(uploadSpy).not.toHaveBeenCalled()
  })

  it('shows upload progress, session ID and backend processing status', async () => {
    let reportProgress
    let resolveUpload
    vi.spyOn(api, 'uploadVideo').mockImplementation((_file, callback) => {
      reportProgress = callback
      return new Promise(resolve => { resolveUpload = resolve })
    })
    vi.spyOn(api, 'createSession').mockResolvedValue(session('processing', { progress: 0.4 }))
    render(<DemoMode />)
    selectFile()
    fireEvent.click(screen.getByRole('button', { name: /Upload and process/ }))
    await waitFor(() => expect(reportProgress).toBeDefined())
    act(() => reportProgress(46))
    expect(screen.getByLabelText('Upload progress')).toHaveValue(46)
    resolveUpload({ video_id: 'video-abc', filename: 'demo.mp4', size_bytes: 5 })
    expect(await screen.findByText('session-abc-123')).toBeInTheDocument()
    expect(await screen.findByText('Processing')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Analysis running/i })).toBeInTheDocument()
    expect(await screen.findByText('40%')).toBeInTheDocument()
    expect(screen.getAllByText('SIMULATION').length).toBeGreaterThan(0)
    expect(api.createSession).toHaveBeenCalledWith('video-abc')
  })

  it('shows backend failed status and returned error without fabricating detections', async () => {
    vi.spyOn(api, 'uploadVideo').mockResolvedValue({ video_id: 'video-failed', filename: 'demo.mp4', size_bytes: 5 })
    vi.spyOn(api, 'createSession').mockResolvedValue(session('failed', { error: 'decoder rejected file' }))
    render(<DemoMode />)
    selectFile()
    fireEvent.click(screen.getByRole('button', { name: /Upload and process/ }))
    expect(await screen.findByText('decoder rejected file')).toBeInTheDocument()
    expect(screen.getByText('Failed')).toBeInTheDocument()
    expect(screen.getByText('No enabled detections match this video time.')).toBeInTheDocument()
    expect(screen.getAllByText('SIMULATION').length).toBeGreaterThan(0)
  })

  it('shows upload API errors clearly', async () => {
    vi.spyOn(api, 'uploadVideo').mockRejectedValue(new Error('Upload exceeds configured limit'))
    render(<DemoMode />)
    selectFile()
    fireEvent.click(screen.getByRole('button', { name: /Upload and process/ }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Upload exceeds configured limit')
    expect(screen.getAllByText('SIMULATION').length).toBeGreaterThan(0)
  })
})
