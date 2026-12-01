import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

const mdComponents = { a: (props) => <a {...props} target="_blank" rel="noreferrer" /> }

function Sources({ sources }) {
  const unique = [...new Map(sources.map((s) => [s.url ?? s.citation, s])).values()]
  if (unique.length === 0) return null
  return (
    <details className="sources">
      <summary>Nguồn tham khảo ({unique.length})</summary>
      <ul>
        {unique.map((s) => (
          <li key={s.url ?? s.citation}>
            {s.origin === 'web'
              ? <><span className="tag web">web</span> <a href={s.url} target="_blank" rel="noreferrer">{s.citation}</a></>
              : <><span className="tag">luật</span> {s.citation}</>}
          </li>
        ))}
      </ul>
    </details>
  )
}

export default function Message({ message: m }) {
  if (m.role === 'user') return <div className="msg user"><p>{m.content}</p></div>

  const meta = m.meta ?? {}
  return (
    <div className="msg assistant">
      {m.pending && !m.content && (
        <ul className="steps">
          {(m.steps.length ? m.steps : ['Đang tiếp nhận câu hỏi']).map((s, i) => <li key={i}>{s}</li>)}
          <li className="typing" aria-label="Đang xử lý"><span /><span /><span /></li>
        </ul>
      )}
      {m.content && (
        <div className="markdown"><Markdown remarkPlugins={[remarkGfm]} components={mdComponents}>{m.content}</Markdown></div>
      )}
      {m.error && <p className="error" role="alert">{m.error}</p>}
      {!m.pending && meta.sources && <Sources sources={meta.sources} />}
      {meta.elapsed_seconds != null && <p className="muted small">Trả lời trong {meta.elapsed_seconds.toFixed(1)} giây</p>}
    </div>
  )
}
