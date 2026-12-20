import { useState } from 'react'
import { staffApi } from '../services/api'

export default function StaffLogin({ title, onDone }) {
  const [f, setF] = useState({ username: '', password: '' })
  const [err, setErr] = useState(null)
  const [busy, setBusy] = useState(false)
  async function submit(e) {
    e.preventDefault()
    setBusy(true); setErr(null)
    try { onDone(await staffApi.login(f.username, f.password)) } catch (x) { setErr(x.message) } finally { setBusy(false) }
  }
  return (
    <form onSubmit={submit} className="mx-auto mt-16 max-w-sm space-y-4 px-5 sm:mt-24">
      <h1 className="text-3xl text-white">{title}</h1>
      <input className="input" placeholder="Username" autoComplete="username" value={f.username} onChange={(e) => setF({ ...f, username: e.target.value })} />
      <input className="input" type="password" placeholder="Password" autoComplete="current-password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} />
      {err && <p role="alert" className="text-sm text-red-400">{err}</p>}
      <button className="btn btn-gold w-full" disabled={busy || !f.username || !f.password}>{busy ? 'Signing in…' : 'Sign in'}</button>
    </form>
  )
}
