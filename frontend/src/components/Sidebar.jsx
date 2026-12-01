import { formatTime } from '../lib/time.js'

export default function Sidebar({ sessions, activeId, user, disabled, onSelect, onNew, onDelete, onRename, onLogout, onClose }) {
  return (
    <>
      <div className="backdrop only-mobile" onClick={onClose} />
      <aside className="sidebar">
        <button className="primary" onClick={onNew} disabled={disabled}>+ Cuộc trò chuyện mới</button>
        <nav className="session-list" aria-label="Các cuộc trò chuyện">
          {sessions.length === 0 && <p className="muted small">Chưa có cuộc trò chuyện nào.</p>}
          {sessions.map((s) => (
            <div key={s.id} className={`session ${s.id === activeId ? 'active' : ''}`}>
              <button className="session-title" onClick={() => onSelect(s.id)} disabled={disabled} title={s.title}>
                <span>{s.title}</span>
                <small className="muted">{formatTime(s.updated_at)}</small>
              </button>
              <button className="icon" onClick={() => onRename(s.id, s.title)} disabled={disabled} aria-label="Đổi tên">✎</button>
              <button className="icon" onClick={() => onDelete(s.id)} disabled={disabled} aria-label="Xóa">🗑</button>
            </div>
          ))}
        </nav>
        <div className="account">
          <span className="small" title={user.email}>{user.email}</span>
          <button className="link" onClick={onLogout}>Đăng xuất</button>
        </div>
      </aside>
    </>
  )
}
