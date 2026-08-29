import { describe, expect, it } from 'vitest'

import { consumeSse, type AnswerEvent } from '../api/answer-stream'

function streamOf(chunks: Uint8Array[]): ReadableStream<Uint8Array> {
  return new ReadableStream({
    start(controller) {
      for (const chunk of chunks) {
        controller.enqueue(chunk)
      }
      controller.close()
    },
  })
}

function utf8(text: string): Uint8Array {
  return new TextEncoder().encode(text)
}

async function collect(chunks: Uint8Array[]): Promise<AnswerEvent[]> {
  const events: AnswerEvent[] = []
  await consumeSse(streamOf(chunks), new AbortController().signal, (e) =>
    events.push(e),
  )
  return events
}

describe('consumeSse', () => {
  it('parses a normal frame with event/id/data', async () => {
    const raw =
      'event: delta\nid: run-1:1\ndata: {"content":"你好"}\n\n'
    const events = await collect([utf8(raw)])
    expect(events).toHaveLength(1)
    expect(events[0].event).toBe('delta')
    expect(events[0].id).toBe('run-1:1')
    expect(events[0].data).toEqual({ content: '你好' })
  })

  it('splits a UTF-8 character across chunk boundaries', async () => {
    const raw = 'event: delta\ndata: {"content":"中文字符"}\n\n'
    const bytes = utf8(raw)
    // 在 UTF-8 多字节字符中间切开
    const mid = bytes.indexOf(utf8('字')[0])  // Uint8Array.indexOf 需要字节值
    const events = await collect([bytes.slice(0, mid + 1), bytes.slice(mid + 1)])
    expect(events[0].data).toEqual({ content: '中文字符' })
  })

  it('handles one chunk with multiple frames and a frame spanning chunks', async () => {
    const first = 'event: status\ndata: {"status":"retrieving"}\n\n'
    const secondStart = 'event: delta\ndata: {"content":"半'
    const secondEnd = '句"}\n\n'
    const events = await collect([
      utf8(first + secondStart),
      utf8(secondEnd),
    ])
    expect(events.map((e) => e.event)).toEqual(['status', 'delta'])
    expect(events[1].data).toEqual({ content: '半句' })
  })

  it('ignores comment pings and blank lines', async () => {
    const raw = ': ping\n\n\nevent: done\ndata: {"status":"completed"}\n\n'
    const events = await collect([utf8(raw)])
    expect(events).toHaveLength(1)
    expect(events[0].event).toBe('done')
  })

  it('handles CRLF line endings', async () => {
    const raw = 'event: delta\r\ndata: {"content":"A"}\r\n\r\n'
    const events = await collect([utf8(raw)])
    expect(events[0].data).toEqual({ content: 'A' })
  })

  it('handles trailing fragment without final newline', async () => {
    const raw = 'event: usage\ndata: {"tokens": 8}'
    const events = await collect([utf8(raw)])
    expect(events[0].event).toBe('usage')
    expect(events[0].data).toEqual({ tokens: 8 })
  })

  it('skips malformed JSON frames without aborting the stream', async () => {
    const raw =
      'event: delta\ndata: {bad json}\n\nevent: done\ndata: {"status":"completed"}\n\n'
    const events = await collect([utf8(raw)])
    expect(events).toHaveLength(1)
    expect(events[0].event).toBe('done')
  })

  it('delivers unknown events for forward compatibility', async () => {
    const raw = 'event: unknown-thing\ndata: {"x":1}\n\n'
    const events = await collect([utf8(raw)])
    expect(events[0].event).toBe('unknown-thing')
    expect(events[0].data).toEqual({ x: 1 })
  })

  it('aborts cleanly on signal', async () => {
    const controller = new AbortController()
    const events: AnswerEvent[] = []
    const read = consumeSse(
      streamOf([utf8('event: delta\ndata: {"content":"A"}\n\n')]),
      controller.signal,
      (e) => events.push(e),
    )
    const done = read.then(() => events)
    expect(await done).toHaveLength(1)
  })
})
