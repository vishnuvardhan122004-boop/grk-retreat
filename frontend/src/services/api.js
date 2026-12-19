// All backend communication lives here. UI components never call fetch directly.
const BASE = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/$/, '')

export class ApiError extends Error {
  constructor(message, code, status, fields) {
    super(message)
    this.code = code
    this.status = status
    this.fields = fields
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
    throw new ApiError(fieldMsg || msg, data?.error?.code, res.status, data?.error ? undefined : data)
  }
  return data
}

// ---- Guest account (Google sign-in + SMS-verified phone) ----
const CUST = 'grk_customer'
export const customerSession = {
  get: () => { try { return JSON.parse(localStorage.getItem(CUST)) } catch { return null } },
  set: (v) => { localStorage.setItem(CUST, JSON.stringify(v)); window.dispatchEvent(new Event('grk-customer')) },
  clear: () => { localStorage.removeItem(CUST); window.dispatchEvent(new Event('grk-customer')) },
}
const customerAuth = () => (customerSession.get()?.session ? { Authorization: `Bearer ${customerSession.get().session}` } : {})
const asCustomer = async (fn) => {
  try { return await fn() } catch (e) { if (e.status === 401) customerSession.clear(); throw e }
}

export const accountApi = {
  config: () => request('/auth/config/'),
  google: async (credential) => {
    const r = await request('/auth/google/', { method: 'POST', body: { credential } })
    customerSession.set(r)
    return r
  },
  me: () => asCustomer(() => request('/auth/me/', { headers: customerAuth() })),
  setPhone: async (phone) => {
    const customer = await asCustomer(() => request('/auth/me/', { method: 'PATCH', body: { phone }, headers: customerAuth() }))
    customerSession.set({ ...customerSession.get(), customer })
    return customer
  },
  sendCode: (phone) => asCustomer(() => request('/auth/phone/send/', { method: 'POST', body: { phone }, headers: customerAuth() })),
  verifyCode: async (phone, code) => {
    const customer = await asCustomer(() => request('/auth/phone/verify/', { method: 'POST', body: { phone, code }, headers: customerAuth() }))
    customerSession.set({ ...customerSession.get(), customer })
    return customer
  },
  bookings: () => asCustomer(() => request('/me/bookings/', { headers: customerAuth() })),
}

export const api = {
  getEvent: () => request('/event/'),
  // The server calculates the real payable amount; anything shown client-side is only a preview.
  createBooking: (payload, idempotencyKey) =>
    request('/bookings/', { method: 'POST', body: payload, headers: { 'Idempotency-Key': idempotencyKey, ...customerAuth() } }),
  verifyPayment: (reference, payload) =>
    request(`/bookings/${reference}/verify-payment/`, { method: 'POST', body: payload }),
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
  lookup: (code) => guarded(() => request('/checkin/lookup/', { method: 'POST', body: { code }, headers: auth() })),
  checkIn: (code, admit) => guarded(() => request('/checkin/', { method: 'POST', body: { code, admit }, headers: auth() })),
  dashboard: () => guarded(() => request('/admin-api/dashboard/', { headers: auth() })),
  bookings: (params) => guarded(() => request(`/admin-api/bookings/?${new URLSearchParams(params)}`, { headers: auth() })),
  bookingAction: (ref, action, body = {}) => guarded(() => request(`/admin-api/bookings/${ref}/${action}/`, { method: 'POST', body, headers: auth() })),
  activity: (action = '') => guarded(() => request(`/admin-api/activity/${action ? `?action=${action}` : ''}`, { headers: auth() })),
  getEvent: () => guarded(() => request('/admin-api/event/', { headers: auth() })),
  saveEvent: (body) => guarded(() => request('/admin-api/event/', { method: 'PATCH', body, headers: auth() })),
  list: (res) => guarded(() => request(`/admin-api/content/${res}/`, { headers: auth() })),
  create: (res, body) => guarded(() => request(`/admin-api/content/${res}/`, { method: 'POST', body, headers: auth(), form: body instanceof FormData })),
  update: (res, id, body) => guarded(() => request(`/admin-api/content/${res}/${id}/`, { method: 'PATCH', body, headers: auth(), form: body instanceof FormData })),
  remove: (res, id) => guarded(() => request(`/admin-api/content/${res}/${id}/`, { method: 'DELETE', headers: auth() })),
  team: () => guarded(() => request('/admin-api/team/', { headers: auth() })),
  addUser: (body) => guarded(() => request('/admin-api/team/', { method: 'POST', body, headers: auth() })),
  updateUser: (id, body) => guarded(() => request(`/admin-api/team/${id}/`, { method: 'PATCH', body, headers: auth() })),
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
}

// Bookings remembered on this device so customers can reopen their tickets later.
const MINE = 'grk_my_bookings'
export const myBookings = {
  all: () => { try { return JSON.parse(localStorage.getItem(MINE)) || [] } catch { return [] } },
  add: (reference, token) => {
    const rest = myBookings.all().filter((b) => b.reference !== reference)
    localStorage.setItem(MINE, JSON.stringify([{ reference, token }, ...rest].slice(0, 20)))
  },
}
