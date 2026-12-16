import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import App from './App.jsx'
import * as sockets from './services/websocket.js'

afterEach(() => { cleanup(); vi.restoreAllMocks() })
const jsonResponse = (body) => ({ ok: true, status: 200, json: async () => body })

describe('operations dashboard', () => {
  it('renders model readiness and its error exactly as returned by the API', async () => {
    vi.stubGlobal('fetch', vi.fn(async (url) => {
      if (url.endsWith('/health')) return jsonResponse({ status: 'ok', service: 'ai-safety-camera' })
      if (url.endsWith('/models')) return jsonResponse({ models: [{ name: 'person_detector', ready: false, error: 'weights unavailable' }] })
      return jsonResponse([])
    }))
    render(<MemoryRouter initialEntries={['/models']}><App /></MemoryRouter>)
    expect(await screen.findByText('weights unavailable')).toBeInTheDocument()
    expect(screen.getByText('person_detector')).toBeInTheDocument()
    expect(screen.getByText('LOAD_FAILED')).toBeInTheDocument()
  })

  it('shows an offline state when the health endpoint cannot be reached', async () => {
    vi.stubGlobal('fetch', vi.fn(async (url) => {
      if (url.endsWith('/health')) throw new TypeError('offline')
      if (url.endsWith('/models')) return jsonResponse({ models: [] })
      return jsonResponse([])
    }))
    render(<MemoryRouter><App /></MemoryRouter>)
    await waitFor(() => expect(screen.getAllByText('Offline').length).toBeGreaterThan(0))
    expect(screen.getAllByText(/API is unreachable/).length).toBeGreaterThan(0)
  })

  it('refreshes the incident history when the events socket broadcasts incident_created', async () => {
    const first = { incident_id: 1, category: 'smoke', confidence: 0.75, timestamp: '2026-11-20T12:00:00Z', mode: 'live', review_status: 'pending' }
    const second = { incident_id: 2, category: 'fire', confidence: 0.91, timestamp: '2026-11-21T12:00:00Z', mode: 'simulation', review_status: 'pending' }
    let records = [first]
    let eventHandlers
    vi.spyOn(sockets, 'connectEvents').mockImplementation(handlers => { eventHandlers = handlers; return vi.fn() })
    vi.stubGlobal('fetch', vi.fn(async url => {
      if (url.endsWith('/health')) return jsonResponse({ status: 'ok' })
      if (url.endsWith('/models')) return jsonResponse({ models: [] })
      return jsonResponse(records)
    }))
    render(<MemoryRouter initialEntries={['/incidents']}><App /></MemoryRouter>)
    expect(await screen.findByText('1 matching')).toBeInTheDocument()
    records = [first, second]
    eventHandlers.onEvent({ type: 'incident_created', session_id: 'session-2', data: second })
    expect(await screen.findByText('2 matching')).toBeInTheDocument()
    expect(screen.getByText('SIMULATION · DEMO')).toBeInTheDocument()
  })

  it('opens notifications popover and help dialog interactively', async () => {
    let eventHandlers
    vi.spyOn(sockets, 'connectEvents').mockImplementation(handlers => { eventHandlers = handlers; return vi.fn() })
    vi.stubGlobal('fetch', vi.fn(async (url) => {
      if (url.endsWith('/health')) return jsonResponse({ status: 'ok', service: 'ai-safety-camera' })
      if (url.endsWith('/models')) return jsonResponse({ models: [] })
      return jsonResponse([])
    }))
    render(<MemoryRouter><App /></MemoryRouter>)
    eventHandlers.onEvent({ type: 'incident_created', session_id: 's-1', data: { incident_id: 9, category: 'fire', mode: 'simulation', timestamp: '2026-12-16T12:00:00Z' } })
    fireEvent.click(screen.getByLabelText('Notifications'))
    expect(await screen.findByRole('dialog', { name: 'Recent notifications' })).toBeInTheDocument()
    expect(screen.getByText('fire')).toBeInTheDocument()

    fireEvent.click(screen.getByText(/Help & documentation/i))
    expect(await screen.findByRole('dialog', { name: 'Sentinel Operations Guide' })).toBeInTheDocument()
    fireEvent.click(screen.getByLabelText('Close help dialog'))
    expect(screen.queryByRole('dialog', { name: 'Sentinel Operations Guide' })).not.toBeInTheDocument()
  })
})
