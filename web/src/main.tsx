import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { createRoot } from 'react-dom/client'
import { Dialog, DropdownMenu as Menu } from 'radix-ui'
import {
  Activity, ArrowUp, ChartNoAxesCombined, Check, ChevronDown, Ellipsis, FileChartColumn,
  FlaskConical, Lightbulb, Monitor, Moon, PanelLeft, Pencil, Search, Square, SquarePen,
  Sun, Trash2, X, FileSearch,
} from 'lucide-react'
import { api, run, type Session, type Turn, type Workspace } from './api'
import { Exchange, Inspector, Logo, Preview } from './details'
import './style.css'

const themes = { system: ['跟随系统', Monitor], light: ['浅色', Sun], dark: ['深色', Moon] } as const
type Theme = keyof typeof themes
type Modal = {kind:'files'; file?:string} | {kind:'rename' | 'delete'; session:Session}
type Panel = {index:number; call?:string}
const media = window.matchMedia('(max-width: 960px)')
const path = (id:string) => 'sessions/' + encodeURIComponent(id)

function Overlay({title, close, children, side = ''}: {
  title: string; close: () => void; children: ReactNode; side?: string
}) {
  return <Dialog.Root open onOpenChange={open => {if (!open) close()}}>
    <Dialog.Portal>
      <Dialog.Overlay className="shade"/>
      <Dialog.Content aria-describedby={undefined} className={'overlay ' + side}>
        <Dialog.Title className={side ? 'sr-only' : 'modalTitle'}>{title}</Dialog.Title>
        {!side && <Dialog.Close aria-label="关闭" className="close"><X/></Dialog.Close>}
        {children}
      </Dialog.Content>
    </Dialog.Portal>
  </Dialog.Root>
}

function failure(turn: Turn) {
  const last = turn.events.at(-1)
  if (last?.event === 'step_limit') return '已达到模型调用上限，未能生成最终答复。请查看执行详情。'
  if (last?.event === 'blocked') return '工具重复调用达到上限，本轮已终止。'
  if (last?.error_type === 'APIConnectionError') return '连接模型服务失败，请检查网络、代理和模型服务地址。'
  if (last?.error_type === 'APITimeoutError') return '模型服务响应超时，请检查网络或代理后重试。'
  if (last?.error_type === 'WorkerIdleTimeout') return '服务连续 35 秒没有新进展，已停止本轮。'
  if (last?.error_type === 'RunTimeout') return '本轮已达到 3 分钟上限，已停止。'
  if (last?.error_type === 'AuthenticationError') return '模型鉴权失败，请检查服务端密钥。'
  if (last?.error_type === 'RateLimitError') return '模型请求过于频繁，请稍后重试。'
  if (last?.event === 'llm_error') return '模型调用失败，请检查网络和模型配置。'
  return '运行失败，请查看本地服务日志。'
}

