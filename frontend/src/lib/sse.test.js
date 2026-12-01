import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createSSEParser } from './sse.js'

test('1 mảnh chứa nhiều sự kiện + ping', () => {
  const push = createSSEParser()
  const events = push('event: session\ndata: {"session_id":"abc"}\n\n: ping\n\nevent: token\ndata: {"text":"Chào"}\n\n')
  assert.deepEqual(events, [
    { event: 'session', data: { session_id: 'abc' } },
    { event: 'token', data: { text: 'Chào' } },
  ])
})

test('sự kiện bị cắt đôi giữa 2 mảnh (kể cả giữa chữ có dấu)', () => {
  const push = createSSEParser()
  assert.deepEqual(push('event: token\ndata: {"text":"Phạt'), [])
  assert.deepEqual(push(' tiền"}\n'), [])
  assert.deepEqual(push('\nevent: done\ndata: {}\n\n'), [
    { event: 'token', data: { text: 'Phạt tiền' } },
    { event: 'done', data: {} },
  ])
})

test('xuống dòng kiểu Windows \\r\\n và data không phải JSON', () => {
  const push = createSSEParser()
  assert.deepEqual(push('event: x\r\ndata: hello\r\n\r\n'), [{ event: 'x', data: 'hello' }])
})
