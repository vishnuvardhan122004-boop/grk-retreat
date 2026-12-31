// All backend communication lives here. UI components never call fetch directly.
const BASE = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/$/, '')

export class ApiError extends Error {
  constructor(message, code, status, fields, booking) {
    super(message)
    this.code = code
    this.status = status
    this.fields = fields
    this.booking = booking // gate refusals say whose booking it is
  }
}

async function request(path, { method = 'GET', body, headers = {}, raw = false, form = false } = {}) {
  let res
  try {
    res = await fetch(`${BASE}/api/v1${path}`, {
      method,
      headers: { ...(form ? {} : { 'Content-Type': 'application/json' }), ...headers },
      body: body ? (form ? body : JSON.stringify(body)) : undefined,
    })
  } catch {
    throw new ApiError('Cannot reach the server. Check your connection and try again.', 'network', 0)
  }
  if (res.ok && raw) return res
  if (res.status === 204) return {}
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    const msg = data?.error?.message || 'Something went wrong. Please try again.'
    const fieldMsg = !data?.error && typeof data === 'object' ? Object.entries(data).map(([k, v]) => `${k}: ${[].concat(v).join(' ')}`).join(' · ') : null
    throw new ApiError(fieldMsg || msg, data?.error?.code, res.status, data?.error ? undefined : data, data?.error?.booking)
  }
  return data
}

// ---- Guest account (session kept in localStorage so the guest stays logged in for up to 30 days) ----
const GKEY = 'grk_guest'
const listeners = new Set()
export const guestSession = {
  get: () => { try { return JSON.parse(localStorage.getItem(GKEY)) } catch { return null } },
  set: (v) => { localStorage.setItem(GKEY, JSON.stringify(v)); listeners.forEach((f) => f()) },
  clear: () => { localStorage.removeItem(GKEY); listeners.forEach((f) => f()) },
  subscribe: (f) => { listeners.add(f); return () => listeners.delete(f) },
}
const guestAuth = () => { const s = guestSession.get(); return s ? { Authorization: `Bearer ${s.session}` } : {} }
const guestCall = async (fn) => {
  try { return await fn() } catch (e) { if (e.status === 401 && e.code === 'unauthenticated') guestSession.clear(); throw e }
}

export const guestApi = {
  register: async (body) => { const r = await request('/auth/register/', { method: 'POST', body }); guestSession.set(r); return r },
  login: async (phone, password) => { const r = await request('/auth/login/', { method: 'POST', body: { phone, password } }); guestSession.set(r); return r },
  changePassword: (old_password, new_password) => guestCall(async () => {
    const r = await request('/auth/password/', { method: 'POST', body: { old_password, new_password }, headers: guestAuth() })
    guestSession.set(r)
    return r
  }),
  myBookings: () => guestCall(() => request('/me/bookings/', { headers: guestAuth() })),
  logout: () => guestSession.clear(),
}

export const api = {
  getEvent: () => request('/event/'),
  // The server calculates the real payable amount; anything shown client-side is only a preview.
  createBooking: (payload, idempotencyKey) =>
    request('/bookings/', { method: 'POST', body: payload, headers: { 'Idempotency-Key': idempotencyKey, ...guestAuth() } })
      .catch((e) => { if (e.status === 401) guestSession.clear(); throw e }),
  submitUtr: (reference, payload) =>
    request(`/bookings/${reference}/submit-utr/`, { method: 'POST', body: payload }),
  findBookings: (email, phone) => request('/bookings/find/', { method: 'POST', body: { email, phone } }),
  getBooking: (reference, token) => request(`/bookings/${reference}/?token=${encodeURIComponent(token)}`),
}

// ---- Staff / admin (token kept in sessionStorage, cleared when the tab closes) ----
const KEY = 'grk_staff'
export const staffSession = {
  get: () => { try { return JSON.parse(sessionStorage.getItem(KEY)) } catch { return null } },
  set: (v) => sessionStorage.setItem(KEY, JSON.stringify(v)),
  clear: () => sessionStorage.removeItem(KEY),
}
const auth = () => ({ Authorization: `Token ${staffSession.get()?.token}` })
const guarded = async (fn) => {
  try { return await fn() } catch (e) { if (e.status === 401 || e.status === 403) { if (e.status === 401) staffSession.clear() } throw e }
}

