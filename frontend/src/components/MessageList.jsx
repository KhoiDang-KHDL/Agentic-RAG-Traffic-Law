import { useEffect, useRef } from 'react'
import Message from './Message.jsx'

const EXAMPLES = [
  'Xe máy vượt đèn đỏ bị phạt bao nhiêu?',
  'Ô tô chạy quá tốc độ 25 km/h bị xử lý thế nào?',
  'Hồ sơ đổi giấy phép lái xe gồm những gì?',
]

export default function MessageList({ messages, onPickExample }) {
  const endRef = useRef(null)
  const last = messages[messages.length - 1]

  useEffect(() => {
    endRef.current?.scrollIntoView({ block: 'end' })
  }, [messages.length, last?.content?.length, last?.steps?.length])

  if (messages.length === 0) {
    return (
      <div className="messages empty">
        <h2>Bạn muốn hỏi gì về Luật Giao thông?</h2>
        <div className="examples">
          {EXAMPLES.map((q) => (
            <button key={q} className="example" onClick={() => onPickExample?.(q)} disabled={!onPickExample}>{q}</button>
          ))}
        </div>
      </div>
    )
  }

  return (
    <div className="messages" aria-live="polite">
      {messages.map((m) => <Message key={m.id} message={m} />)}
      <div ref={endRef} />
    </div>
  )
}
