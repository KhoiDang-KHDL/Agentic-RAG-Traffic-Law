import { apiFetch, apiJson } from './client.js'
import { createSSEParser } from '../lib/sse.js'

export const listSessions = () => apiJson('/sessions')
export const getSession = (id) => apiJson(`/sessions/${id}`)
export const renameSession = (id, title) => apiJson(`/sessions/${id}`, { method: 'PATCH', body: JSON.stringify({ title }) })
export const deleteSession = (id) => apiJson(`/sessions/${id}`, { method: 'DELETE' })

export async function streamChat({ query, sessionId, onEvent, signal }) {
  const res = await apiFetch('/chat/stream', {
    method: 'POST',
    body: JSON.stringify({ query, session_id: sessionId ?? null }),
    signal,
  })
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader()
  const push = createSSEParser()
  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    for (const ev of push(value)) onEvent(ev)
  }
}
