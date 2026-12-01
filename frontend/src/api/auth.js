import { apiJson, tokens } from './client.js'

export async function login(email, password) {
  const t = await apiJson('/auth/login', { method: 'POST', auth: false, body: JSON.stringify({ email, password }) })
  tokens.set(t)
}

export async function register(email, password) {
  await apiJson('/auth/register', { method: 'POST', auth: false, body: JSON.stringify({ email, password }) })
  await login(email, password)
}

export const me = () => apiJson('/auth/me')

export function logout() {
  tokens.clear()
}
