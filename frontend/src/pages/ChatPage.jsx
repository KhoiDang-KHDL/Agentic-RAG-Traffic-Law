import { useEffect, useRef, useState } from 'react'
import { deleteSession, getSession, listSessions, renameSession, streamChat } from '../api/chat.js'
import Sidebar from '../components/Sidebar.jsx'
import MessageList from '../components/MessageList.jsx'
import ChatInput from '../components/ChatInput.jsx'

export default function ChatPage({ user, onLogout }) {
  const [sessions, setSessions] = useState([])
  const [activeId, setActiveId] = useState(null)
  const [messages, setMessages] = useState([])
  const [streaming, setStreaming] = useState(false)
  const [notice, setNotice] = useState('')
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const abortRef = useRef(null)

  const refreshSessions = () => listSessions().then(setSessions).catch((e) => setNotice(e.message))
  useEffect(() => { refreshSessions() }, [])

  async function openSession(id) {
    if (streaming) return
    setSidebarOpen(false)
    setActiveId(id)
    setMessages([])
    try {
      setMessages((await getSession(id)).messages)
    } catch (e) {
      setNotice(e.message)
    }
  }

  function newChat() {
    if (streaming) return
    setActiveId(null)
    setMessages([])
    setSidebarOpen(false)
  }

  async function removeSession(id) {
    if (!window.confirm('Xóa cuộc trò chuyện này? Không khôi phục được.')) return
    try {
      await deleteSession(id)
      if (id === activeId) newChat()
      refreshSessions()
    } catch (e) { setNotice(e.message) }
  }

  async function rename(id, oldTitle) {
    const title = window.prompt('Tên mới cho cuộc trò chuyện:', oldTitle)?.trim()
    if (!title || title === oldTitle) return
    try { await renameSession(id, title); refreshSessions() } catch (e) { setNotice(e.message) }
  }

  const updateLast = (fn) => setMessages((list) => [...list.slice(0, -1), fn(list[list.length - 1])])

  async function send(query) {
    setNotice('')
    setStreaming(true)
    const now = new Date().toISOString()
    setMessages((list) => [
      ...list,
      { id: `tmp-user-${now}`, role: 'user', content: query, created_at: now },
      { id: `tmp-bot-${now}`, role: 'assistant', content: '', steps: [], pending: true },
    ])
    const controller = new AbortController()
    abortRef.current = controller

    try {
      await streamChat({
        query,
        sessionId: activeId,
        signal: controller.signal,
        onEvent: ({ event, data }) => {
          if (event === 'session') {
            if (data.session_id !== activeId) refreshSessions()
            setActiveId(data.session_id)
          }
          else if (event === 'step') updateLast((m) => ({ ...m, steps: [...m.steps, data.label] }))
          else if (event === 'token') updateLast((m) => ({ ...m, content: m.content + data.text }))
          else if (event === 'replace') updateLast((m) => ({ ...m, content: data.text }))
          else if (event === 'error') updateLast((m) => ({ ...m, pending: false, error: data.message }))
          else if (event === 'done') updateLast((m) => ({ ...data.assistant_message, steps: m.steps }))
        },
      })
    } catch (e) {
      const message = e.name === 'AbortError' ? 'Đã dừng. Câu trả lời dở dang không được lưu.' : e.message
      updateLast((m) => ({ ...m, pending: false, error: message }))
    } finally {
      updateLast((m) => (m.pending ? { ...m, pending: false, error: m.error ?? 'Kết nối bị ngắt giữa chừng.' } : m))
      setStreaming(false)
      abortRef.current = null
      refreshSessions()
    }
  }

  return (
    <div className={`layout ${sidebarOpen ? 'sidebar-open' : ''}`}>
      <Sidebar sessions={sessions} activeId={activeId} user={user} disabled={streaming}
               onSelect={openSession} onNew={newChat} onDelete={removeSession} onRename={rename}
               onLogout={onLogout} onClose={() => setSidebarOpen(false)} />
      <main className="chat">
        <header className="chat-header">
          <button className="icon only-mobile" onClick={() => setSidebarOpen(true)} aria-label="Mở danh sách">☰</button>
          <span>{sessions.find((s) => s.id === activeId)?.title ?? 'Cuộc trò chuyện mới'}</span>
        </header>
        {notice && <p className="error banner" role="alert">{notice}</p>}
        <MessageList messages={messages} onPickExample={streaming ? undefined : send} />
        <ChatInput streaming={streaming} onSend={send} onStop={() => abortRef.current?.abort()} />
      </main>
    </div>
  )
}
