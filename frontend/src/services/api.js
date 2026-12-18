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

async function request(path, { method = 'GET', body, headers = {} } = {}) {
  let res
  try {
    res = await fetch(`${BASE}/api/v1${path}`, {
      method,
      headers: { 'Content-Type': 'application/json', ...headers },
      body: body ? JSON.stringify(body) : undefined,
    })
  } catch {
    throw new ApiError('Cannot reach the server. Check your connection and try again.', 'network', 0)
  }
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    const msg = data?.error?.message || 'Something went wrong. Please try again.'
    throw new ApiError(msg, data?.error?.code, res.status, data?.error ? undefined : data)
  }
  return data
}

export const api = {
  getEvent: () => request('/event/'),
  // The server calculates the real payable amount; anything shown client-side is only a preview.
  createBooking: (payload, idempotencyKey) =>
    request('/bookings/', { method: 'POST', body: payload, headers: { 'Idempotency-Key': idempotencyKey } }),
  verifyPayment: (reference, payload) =>
    request(`/bookings/${reference}/verify-payment/`, { method: 'POST', body: payload }),
  getBooking: (reference, token) => request(`/bookings/${reference}/?token=${encodeURIComponent(token)}`),
  qrUrl: (ticket) => ticket.qr_url,
}
