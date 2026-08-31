import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import MessageContent from '../components/chat/MessageContent.vue'

describe('MessageContent safe markdown rendering', () => {
  it('renders bold, italic and paragraphs', () => {
    const wrapper = mount(MessageContent, {
      props: { content: '保修期为 **24 个月**，人为损坏 *不在* 范围。' },
    })
    expect(wrapper.find('strong').text()).toBe('24 个月')
    expect(wrapper.find('em').text()).toBe('不在')
    expect(wrapper.findAll('p').length).toBeGreaterThan(0)
  })

  it('renders unordered and ordered lists', () => {
    const wrapper = mount(MessageContent, {
      props: { content: '流程如下：\n\n- 提交申请\n- 审核确认\n\n1. 第一步\n2. 第二步' },
    })
    expect(wrapper.findAll('ul li')).toHaveLength(2)
    expect(wrapper.findAll('ol li')).toHaveLength(2)
    expect(wrapper.text()).toContain('提交申请')
    expect(wrapper.text()).toContain('第二步')
  })

  it('escapes raw html so script tags never enter the DOM as elements', () => {
    const wrapper = mount(MessageContent, {
      props: { content: '正常文字\n\n<script>window.__pwned = true</script>' },
    })
    expect(wrapper.find('script').exists()).toBe(false)
    expect((wrapper.element as HTMLElement).innerHTML).not.toContain('<script>')
    expect(wrapper.text()).toContain('window.__pwned = true')
  })

  it('does not render event handler attributes into the DOM', () => {
    const wrapper = mount(MessageContent, {
      props: { content: '<img src=x onerror="alert(1)">' },
    })
    // 原始 HTML 被转义为纯文本展示：不存在 img 元素，也没有任何节点携带 onerror 属性
    expect(wrapper.find('img').exists()).toBe(false)
    expect(wrapper.find('[onerror]').exists()).toBe(false)
    expect(wrapper.text()).toContain('alert(1)')
  })

  it('never emits javascript: link hrefs', () => {
    const wrapper = mount(MessageContent, {
      props: {
        content: '[点我](javascript:alert(1)) 以及 <a href="javascript:alert(1)">裸链接</a>',
      },
    })
    // 危险协议的 markdown 链接不生成锚点；裸 HTML 链接被整体转义为纯文本
    const anchors = wrapper.findAll('a')
    for (const anchor of anchors) {
      expect(anchor.attributes('href') ?? '').not.toContain('javascript:')
    }
    expect(anchors.length).toBe(0)
    expect(wrapper.text()).toContain('裸链接')
  })

  it('keeps safe links and inline code', () => {
    const wrapper = mount(MessageContent, {
      props: { content: '参考 [帮助中心](https://example.com/help)，代码 `OrderService`。' },
    })
    const link = wrapper.find('a')
    expect(link.exists()).toBe(true)
    expect(link.attributes('href')).toBe('https://example.com/help')
    expect(wrapper.find('code').text()).toBe('OrderService')
  })

  it('converts inline pseudo-list bold titles into ul/li', () => {
    const wrapper = mount(MessageContent, {
      props: {
        content: '办理指南。* **提交申请：** 在线填写表单；* **审核确认：** 1-2 个工作日。',
      },
    })
    expect(wrapper.findAll('ul li')).toHaveLength(2)
    expect(wrapper.text()).toContain('提交申请')
    expect(wrapper.text()).toContain('审核确认')
  })

  it('leaves no stray asterisks for pseudo-list items', () => {
    const wrapper = mount(MessageContent, {
      props: {
        content: '注意事项。* **时效：** 3 个工作日；* **渠道：** 在线客服',
      },
    })
    expect(wrapper.text()).not.toContain('*')
  })

  it('does not touch ordinary italic, code or asterisk text', () => {
    const wrapper = mount(MessageContent, {
      props: { content: '*强调文本* 与 `a * b` 以及 3 * 4 的结果。' },
    })
    expect(wrapper.find('ul').exists()).toBe(false)
    expect(wrapper.find('em').text()).toBe('强调文本')
    expect(wrapper.text()).toContain('3 * 4')
    expect(wrapper.text()).toContain('a * b')
  })

  it('keeps fenced code blocks untouched', () => {
    const wrapper = mount(MessageContent, {
      props: { content: '示例：\n\n```\n说明。* **不是列表：** 内容\n```' },
    })
    expect(wrapper.find('ul').exists()).toBe(false)
    expect(wrapper.find('code').text()).toContain('* **不是列表：**')
  })

  it('degrades markdown images to plain alt text and never loads external images', () => {
    const wrapper = mount(MessageContent, {
      props: { content: '凭证示例 ![说明](https://example.com/x.png) 结束' },
    })
    expect(wrapper.find('img').exists()).toBe(false)
    // 图片 URL 不进入 DOM，仅保留 alt 文本
    expect((wrapper.element as HTMLElement).innerHTML).not.toContain('example.com/x.png')
    expect(wrapper.text()).toContain('说明')
  })
})
