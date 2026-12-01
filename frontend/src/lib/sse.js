export function createSSEParser() {
  let buffer = ''

  return function push(chunk) {
    buffer += chunk.replace(/\r\n/g, '\n')
    const events = []
    let end
    while ((end = buffer.indexOf('\n\n')) !== -1) {
      const block = buffer.slice(0, end)
      buffer = buffer.slice(end + 2)
      let event = 'message'
      const dataLines = []
      for (const line of block.split('\n')) {
        if (line.startsWith(':')) continue
        if (line.startsWith('event:')) event = line.slice(6).trim()
        else if (line.startsWith('data:')) dataLines.push(line.slice(5).replace(/^ /, ''))
      }
      if (dataLines.length) {
        let data = dataLines.join('\n')
        try { data = JSON.parse(data) } catch {  }
        events.push({ event, data })
      }
    }
    return events
  }
}
