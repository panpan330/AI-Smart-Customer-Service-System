import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import SystemStatusView from '../views/SystemStatusView.vue'

function jsonResponse(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  } as unknown as Response
}

const LIVE_OK = { status: 'ok', service: 'backend', version: '0.2.0' }
const READY_OK = {
  status: 'ready',
  dependencies: {
    mysql: 'up',
    qdrant: 'up',
    llm_config: 'configured',
    embedding_config: 'configured',
  },
}

function stubFetch(overrides?: {
  live?: Response
  ready?: Response
}): ReturnType<typeof vi.fn> {
  const fetchMock = vi.fn(async (url: string) => {
    if (url.includes('/health/live')) {
      return overrides?.live ?? jsonResponse(LIVE_OK)
    }
    if (url.includes('/health/ready')) {
      return overrides?.ready ?? jsonResponse(READY_OK)
    }
    throw new Error(`unexpected url: ${url}`)
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

describe('SystemStatusView health page', () => {
  beforeEach(() => {
    vi.unstubAllGlobals()
  })

  it('renders all statuses when backend is healthy', async () => {
    const fetchMock = stubFetch()
    const wrapper = mount(SystemStatusView)
    await flushPromises()

    expect(fetchMock).toHaveBeenCalledTimes(2)
    const text = wrapper.text()
    expect(text).toContain('AI 智能客服')
    expect(text).toContain('0.2.0')
    expect(text).toContain('Backend')
    expect(text).toContain('MySQL')
    expect(text).toContain('Qdrant')
    expect(text).toContain('Qwen Config')
    expect(text).toContain('Embedding Config')
    expect(text).toContain('正常')
    expect(text).toContain('已配置')
    expect(wrapper.find('.error-banner').exists()).toBe(false)
  })

  it('renders dependency states when /health/ready returns 503 with a legal body', async () => {
    stubFetch({
      ready: jsonResponse(
        {
          status: 'not_ready',
          dependencies: {
            mysql: 'up',
            qdrant: 'down',
            llm_config: 'configured',
            embedding_config: 'not_configured',
          },
        },
        503,
      ),
    })
    const wrapper = mount(SystemStatusView)
    await flushPromises()

    const text = wrapper.text()
    expect(text).toContain('正常') // mysql up
    expect(text).toContain('异常') // qdrant down
    expect(text).toContain('已配置') // llm configured
    expect(text).toContain('未配置') // embedding not_configured
    expect(text).not.toContain('后端无法访问')
  })

  it('shows an understandable error instead of a blank page when backend is unreachable', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => {
        throw new TypeError('Failed to fetch')
      }),
    )
    const wrapper = mount(SystemStatusView)
    await flushPromises()

    expect(wrapper.find('.error-banner').exists()).toBe(true)
    expect(wrapper.text()).toContain('后端无法访问')
  })

  it('refetches both endpoints when the manual recheck button is clicked', async () => {
    const fetchMock = stubFetch()
    const wrapper = mount(SystemStatusView)
    await flushPromises()

    await wrapper.find('button.recheck').trigger('click')
    await flushPromises()

    expect(fetchMock).toHaveBeenCalledTimes(4)
  })

  it('aborts in-flight requests on unmount', async () => {
    const signals: AbortSignal[] = []
    vi.stubGlobal(
      'fetch',
      vi.fn(async (_url: string, init?: RequestInit) => {
        const signal = init?.signal
        if (!signal) {
          throw new Error('missing abort signal')
        }
        signals.push(signal)
        return new Promise<Response>((_resolve, reject) => {
          signal.addEventListener('abort', () => {
            reject(new DOMException('Aborted', 'AbortError'))
          })
        })
      }),
    )
    const wrapper = mount(SystemStatusView)
    await new Promise((resolve) => setTimeout(resolve, 0))
    expect(signals.length).toBeGreaterThan(0)

    wrapper.unmount()
    await flushPromises()

    expect(signals.every((signal) => signal.aborted)).toBe(true)
  })

  it('aborts the previous request when a new check replaces it and shows the fresh result', async () => {
    const signals: AbortSignal[] = []
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string, init?: RequestInit) => {
        const signal = init?.signal
        if (!signal) {
          throw new Error('missing abort signal')
        }
        signals.push(signal)
        if (signals.length === 1) {
          // 第一次请求挂起，直到被替换/取消
          return new Promise<Response>(() => {
            signal.addEventListener('abort', () => {
              /* 挂起请求仅通过 abort 结束 */
            })
          })
        }
        return url.includes('/health/ready')
          ? jsonResponse(READY_OK)
          : jsonResponse(LIVE_OK)
      }),
    )
    const wrapper = mount(SystemStatusView)
    await new Promise((resolve) => setTimeout(resolve, 0))

    await wrapper.find('button.recheck').trigger('click')
    await flushPromises()

    expect(signals[0].aborted).toBe(true) // 旧挂起请求被取消
    // 最新一轮请求未被取消
    expect(signals.slice(-2).every((signal) => !signal.aborted)).toBe(true)
    expect(wrapper.text()).toContain('正常') // 显示新结果
    expect(wrapper.text()).not.toContain('后端无法访问')
  })
})
