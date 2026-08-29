import type { LiveHealth, ReadyHealth } from '../types'

export const API_BASE_URL: string =
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/+$/, '') ??
  'http://127.0.0.1:8000'

type FetchLike = (input: string, init?: RequestInit) => Promise<Response>

export async function fetchLive(
  fetchImpl: FetchLike = fetch,
  signal?: AbortSignal,
): Promise<LiveHealth> {
  const res = await fetchImpl(`${API_BASE_URL}/health/live`, { signal })
  if (!res.ok) {
    throw new Error(`HTTP ${res.status}`)
  }
  return (await res.json()) as LiveHealth
}

export async function fetchReady(
  fetchImpl: FetchLike = fetch,
  signal?: AbortSignal,
): Promise<ReadyHealth> {
  const res = await fetchImpl(`${API_BASE_URL}/health/ready`, { signal })
  // 503 仍携带合法的 ReadyResponse，必须解析并展示各项状态，不能误判为网络断开
  if (!res.ok && res.status !== 503) {
    throw new Error(`HTTP ${res.status}`)
  }
  return (await res.json()) as ReadyHealth
}
