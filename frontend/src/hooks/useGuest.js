import { useSyncExternalStore } from 'react'
import { guestSession } from '../services/api'

// Re-render when the guest logs in or out. The raw string is the snapshot so React sees stable values.
const snap = () => localStorage.getItem('grk_guest')
export function useGuest() {
  const raw = useSyncExternalStore(guestSession.subscribe, snap, () => null)
  try { return raw ? JSON.parse(raw) : null } catch { return null }
}
