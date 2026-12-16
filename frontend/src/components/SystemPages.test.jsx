import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { api } from '../services/api.js'
import { IncidentAnalytics, ModelsHealthPage, SettingsPage, SystemHealthPanel } from './SystemPages.jsx'

afterEach(() => { cleanup(); vi.restoreAllMocks() })

const modelData = (overrides = {}) => ({ health: { state: 'ready', data: { status: 'ok', service: 'camera-api' }, error: '' }, models: { state: 'ready', data: [], error: '' }, socketStatus: 'connected', liveCamera: { camera: 'active', socket: 'connected', sessionId: 'session-x' }, lastSuccessfulUpdate: '2026-11-26T10:00:00Z', refresh: vi.fn(), ...overrides })

describe('models and system health page', () => {
  it('renders API-derived READY, LOAD_FAILED, NOT_CONFIGURED and EXPERIMENTAL labels', () => {
    const data = modelData({ models: { state: 'ready', data: [
      { name: 'person_detector', ready: true, error: null, version: 'v2' },
      { name: 'fire_smoke_detector', ready: false, error: 'weights not found' },
      { name: 'optional_model', ready: false, error: null },
      { name: 'research_model', ready: false, experimental: true },
    ], error: '' } })
    render(<ModelsHealthPage data={data} />)
    expect(screen.getByText('READY')).toBeInTheDocument()
    expect(screen.getByText('LOAD_FAILED')).toBeInTheDocument()
    expect(screen.getByText('NOT_CONFIGURED')).toBeInTheDocument()
    expect(screen.getByText('EXPERIMENTAL')).toBeInTheDocument()
    expect(screen.getByText('weights not found')).toBeInTheDocument()
    expect(screen.getByText('v2')).toBeInTheDocument()
    expect(screen.getByText('Unavailable')).toBeInTheDocument()
    expect(screen.getByText('Camera connected')).toBeInTheDocument()
    expect(screen.getAllByText('connected').length).toBeGreaterThan(0)
  })

  it('uses the documented retry-load endpoint and displays backend load failure details', async () => {
    const data = modelData({ models: { state: 'ready', data: [{ name: 'person_detector', ready: false, error: 'weights missing' }], error: '' } })
    vi.spyOn(api, 'loadModel').mockRejectedValue(new Error('device allocation failed'))
    render(<ModelsHealthPage data={data} />)
    fireEvent.click(screen.getByRole('button', { name: 'Retry model load' }))
    expect(await screen.findByText('device allocation failed')).toBeInTheDocument()
    expect(api.loadModel).toHaveBeenCalledWith('person_detector')
  })

  it('reports model API offline state rather than inventing readiness', () => {
    render(<ModelsHealthPage data={modelData({ models: { state: 'error', data: [], error: 'backend offline' } })} />)
    expect(screen.getByRole('alert')).toHaveTextContent('backend offline')
    expect(screen.queryByText('READY')).not.toBeInTheDocument()
  })

  it('displays system health and unavailable active-job counts clearly', () => {
    render(<SystemHealthPanel health={{ state: 'error', data: null, error: 'connection refused' }} lastSuccessfulUpdate={null} liveCamera={{ camera: 'stopped', socket: 'offline' }} websocketStatus="offline" />)
    expect(screen.getByText('Offline')).toBeInTheDocument()
    expect(screen.getByText('Active processing jobs')).toBeInTheDocument()
    expect(screen.getByText('Unavailable')).toBeInTheDocument()
    expect(screen.getByText(/does not expose a session list/)).toBeInTheDocument()
    expect(screen.getByText('offline')).toBeInTheDocument()
    expect(screen.getByText(/No successful update yet/)).toBeInTheDocument()
  })
})

describe('incident analytics and settings', () => {
  it('shows actual categorized and mode-separated records and trend data', async () => {
    vi.spyOn(api, 'incidents').mockResolvedValue([
      { incident_id: 1, category: 'fire', confidence: 0.8, timestamp: '2026-11-20T12:00:00Z', mode: 'live', review_status: 'pending' },
      { incident_id: 2, category: 'smoke', confidence: 0.4, timestamp: '2026-11-20T13:00:00Z', mode: 'simulation', review_status: 'pending' },
    ])
    render(<IncidentAnalytics />)
    expect(await screen.findByText('Reported incident activity')).toBeInTheDocument()
    expect(screen.getByText('SIMULATION incidents')).toBeInTheDocument()
    expect(screen.getByText('Incidents by category')).toBeInTheDocument()
    expect(screen.getByText('Incident trend by date')).toBeInTheDocument()
    expect(screen.getByRole('img', { name: /Incident counts by date/ })).toBeInTheDocument()
    expect(screen.getByText(/no aggregate endpoint, detection accuracy/)).toBeInTheDocument()
  })

  it('shows loading, empty and offline states for analytics', async () => {
    vi.spyOn(api, 'incidents').mockResolvedValueOnce([]).mockRejectedValueOnce(new Error('API offline'))
    const view = render(<IncidentAnalytics />)
    expect(await screen.findByText(/returned no records/)).toBeInTheDocument()
    view.rerender(<IncidentAnalytics revision={1} />)
    expect(await screen.findByRole('alert')).toHaveTextContent('API offline')
  })

  it('keeps settings read-only and lists only documented request fields', () => {
    const { container } = render(<SettingsPage />)
    expect(screen.getByText(/does not expose a settings read or update endpoint/)).toBeInTheDocument()
    expect(screen.getByText('sampling_mode')).toBeInTheDocument()
    expect(screen.getByText('timestamp_max_gap_seconds')).toBeInTheDocument()
    expect(container.querySelectorAll('input, select, button')).toHaveLength(0)
  })
})
