/** 撤回复核联动接口封装：链路核对、分流研判与联动动作。 */
import { request } from './client'

export type LinkageOutcome = {
  ok: boolean
  message: string
  [key: string]: unknown
}

async function parse<T>(response: Response): Promise<T> {
  const text = await response.text()
  const data = text ? (JSON.parse(text) as T) : ({} as T)
  if (!response.ok) {
    const detail =
      (data as { detail?: string })?.detail ?? `接口返回 ${response.status}，联动未完成`
    throw new Error(detail)
  }
  return data
}

export function linkageGet<T>(path: string): Promise<T> {
  return request(`/api/linkage${path}`).then(parse<T>)
}

export function linkagePost<T = LinkageOutcome>(path: string, body?: unknown): Promise<T> {
  return request(`/api/linkage${path}`, {
    method: 'POST',
    body: JSON.stringify(body ?? {}),
  }).then(parse<T>)
}
