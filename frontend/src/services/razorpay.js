// Loads Razorpay's checkout script and opens it. The result is NEVER trusted as proof of payment:
// the caller must send the response to the backend, which verifies the signature.
let loading
function loadScript() {
  if (window.Razorpay) return Promise.resolve()
  loading ??= new Promise((resolve, reject) => {
    const s = document.createElement('script')
    s.src = 'https://checkout.razorpay.com/v1/checkout.js'
    s.onload = resolve
    s.onerror = () => reject(new Error('Could not load the payment window.'))
    document.body.appendChild(s)
  })
  return loading
}

export async function openCheckout({ keyId, orderId, amountPaise, name, prefill, description }) {
  await loadScript()
  return new Promise((resolve, reject) => {
    // A failed attempt does not end checkout: Razorpay lets the guest retry inside the same window, and a later
    // success calls `handler`. So only report the failure once the window is closed without paying.
    let failed = false
    const rzp = new window.Razorpay({
      key: keyId,
      order_id: orderId,
      amount: amountPaise,
      currency: 'INR',
      name,
      description,
      prefill,
      theme: { color: '#c9a45c' },
      handler: resolve,
      modal: { ondismiss: () => reject(new Error(failed ? 'Payment failed. You have not been charged for a ticket.' : 'dismissed')) },
    })
    rzp.on('payment.failed', () => { failed = true })
    rzp.open()
  })
}
