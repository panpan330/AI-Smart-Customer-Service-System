import MarkdownIt from 'markdown-it'

// 安全渲染配置（全站唯一实例，所有消息共享）：html:false 使原始 HTML
// （script/事件属性）全部转义为纯文本；linkify 关闭自动链接；
// validateLink 默认拒绝 javascript:/vbscript:/data: 等危险协议。
const md = new MarkdownIt({
  html: false,
  linkify: false,
  breaks: true,
  typographer: false,
})

// 禁止 Markdown 图片产生外部请求：图片 token 统一降级为纯 alt 文本，
// 不生成 <img>，避免知识文档或模型内容触发外部跟踪请求。
md.renderer.rules.image = (tokens, idx, options, env, self) => {
  const alt = self.renderInlineAsText(tokens[idx].children ?? [], options, env)
  return md.utils.escapeHtml(alt)
}

// 最小规范化：仅把“段落开头或中文句号/分号后出现的 '* **短标题：**'”这一种伪列表
// 模式转换为合法的新行 Markdown 列表项（- **短标题：**），使 markdown-it 生成 ul/li。
// 不处理普通斜体、数学乘号、不带粗体短标题的星号文本；围栏代码块内容原样保留。
function normalizeAssistantMarkdown(raw: string): string {
  const parts = raw.split(/(```[\s\S]*?(?:```|$))/g)
  const pseudoList = /(^|[。；])\s*\*(?!\*)\s*(\*\*[^*\n]+?\*\*)/g
  return parts
    .map((part, index) =>
      index % 2 === 1
        ? part
        : part.replace(pseudoList, (_match, prefix: string, boldTitle: string) =>
            prefix === '' ? `- ${boldTitle}` : `${prefix}\n- ${boldTitle}`,
          ),
    )
    .join('')
}

/** 助手回答的安全 Markdown 渲染入口（规范化 + 单例 MarkdownIt）。 */
export function renderAssistantMarkdown(content: string): string {
  return md.render(normalizeAssistantMarkdown(content ?? ''))
}
