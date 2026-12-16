import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { api } from '../services/api.js'
import { IncidentDetail, IncidentHistory } from './Incidents.jsx'

const incident = (incident_id, overrides = {}) => ({ incident_id, category: incident_id % 2 ? 'fire' : 'smoke', confidence: 0.82, timestamp: `2026-11-${String(incident_id).padStart(2, '0')}T12:00:00Z`, session_id: null, evidence_reference: null, review_status: 'pending', mode: incident_id % 2 ? 'live' : 'simulation', ...overrides })

const originalCreateObjectURL = URL.createObjectURL
const originalRevokeObjectURL = URL.revokeObjectURL
afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  if (originalCreateObjectURL) Object.defineProperty(URL, 'createObjectURL', { configurable: true, value: originalCreateObjectURL })
  else delete URL.createObjectURL
  if (originalRevokeObjectURL) Object.defineProperty(URL, 'revokeObjectURL', { configurable: true, value: originalRevokeObjectURL })
  else delete URL.revokeObjectURL
})

describe('incident history', () => {
  it('renders API records, applies filters, and paginates', async () => {
    const rows = Array.from({ length: 23 }, (_, index) => incident(index + 1))
    vi.spyOn(api, 'incidents').mockResolvedValue(rows)
    render(<MemoryRouter><IncidentHistory /></MemoryRouter>)
    expect(await screen.findByText('23 matching')).toBeInTheDocument()
    expect(screen.getAllByRole('link', { name: /Review/ })).toHaveLength(20)
    expect(screen.getAllByText('LIVE').length).toBeGreaterThan(0)
    expect(screen.getAllByText('SIMULATION · DEMO').length).toBeGreaterThan(0)
    expect(screen.getByLabelText('Filter by severity')).toBeDisabled()
    fireEvent.change(screen.getByLabelText('Filter by event type'), { target: { value: 'fire' } })
    expect(screen.getByText('12 matching')).toBeInTheDocument()
    expect(screen.getAllByRole('link', { name: /Review/ })).toHaveLength(12)
    fireEvent.change(screen.getByLabelText('Filter by mode'), { target: { value: 'demo' } })
    expect(screen.getByText('0 matching')).toBeInTheDocument()
  })

  it('refreshes list records when an incident event revision changes', async () => {
    const fetch = vi.spyOn(api, 'incidents').mockResolvedValue([incident(1)])
    const view = render(<MemoryRouter><IncidentHistory revision={0} /></MemoryRouter>)
    expect(await screen.findByText('1 matching')).toBeInTheDocument()
    fetch.mockResolvedValue([incident(1), incident(2)])
    view.rerender(<MemoryRouter><IncidentHistory revision={1} /></MemoryRouter>)
    expect(await screen.findByText('2 matching')).toBeInTheDocument()
  })

  it('shows empty and API error states without inventing records', async () => {
    vi.spyOn(api, 'incidents').mockResolvedValueOnce([]).mockRejectedValueOnce(new Error('backend offline'))
    const view = render(<MemoryRouter><IncidentHistory /></MemoryRouter>)
    expect(await screen.findByText('No incidents match this view')).toBeInTheDocument()
    view.rerender(<MemoryRouter><IncidentHistory revision={1} /></MemoryRouter>)
    expect(await screen.findByRole('alert')).toHaveTextContent('backend offline')
  })
})

describe('incident detail and supported review actions', () => {
  it('shows linked metadata, available annotated evidence, and PATCH review actions', async () => {
    const item = incident(10, { evidence_reference: 'session:session-10:frames:5-9', session_id: 'session-10', confidence: null, review_status: 'pending' })
    vi.spyOn(api, 'incidents').mockResolvedValue([item])
    vi.spyOn(api, 'session').mockResolvedValue({ session_id: 'session-10', status: 'completed', detections: [{ detection_id: 40, category: 'smoke', confidence: 0.7, frame_number: 6, timestamp_seconds: 2.5 }], video_profile: {} })
    const review = vi.spyOn(api, 'updateIncidentReview').mockResolvedValue({ ...item, review_status: 'reviewed' })
    vi.spyOn(api, 'annotatedVideo').mockResolvedValue(new Blob(['mp4'], { type: 'video/mp4' }))
    Object.defineProperty(URL, 'createObjectURL', { configurable: true, value: vi.fn().mockReturnValue('blob:annotated') })
    Object.defineProperty(URL, 'revokeObjectURL', { configurable: true, value: vi.fn() })
    render(<MemoryRouter initialEntries={['/incidents/10']}><Routes><Route path="/incidents/:incidentId" element={<IncidentDetail />} /></Routes></MemoryRouter>)
    expect((await screen.findAllByText('smoke')).length).toBeGreaterThan(0)
    expect(screen.getByText(/API does not include a verification reason/)).toBeInTheDocument()
    expect(screen.getByText(/Not supplied by incident or detection metadata/)).toBeInTheDocument()
    expect(screen.getByText(/full session video/)).toBeInTheDocument()
    expect(screen.getByText(/Resolve is not supported/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Load annotated session video' }))
    await waitFor(() => expect(api.annotatedVideo).toHaveBeenCalledWith('session-10'))
    expect(await screen.findByLabelText('Annotated source session')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Acknowledge' }))
    await waitFor(() => expect(review).toHaveBeenCalledWith(10, 'reviewed'))
    expect(await screen.findByText('reviewed')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Mark false positive' }))
    await waitFor(() => expect(review).toHaveBeenCalledWith(10, 'dismissed'))
  })
})