function App() {
  const [space, setSpace] = useState<Workspace>()
  const [current, setCurrent] = useState<Session>()
  const [turns, setTurns] = useState<Turn[]>([])
  const [modal, setModal] = useState<Modal>()
  const [theme, setTheme] = useState<Theme>(() => (localStorage.getItem('theme') as Theme) || 'system')
  const [small, setSmall] = useState(media.matches)
  const [sidebar, setSidebar] = useState(!small && localStorage.getItem('sidebar') !== 'closed')
  const [panel, setPanel] = useState<Panel>()
  const [query, setQuery] = useState('')
  const [draft, setDraft] = useState('')
  const [allowRecords, setAllowRecords] = useState(false)
  const [file, setFile] = useState<string | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [running, setRunning] = useState(false)
  const [stopping, setStopping] = useState(false)
  const pendingId = useRef<string | null>(null)
  const controller = useRef<AbortController | null>(null)
  const input = useRef<HTMLTextAreaElement>(null)
  const scroll = useRef<HTMLDivElement>(null)
  const sticky = useRef(true)
  const [themeName, ThemeIcon] = themes[theme]

  function report(reason: Error) { setError(reason.message) }
  async function refresh() {
    const data = await api<Workspace>('workspace')
    setSpace(data)
    return data
  }
  function focus() { requestAnimationFrame(() => input.current?.focus()) }
  function showSidebar(open: boolean) {
    setSidebar(open)
    if (!small) localStorage.setItem('sidebar', open ? 'open' : 'closed')
  }
  function changeSession(session?: Session, transcript: Turn[] = []) {
    setCurrent(session)
    setTurns(transcript)
    setPanel(undefined)
    setDraft('')
    setFile(null)
    setError('')
    sticky.current = true
    if (small) setSidebar(false)
    if (session) localStorage.setItem('session', session.id)
    else localStorage.removeItem('session')
    if (!small) focus()
  }
  async function open(session: Session) {
    setBusy(true)
    try {
      changeSession(session, await api<Turn[]>(path(session.id)))
    } catch (e) { report(e as Error) }
    finally { setBusy(false) }
  }
  useEffect(() => {
    setBusy(true)
    refresh().then(async data => {
      const session = data.sessions.find(s => s.id === localStorage.getItem('session'))
      if (session) await open(session)
    }).catch(report).finally(() => setBusy(false))
    function resize() {
      setSmall(media.matches)
      setSidebar(!media.matches && localStorage.getItem('sidebar') !== 'closed')
      setPanel(undefined)
    }
    function search(e: KeyboardEvent) {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k' && !document.querySelector('[role=dialog]')) {
        e.preventDefault()
        setSidebar(true)
        requestAnimationFrame(() => document.querySelector<HTMLInputElement>('#search')?.focus())
      }
    }
    media.addEventListener('change', resize)
    window.addEventListener('keydown', search)
    return () => { media.removeEventListener('change', resize); window.removeEventListener('keydown', search) }
  }, [])
  useEffect(() => {
    localStorage.setItem('theme', theme)
    document.documentElement.dataset.theme = theme
  }, [theme])
  useLayoutEffect(() => {
    if (scroll.current && sticky.current) scroll.current.scrollTop = scroll.current.scrollHeight
  }, [turns, panel, sidebar])
  useLayoutEffect(() => {
    const el = input.current!
    el.style.height = 'auto'
    el.style.height = el.scrollHeight + 'px'
  }, [draft, sidebar, panel, small, turns.length])

  async function manage(session: Session, title?: string) {
    setModal(undefined)
    setBusy(true)
    try {
      if (title) {
        const updated = await api<Session>(path(session.id), 'PATCH', {title})
        if (current?.id === session.id) setCurrent(updated)
      } else {
        await api(path(session.id), 'DELETE')
        if (current?.id === session.id) changeSession()
      }
      await refresh()
    } catch (e) { report(e as Error) }
    finally { setBusy(false) }
  }

  async function send() {
    const message = draft.trim()
    if (!message || !space || busy) return
    setBusy(true)
    setError('')
    let session = current
    let turn: Turn = {
      id: -Date.now(), question: message + (file ? '\n\n实验文件：' + file : ''),
      answer: '', events: [], state:'running', model: space.model,
    }
    function update(changes: Partial<Turn>) {
      turn = {...turn, ...changes}
      setTurns([...turns, turn])
    }
    sticky.current = true
    if (panel) setPanel({index:turns.length})
    update({})
    setDraft('')
    setFile(null)
    try {
      if (!session) {
        session = await api<Session>('sessions', 'POST', {title:Array.from(message).slice(0,36).join('')})

      }
      const id = session.id
      pendingId.current = id
      controller.current = new AbortController()
      for await (const item of run(id, message, file, !!file && allowRecords, controller.current.signal)) {
        switch (item.event) {
          case 'started': setRunning(true); break
          case 'llm_started': update({answer:'', events:[...turn.events, item]}); break
          case 'delta': if (item.text) update({answer:turn.answer + item.text}); break
          case 'result':
            setCurrent(session)
            localStorage.setItem('session', id)
            setSpace({...space, sessions:[session, ...space.sessions.filter(s => s.id !== id)]})
            update({id:item.id, answer:item.answer, state:undefined})
            break
          case 'stopped': update({state:'stopped'}); break
          case 'failed': update({state:'failed',error:failure(turn)}); break
          default: update({events:[...turn.events, item]})
        }
      }
    } catch (e) {
      if (controller.current?.signal.aborted) update({state:'stopped'})
      else update({state:'failed', error:(e as Error).message})
    } finally {
      pendingId.current = null
      controller.current = null
      if (turn.state) {
        if (!input.current?.value) { setDraft(message); setFile(file) }
      }
      setRunning(false)
      setBusy(false)
      setStopping(false)
      if (!small) focus()
    }
  }

  async function stop() {
    if (!pendingId.current || !running) return
    const pending = controller.current
    setStopping(true)
    try { await api(path(pendingId.current) + '/stop', 'POST') }
    catch (e) { if (pending === controller.current) report(e as Error) }
    finally { pending?.abort() }
  }
  async function experiments() {
    try {
      const data = await refresh()
      setModal({kind:'files', file:data.files.length === 1 ? data.files[0] : undefined})
    } catch (e) { report(e as Error) }
  }
  const filtered = space?.sessions.filter(s => s.title.toLowerCase().includes(query.toLowerCase().trim()))
  const nav = <nav className="sidebar" aria-label="会话">
    <div className="brand"><Logo/>LabLens
      <button className="ml-auto" title="收起会话栏" aria-label="收起会话栏" onClick={() => showSidebar(false)}><PanelLeft/></button>
    </div>
    <button className="new" disabled={busy} onClick={() => {setQuery('');changeSession()}}>
      <SquarePen/>新建对话
    </button>
    <label className="search"><Search/>
      <input id="search" type="search" aria-label="搜索会话" placeholder="搜索会话" value={query}
        onChange={e => setQuery(e.target.value)}/>{!query && <kbd>⌘ K</kbd>}
    </label>
    <h3>{query ? '搜索结果' : '最近对话'}</h3>
    <div className="list">
      {filtered?.length === 0 && <p className="info">{query ? '没有匹配的会话' : '暂无历史对话'}</p>}
      {filtered?.map(s => <div className={'row ' + (s.id === current?.id ? 'selected' : '')} key={s.id}>
        <button title={s.title} className="session" disabled={busy} onClick={() => open(s)}>
          <span className="truncate">{s.title}</span>
        </button>
        <Menu.Root>
          <Menu.Trigger className="more" disabled={busy} aria-label={'管理会话 ' + s.title}><Ellipsis/></Menu.Trigger>
          <Menu.Portal><Menu.Content className="menu" align="start" sideOffset={4}>
            <Menu.Item onSelect={() => setModal({kind:'rename', session:s})}><Pencil/>重命名</Menu.Item>
            <Menu.Item className="danger" onSelect={() => setModal({kind:'delete', session:s})}><Trash2/>删除会话</Menu.Item>
          </Menu.Content></Menu.Portal>
        </Menu.Root>
      </div>)}
    </div>
    <div className="bottom">
      <button disabled={busy} onClick={experiments}><FileChartColumn/>实验文件<span className="ml-auto">{space?.files.length}</span></button>
      <Menu.Root>
        <Menu.Trigger><ThemeIcon/>{themeName}<ChevronDown className="ml-auto"/></Menu.Trigger>
        <Menu.Portal><Menu.Content className="menu" align="start" side="top">
          {(Object.keys(themes) as Theme[]).map(t => {
            const [name, Icon] = themes[t]
            return <Menu.Item key={t} onSelect={() => setTheme(t)}><Icon/>{name}{theme === t && <Check className="ml-auto"/>}</Menu.Item>
          })}
        </Menu.Content></Menu.Portal>
      </Menu.Root>
    </div>
  </nav>
  const inspector = panel && <Inspector key={panel.index + (panel.call ?? '')}
    turn={turns[panel.index]} selected={panel.call} close={() => setPanel(undefined)}/>
  const empty = !turns.length
  return <div className="workbench">
    {sidebar && (small ? <Overlay title="会话" side="left" close={() => setSidebar(false)}>{nav}</Overlay> : nav)}
    <main>
      <header>
        {!sidebar && <button aria-label="展开会话栏" onClick={() => showSidebar(true)}><PanelLeft/></button>}
        <h1 className="truncate">{current?.title ?? (small ? 'LabLens' : '新对话')}</h1>
        <div className="ml-auto flex shrink-0 gap-1">
          {!sidebar && <button aria-label="新建对话" disabled={busy} onClick={() => changeSession()}><SquarePen/></button>}
          <button className="inspectToggle" aria-label="执行详情" aria-expanded={!!panel}
            onClick={() => setPanel(panel ? undefined : {index:Math.max(0, turns.length-1)})}>
            <Activity/><span>执行详情</span>
          </button>
        </div>
      </header>
      {!empty && <div className="conversation" ref={scroll} onScroll={e => {
        const el = e.currentTarget
        sticky.current = el.scrollHeight - el.scrollTop - el.clientHeight < 84
      }}>
        <div className="measure">
          {turns.map((t, i) => <Exchange key={t.id} turn={t} inspect={call => setPanel({index:i,call})}/>)}
        </div>
      </div>}
      <div className={'composerWrap ' + (empty ? 'welcome' : '')}>
        <div className="measure">
          {empty && <div className="greeting"><Logo large/><h2>今天想研究什么？</h2></div>}
          {error && <p role="alert">{error}<button onClick={() => space ? setError('') : location.reload()}>{space ? '关闭' : '重新加载'}</button></p>}
          <div className="composer">
            {file && <button className="attachment" title="移除实验文件" onClick={() => setFile(null)}>
              <FileChartColumn/><span className="truncate">{file}</span><X/></button>}
            <textarea rows={1} maxLength={32000} aria-label="输入消息" ref={input} value={draft} readOnly={busy && !running}
              onChange={e => setDraft(e.target.value)} placeholder={file ? '想了解这组实验的哪些指标？' : '输入问题，或选择实验文件进行分析…'}
              onKeyDown={e => {
                if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing && e.keyCode !== 229) {
                  e.preventDefault()
                  void send()
                }
              }}/>
            <div className="controls">
              <button className="attach" onClick={experiments} disabled={busy}><FlaskConical/>选择实验</button>
              <span className="model truncate" title={space?.provider}>{space?.model}</span>
              {running ? <button className="send" aria-label="停止生成" title="停止生成" disabled={stopping} onClick={stop}>
                <Square size={14} fill="currentColor"/></button> :
                <button className="send" aria-label="发送消息" title="发送消息" disabled={busy || !draft.trim() || !space}
                  onClick={send}><ArrowUp size={21}/></button>}
            </div>
          </div>
          {empty && <div className="suggestions">
            <button disabled={busy} onClick={experiments}><ChartNoAxesCombined/>汇总实验</button>
            <button disabled={busy} onClick={() => {setDraft('请帮我设计一个对照实验，研究');focus()}}><Lightbulb/>设计实验</button>
            <button disabled={busy} onClick={() => {setDraft('请帮我分析以下异常的可能原因和排查步骤：\n');focus()}}><FileSearch/>排查异常</button>
          </div>}
        </div>
      </div>
    </main>
    {panel && (small ? <Overlay title="执行详情" side="right" close={() => setPanel(undefined)}>{inspector}</Overlay> : inspector)}
    {modal?.kind === 'files' && <Overlay title={modal.file ? '本地预览' : '实验文件'} close={() => setModal(undefined)}>
      {modal.file ? <Preview file={modal.file} provider={space!.provider} select={allow => {
        setAllowRecords(allow)
        setFile(modal.file!)
        if (!draft.trim()) setDraft('请概括数据结构和主要统计结果，指出需要注意的缺失值。')
        setModal(undefined)
        if (small) setSidebar(false)
        focus()
      }}/> : space?.files.length ? space.files.map(f => <button className="fileName" key={f}
        onClick={() => setModal({kind:'files',file:f})}><FileChartColumn/>{f}</button>) :
        <p className="info">将 JSONL 实验文件放入项目的 data 目录，再打开实验文件列表。</p>}
    </Overlay>}
    {modal?.kind === 'rename' && <Overlay title="重命名会话" close={() => setModal(undefined)}>
      <form onSubmit={e => {
        e.preventDefault()
        const title = String(new FormData(e.currentTarget).get('title')).trim()
        if (title) void manage(modal.session,title)
      }}>
        <input name="title" aria-label="会话标题" defaultValue={modal.session.title} maxLength={100} required pattern=".*\S.*"/>
        <button className="primary w-full">保存</button>
      </form>
    </Overlay>}
    {modal?.kind === 'delete' && <Overlay title="删除会话？" close={() => setModal(undefined)}>
      <p className="info">“{modal.session.title}”的消息与执行记录将被永久删除。</p>
      <div className="flex justify-end gap-3"><Dialog.Close>取消</Dialog.Close>
        <button className="remove" onClick={() => manage(modal.session)}>确认删除</button></div>
    </Overlay>}
  </div>
}

createRoot(document.getElementById('root')!).render(<App/>)
