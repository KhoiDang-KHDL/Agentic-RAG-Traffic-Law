import { useEffect, useState } from 'react'
import { me, logout } from './api/auth.js'
import { setLoggedOutHandler, tokens } from './api/client.js'
import LoginPage from './pages/LoginPage.jsx'
import ChatPage from './pages/ChatPage.jsx'

export default function App() {
  const [user, setUser] = useState(undefined)

  useEffect(() => {
    setLoggedOutHandler(() => setUser(null))
    if (!tokens.get()) { setUser(null); return }
    me().then(setUser).catch(() => setUser(null))
  }, [])

  if (user === undefined) return <div className="center muted">Đang tải…</div>
  if (user === null) return <LoginPage onLoggedIn={() => me().then(setUser)} />
  return <ChatPage user={user} onLogout={() => { logout(); setUser(null) }} />
}
