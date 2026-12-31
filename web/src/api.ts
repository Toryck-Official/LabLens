import { EventSourceParserStream } from 'eventsource-parser/stream'

export type Session = { id: string; title: string }
export type Workspace = { model: string; provider: string; sessions: Session[]; files: string[] }
export type Stats = {
  successful_tasks: number; total_tasks: number; success_rate: number
  total_tokens: number; avg_tokens: number; avg_latency: number
}
export type Trace = {
  event: 'llm_started' | 'llm' | 'tool_started' | 'tool' | 'blocked' | 'step_limit' | 'llm_error'
  step: number; final_only?: boolean; call_id?: string; name?: string; arguments?: string
  duration_ms?: number; step_tokens?: number | null; run_tokens?: number | null
  prompt_tokens?: number | null; completion_tokens?: number | null
  masked_tools?: number; masked_chars?: number
  history_turns?: number; kept_turns?: number; dropped_messages?: number
  message_count?: number; available_tools?: string[]; count?: number
  success?: boolean; result?: unknown; error_type?: string
}
export type Turn = {
  id: number; question: string; answer: string; events: Trace[]
  model: string | null; state?: 'running' | 'stopped' | 'failed'; error?: string
}
type Update = Trace | {event:'started'} | {event:'delta'; text:string} |
  {event:'result'; id:number; answer:string} | {event:'stopped'} | {event:'failed'}

async function request(path: string, method: string, body?: object, signal?: AbortSignal) {
  const response = await fetch('/api/' + path, {
    signal: signal ?? AbortSignal.timeout(path.endsWith('/stop') ? 4000 : 12000),
    method, headers: {'X-LabLens':'1', 'Content-Type':'application/json'},
    body: JSON.stringify(body),
  })
  if (!response.ok) {
    const error = await response.json()
    throw new Error(typeof error.detail === 'string' ? error.detail : '请求失败，请检查输入内容')
  }
  return response
}

export async function api<T>(path: string, method = 'GET', body?: object): Promise<T> {
  return (await request(path, method, body)).json()
}

export async function* run(id: string, message: string, file: string | null, allowRecords = false, signal?: AbortSignal): AsyncGenerator<Update> {
  const timeout = AbortSignal.timeout(190000)
  const response = await request('sessions/' + id + '/run', 'POST', {message, file, allow_records: allowRecords},
    signal ? AbortSignal.any([signal, timeout]) : timeout)
  if (!response.body) throw new Error('服务没有返回可读取的数据')
  const reader = response.body.pipeThrough(new TextDecoderStream())
    .pipeThrough(new EventSourceParserStream({onError: 'terminate'})).getReader()
  try {
    while (true) {
      const {done, value} = await reader.read()
      if (done) throw new Error('连接中断，请重新打开会话核实结果')
      const item: Update = JSON.parse(value.data)
      yield item
      if (['result','failed','stopped'].includes(item.event)) return
    }
  } finally {
    await reader.cancel()
  }
}
