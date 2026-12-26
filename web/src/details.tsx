import { useEffect, useState } from 'react'
import { Activity, Check, ChevronRight, CircleAlert, Copy, Cpu, FileChartColumn, Wrench, X } from 'lucide-react'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { api, type Stats, type Trace, type Turn } from './api'

export function Logo({large = false}: {large?: boolean}) {
  if (!large) return <img width="26" height="26" alt="" src="/lens.svg" />
  return <svg className="lens" viewBox="-60 -48 120 96" fill="none" aria-hidden="true">
    {Array.from({length: 21}, (_, i) =>
      <ellipse key={i} cx={(i-10)*1.55} cy="0" rx="20" ry="37"
        transform={'rotate(' + (i * 4 - 5) + ')'} stroke="currentColor" strokeWidth="1.05" />)}
  </svg>
}

const number = new Intl.NumberFormat('zh-CN', {maximumFractionDigits: 2})
function tokens(count: number | null | undefined) {
  return count == null ? '用量未知' : number.format(count) + ' Token'
}

function duration(item: Trace) {
  if (item.duration_ms == null) return ''
  return item.duration_ms < 1000 ? Math.round(item.duration_ms) + ' ms' :
    number.format(item.duration_ms / 1000) + ' s'
}

export function Preview({file, provider, select}: {
  file: string; provider: string; select: () => void
}) {
  const [stats, setStats] = useState<Stats>()
  const [error, setError] = useState('')
  useEffect(() => {
    let live = true
    api<Stats>('preview?file=' + encodeURIComponent(file))
      .then(data => { if (live) setStats(data) })
      .catch(e => { if (live) setError(e.message) })
    return () => { live = false }
  }, [file])
  return <>
    <p className="fileName"><FileChartColumn />{file}</p>
    {error ? <p role="alert">{error}</p> : !stats ? <p>正在读取本地数据…</p> : <>
      <dl className="stats">
        <dt>成功任务</dt><dd>{stats.successful_tasks} / {stats.total_tasks}</dd>
        <dt>成功率</dt><dd>{number.format(stats.success_rate * 100)}%</dd>
        <dt>实验总用量</dt><dd>{tokens(stats.total_tokens)}</dd>
        <dt>平均用量</dt><dd>{tokens(stats.avg_tokens)}</dd>
        <dt>平均耗时</dt><dd>{number.format(stats.avg_latency)} s</dd>
      </dl>
      <p className="info">预览在本机完成。选择文件并发送消息后，{provider} 将收到文件名和汇总指标。这些信息也会保留在本次会话的上下文中。</p>
      <button className="primary w-full" onClick={select}>在对话中使用此实验</button>
    </>}
  </>
}

function progress(t: Turn) {
  const last = t.events.at(-1)
  if (!last) return '正在连接…'
  if (last.event === 'tool_started') return '正在调用工具…'
  if (last.event === 'tool') return '正在整理结果…'
  return '正在生成回复…'
}

function CopyButton({text}: {text: string}) {
  const [status, setStatus] = useState('')
  useEffect(() => {
    if (status) {
      const timeout = setTimeout(() => setStatus(''), 1800)
      return () => clearTimeout(timeout)
    }
  }, [status])
  return <button title="复制回复" aria-label="复制回复" onClick={() =>
    navigator.clipboard.writeText(text).then(() => setStatus('已复制'), () => setStatus('复制失败'))}>
    {status === '已复制' ? <Check/> : <Copy/>}<span role="status">{status}</span>
  </button>
}

export function Exchange({turn, inspect}: {turn: Turn; inspect: (call?: string) => void}) {
  const last = turn.events.findLast(e => e.event === 'llm')
  return <article>
    <div className="userMessage">{turn.question}</div>
    <div className="byline"><Logo/>LabLens</div>
    {turn.events.filter(e => e.event === 'tool_started').map(e => {
      const end = turn.events.find(x => x.event === 'tool' && x.call_id === e.call_id)
      return <button key={e.call_id} className="tool" onClick={() => inspect(e.call_id)}>
        <Wrench/><span className="truncate">{e.name}</span>
        <small>{end ? (end.success ? '已完成' : '调用失败') : turn.state === 'running' ? '执行中' : '已中断'}</small>
        <ChevronRight/>
      </button>
    })}
    {turn.answer ? <div className="markdown"><Markdown remarkPlugins={[remarkGfm]} skipHtml
      components={{
        img: () => null,
        a: props => <a {...props} target="_blank" rel="noreferrer"/>,
        table: props => <div className="scrollTable"><table {...props}/></div>,
      }}>{turn.answer}</Markdown></div> :
      turn.state === 'running' && <p role="status" className="info">{progress(turn)}</p>}
    {turn.state === 'failed' && <p role="alert"><CircleAlert/>{turn.error}</p>}
    {turn.state === 'stopped' && <p className="info">已停止生成，本轮未保存。</p>}
    <div className="actions">
      {turn.answer && <CopyButton text={turn.answer}/>}
      {turn.events.length > 0 && <button onClick={() => inspect()} aria-label="查看本轮执行详情">
        <Activity/>{last ? tokens(last.run_tokens) : '执行详情'}
      </button>}
    </div>
  </article>
}

export function Inspector({turn, close, selected}: {
  turn?: Turn; close: () => void; selected?: string
}) {
  const items = turn?.events ?? []
  const models = items.filter(e => e.event === 'llm')
  const steps = items.filter(e => ['llm_started', 'tool_started', 'blocked'].includes(e.event))
  return <section className="inspector">
    <div className="panelTop"><h2>执行详情</h2><button aria-label="关闭执行详情" onClick={close}><X/></button></div>
    {!turn ? <p className="info">发送消息后，这里会显示模型和工具的调用记录。</p> : <>
      <p className="excerpt">{turn.question}</p>
      {steps.length === 0 ? <p className="info">{turn.state === 'running' ? '正在启动…' : '此轮没有执行记录'}</p> : <>
        <dl className="stats">
          <dt>模型</dt><dd>{turn.model}</dd>
          <dt>模型调用</dt><dd>{steps.filter(e => e.event === 'llm_started').length} 次</dd>
          <dt>本轮模型用量</dt><dd>{tokens(models.at(-1)?.run_tokens)}</dd>
        </dl>
        <h3>执行时间线</h3>
        {steps.map((e, i) => {
          if (e.event === 'blocked') return <p role="alert" key={i}>已阻止重复工具调用</p>
          const tool = e.event === 'tool_started'
          const end = items.find(x => x.step === e.step && (tool ?
            x.event === 'tool' && x.call_id === e.call_id : ['llm', 'llm_error'].includes(x.event)))
          const label = end ? end.error_type ?? (end.success === false ? '调用失败' : '已完成')
            : turn.state === 'running' ? '执行中' : '已中断'
          return <div key={i} className="step">
            <div className="stepTitle">{tool ? <Wrench/> : <Cpu/>}
              <span>{tool ? e.name : '模型调用 ' + e.step}</span><small>{end && duration(end)}</small>
            </div>
            <div className="info">{label}{!tool && end?.event === 'llm' && ' · ' + tokens(end.step_tokens)}</div>
            {tool && <details open={e.call_id === selected}>
              <summary>参数与结果</summary>
              <pre>{e.arguments}</pre>
              {end && <pre>{JSON.stringify(end.result, null, 2)}</pre>}
            </details>}
          </div>
        })}
      </>}
    </>}
  </section>
}
