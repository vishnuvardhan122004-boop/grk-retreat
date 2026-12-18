import { useEffect, useState } from 'react'
import { api } from '../services/api'
import { mockEvent } from '../services/mockEvent'

// PREVIEW ONLY: if the backend is unreachable in development, fall back to clearly-labelled mock data.
export function useEvent() {
  const [state, setState] = useState({ event: null, loading: true, error: null, preview: false })
  const load = () => {
    setState((s) => ({ ...s, loading: true, error: null }))
    api
      .getEvent()
      .then((event) => setState({ event, loading: false, error: null, preview: false }))
      .catch((e) => {
        if (import.meta.env.DEV && (e.code === 'network' || e.status >= 500 || e.status === 404)) {
          setState({ event: mockEvent, loading: false, error: null, preview: true })
        } else setState({ event: null, loading: false, error: e.message, preview: false })
      })
  }
  useEffect(load, [])
  return { ...state, reload: load }
}
