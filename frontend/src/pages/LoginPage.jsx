import { useState } from 'react'
import { login, register } from '../api/auth.js'

export default function LoginPage({ onLoggedIn }) {
  const [mode, setMode] = useState('login')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const isRegister = mode === 'register'

  async function submit(e) {
    e.preventDefault()
    setError('')
    setBusy(true)
    try {
      await (isRegister ? register : login)(email.trim(), password)
      await onLoggedIn()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="center">
      <form className="card login" onSubmit={submit}>
        <h1>Trợ lý Luật Giao thông</h1>
        <p className="muted">Tra cứu mức phạt, phân tích tình huống, thủ tục giấy phép lái xe – đăng ký – đăng kiểm.</p>

        <label>Email
          <input type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
        </label>
        <label>Mật khẩu
          <input type="password" required minLength={isRegister ? 8 : undefined}
                 autoComplete={isRegister ? 'new-password' : 'current-password'}
                 value={password} onChange={(e) => setPassword(e.target.value)} />
        </label>
        {isRegister && <p className="hint">Ít nhất 8 ký tự.</p>}
        {error && <p className="error" role="alert">{error}</p>}

        <button className="primary" disabled={busy}>
          {busy ? 'Đang xử lý…' : isRegister ? 'Đăng ký' : 'Đăng nhập'}
        </button>
        <button type="button" className="link" onClick={() => { setMode(isRegister ? 'login' : 'register'); setError('') }}>
          {isRegister ? 'Đã có tài khoản? Đăng nhập' : 'Chưa có tài khoản? Đăng ký'}
        </button>
      </form>
    </div>
  )
}
