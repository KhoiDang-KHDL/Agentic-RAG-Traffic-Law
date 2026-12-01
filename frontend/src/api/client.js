const BASE = '/api/v1'
const KEY = 'traffic-law-tokens'

export const tokens = {
  get() {
    try { return JSON.parse(localStorage.getItem(KEY)) } catch { return null }
  },
  set(t) { localStorage.setItem(KEY, JSON.stringify({ access: t.access_token, refresh: t.refresh_token })) },
  clear() { localStorage.removeItem(KEY) },
}

export class ApiError extends Error {
  constructor(status, message) { super(message); this.status = status }
}

let onLoggedOut = () => {}
export function setLoggedOutHandler(fn) { onLoggedOut = fn }

let refreshing = null
async function refreshTokens() {
  const current = tokens.get()
  if (!current?.refresh) return false
  refreshing ??= fetch(`${BASE}/auth/refresh`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ refresh_token: current.refresh }),
  })
    .then(async (r) => {
      if (!r.ok) return false
      tokens.set(await r.json())
      return true
    })
    .catch(() => false)
    .finally(() => { refreshing = null })
  return refreshing
}

async function errorMessage(res) {
  try {
    const body = await res.json()
    if (typeof body.detail === 'string') return body.detail
    if (Array.isArray(body.detail)) return body.detail.map((d) => d.msg).join('; ')
  } catch {  }
  return `Lỗi ${res.status}`
}

export async function apiFetch(path, { auth = true, retry = true, ...options } = {}) {
  const headers = new Headers(options.headers)
  if (options.body && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json')
  const t = tokens.get()
  if (auth && t?.access) headers.set('Authorization', `Bearer ${t.access}`)

  const res = await fetch(`${BASE}${path}`, { ...options, headers })
  if (res.status === 401 && auth && retry) {
    if (await refreshTokens()) return apiFetch(path, { auth, retry: false, ...options })
    tokens.clear()
    onLoggedOut()
  }
  if (!res.ok) throw new ApiError(res.status, await errorMessage(res))
  return res
}

export async function apiJson(path, options) {
  const res = await apiFetch(path, options)
  return res.status === 204 ? null : res.json()
}
