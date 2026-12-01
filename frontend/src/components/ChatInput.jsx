import { useState } from 'react'

const MAX = 2000

export default function ChatInput({ streaming, onSend, onStop }) {
  const [text, setText] = useState('')
  const canSend = !streaming && text.trim().length > 0

  function submit(e) {
    e.preventDefault()
    if (!canSend) return
    onSend(text.trim())
    setText('')
  }

  return (
    <form className="input" onSubmit={submit}>
      <textarea
        rows={2}
        maxLength={MAX}
        placeholder="Nhập câu hỏi, ví dụ: Không đội mũ bảo hiểm bị phạt bao nhiêu?"
        value={text}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) submit(e)
        }}
      />
      {streaming
        ? <button type="button" className="secondary" onClick={onStop}>Dừng</button>
        : <button className="primary" disabled={!canSend}>Gửi</button>}
    </form>
  )
}
