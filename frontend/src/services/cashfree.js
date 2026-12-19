// Opens Cashfree's hosted checkout in this tab. Payment is confirmed only by our backend asking Cashfree.
let loading
function loadScript() {
  if (window.Cashfree) return Promise.resolve()
  loading ??= new Promise((resolve, reject) => {
    const s = document.createElement('script')
    s.src = 'https://sdk.cashfree.com/js/v3/cashfree.js'
    s.onload = resolve
    s.onerror = () => reject(new Error('Could not load the payment page.'))
    document.body.appendChild(s)
  })
  return loading
}

export async function openCashfree(paymentSessionId, mode) {
  await loadScript()
  const cashfree = window.Cashfree({ mode: mode === 'production' ? 'production' : 'sandbox' })
  await cashfree.checkout({ paymentSessionId, redirectTarget: '_self' })
}