export const staffApi = {
  login: async (username, password) => {
    const r = await request('/auth/token/', { method: 'POST', body: { username, password } })
    staffSession.set(r)
    return r
  },
  // id is {code} from a scanned QR, or {reference} picked from the guest search
  lookup: (id) => guarded(() => request('/checkin/lookup/', { method: 'POST', body: id, headers: auth() })),
  checkIn: (id, admit) => guarded(() => request('/checkin/', { method: 'POST', body: { ...id, admit }, headers: auth() })),
  searchGuests: (q) => guarded(() => request('/checkin/search/', { method: 'POST', body: { q }, headers: auth() })),
  dashboard: () => guarded(() => request('/admin-api/dashboard/', { headers: auth() })),
  bookings: (params) => guarded(() => request(`/admin-api/bookings/?${new URLSearchParams(params)}`, { headers: auth() })),
  bookingAction: (ref, action, body = {}) => guarded(() => request(`/admin-api/bookings/${ref}/${action}/`, { method: 'POST', body, headers: auth() })).finally(() => window.dispatchEvent(new Event('grk-admin-changed'))),
  activity: (action = '') => guarded(() => request(`/admin-api/activity/${action ? `?action=${action}` : ''}`, { headers: auth() })),
  getEvent: () => guarded(() => request('/admin-api/event/', { headers: auth() })),
  saveEvent: (body) => guarded(() => request('/admin-api/event/', { method: 'PATCH', body, headers: auth() })).finally(() => window.dispatchEvent(new Event('grk-admin-changed'))),
  list: (res) => guarded(() => request(`/admin-api/content/${res}/`, { headers: auth() })),
  create: (res, body) => guarded(() => request(`/admin-api/content/${res}/`, { method: 'POST', body, headers: auth(), form: body instanceof FormData })),
  update: (res, id, body) => guarded(() => request(`/admin-api/content/${res}/${id}/`, { method: 'PATCH', body, headers: auth(), form: body instanceof FormData })),
  remove: (res, id) => guarded(() => request(`/admin-api/content/${res}/${id}/`, { method: 'DELETE', headers: auth() })),
  team: () => guarded(() => request('/admin-api/team/', { headers: auth() })),
  addUser: (body) => guarded(() => request('/admin-api/team/', { method: 'POST', body, headers: auth() })),
  updateUser: (id, body) => guarded(() => request(`/admin-api/team/${id}/`, { method: 'PATCH', body, headers: auth() })),
  customers: (q = '') => guarded(() => request(`/admin-api/customers/?q=${encodeURIComponent(q)}`, { headers: auth() })),
  resetGuestPassword: (id) => guarded(() => request(`/admin-api/customers/${id}/reset-password/`, { method: 'POST', headers: auth() })),
  counterInfo: () => guarded(() => request('/counter/info/', { headers: auth() })),
  counterSales: () => guarded(() => request('/counter/sales/', { headers: auth() })),
  sell: (body) => guarded(() => request('/counter/sell/', { method: 'POST', body, headers: auth() })),
  csv: async () => {
    const res = await request('/admin-api/bookings.csv', { headers: auth(), raw: true })
    const url = URL.createObjectURL(await res.blob())
    const a = Object.assign(document.createElement('a'), { href: url, download: 'bookings.csv' })
    a.click()
    URL.revokeObjectURL(url)
  },
  clearBookings: async () => {
    const res = await request('/admin-api/clear-bookings/', { method: 'POST', body: { confirm: 'DELETE ALL BOOKINGS' }, headers: auth(), raw: true })
    const url = URL.createObjectURL(await res.blob())
    const a = Object.assign(document.createElement('a'), { href: url, download: 'deleted-bookings-backup.csv' })
    a.click()
    URL.revokeObjectURL(url)
    return res.headers.get('X-Deleted')
  },
}

