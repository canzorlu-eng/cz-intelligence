import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from 'react'
import { get, post, type Alert, type Case, type CraftDetail, type Formation, type Live } from './api'
import { AgentPanel, isActive } from './components/AgentPanel'
import { MapCanvas } from './components/MapCanvas'
import { Reactor } from './components/Reactor'
import { ErrorNote } from './components/ui'
import { useAction, useLoad } from './hooks'
import { lang, setLang, tr } from './i18n'
import { AlertsView } from './views/Alerts'
import { AuditView } from './views/Audit'
import { CasesView } from './views/Cases'
import { CommandView } from './views/Command'
import { FacesView } from './views/Faces'
import { GraphView } from './views/Graph'
import { Login } from './views/Login'
import { SocialView } from './views/Social'
import { TrackingView } from './views/Tracking'
import { canListen, listen } from './voice'

const VIEWS = { command: tr('Command'), faces: tr('Faces'), social: tr('Social'), tracking: tr('Tracking'), graph: tr('Graph'), cases: tr('Cases'), alerts: tr('Alerts'), audit: tr('Audit') } as const
type View = keyof typeof VIEWS
const fromHash = (): View => { const h = location.hash.slice(1); return h in VIEWS ? (h as View) : 'command' }

export function App() {
  const [signedIn, setSignedIn] = useState<boolean>()
  useEffect(() => {
    const out = () => setSignedIn(false)
    window.addEventListener('cz:logout', out)
    get('/cases').then(() => setSignedIn(true), out)
    return () => window.removeEventListener('cz:logout', out)
  }, [])
  if (signedIn === undefined) return null
  return signedIn ? <Console /> : <Login onDone={() => setSignedIn(true)} />
}

function useSelection() {
  const [picked, setPicked] = useState<{ kind: string; ident: string }>()
  const [minutes, setMinutes] = useState(30)
  const { data, error } = useLoad(async () => (picked ? get<CraftDetail>(`/tracking/craft/${picked.kind}/${encodeURIComponent(picked.ident)}?minutes=${minutes}`) : undefined), [picked, minutes], 20000)
  const fresh = data && picked && data.craft.kind === picked.kind && data.craft.ident === picked.ident
  return { detail: fresh ? data : undefined, error: picked ? error : '', minutes, setMinutes, pick: setPicked }
}

function Console() {
  const [view, setView] = useState<View>(fromHash)
  const [caseId, setCaseId] = useState(() => Number(localStorage.getItem('cz:case')) || 0)
  const [runId, setRunId] = useState<number>()
  const [runStatus, setRunStatus] = useState('')
  const [military, setMilitary] = useState(false)
  const [formations, setFormations] = useState<Formation[]>([])
  const cases = useLoad(() => get<Case[]>('/cases'), [], 30000)
  const live = useLoad(() => get<Live>('/tracking/live'), [], 15000)
  const alerts = useLoad(() => get<Alert[]>('/alerts'), [], 30000)
  const selection = useSelection()
  const onMap = view === 'command' || view === 'tracking'
  const current = cases.data?.find((c) => c.id === caseId)
  const craft = useMemo(() => (live.data?.items ?? []).filter((c) => !military || c.military), [live.data, military])

  useEffect(() => { const on = () => setView(fromHash()); window.addEventListener('hashchange', on); return () => window.removeEventListener('hashchange', on) }, [])
  useEffect(() => { localStorage.setItem('cz:case', String(caseId)) }, [caseId])
  useEffect(() => { if (cases.data?.length && !cases.data.some((c) => c.id === caseId)) setCaseId(cases.data[0].id) }, [cases.data])
  const pickCraft = useCallback((c: { kind: string; ident: string }) => { selection.pick(c); location.hash = 'tracking' }, [])

  const feeds = ['adsb.lol', 'digitraffic', 'openwaters'].map((n) => [n, live.data?.feeds[n]] as [string, Live['feeds'][string] | undefined])
  const unread = alerts.data?.filter((a) => !a.read).length ?? 0
  const caseKey = `${caseId}-${runStatus}`
  return (
    <div className={`console ${onMap ? 'on-map' : ''}`}>
      <div className="stage" inert={!onMap}>
        <MapCanvas craft={craft} detail={selection.detail} formations={view === 'tracking' ? formations : []} home={view === 'command'} onPick={pickCraft} />
        {view === 'command' && <Reactor feeds={feeds} thinking={isActive(runStatus)} />}
      </div>
      <header className="topbar">
        <h1>CZ Intelligence</h1>
        <nav aria-label={tr('Screens')}>{Object.entries(VIEWS).map(([id, name]) => (
          <a key={id} href={`#${id}`} aria-current={view === id ? 'page' : undefined}>{name}{id === 'alerts' && unread > 0 && <b className="count">{unread}</b>}</a>))}</nav>
        <label className="case-pick"><span className="muted">{tr('Case')}</span>
          <select value={caseId} onChange={(e) => { setCaseId(Number(e.target.value)); setRunId(undefined); setRunStatus('') }}>
            {!current && <option value={0}>{tr('No cases')}</option>}{cases.data?.map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}</select></label>
        <LangSwitch />
      </header>
      <main>
        <ErrorNote text={cases.error} />
        {view === 'command' && <CommandView live={live.data} feeds={feeds} alerts={alerts.data} current={current} />}
        {view === 'tracking' && <TrackingView craft={craft} selection={selection} military={military} setMilitary={setMilitary} formations={formations} setFormations={setFormations} />}
        {view === 'faces' && <FacesView key={caseId} caseId={caseId} />}
        {view === 'social' && <SocialView caseId={caseId} />}
        {view === 'graph' && <GraphView key={caseKey} caseId={caseId} />}
        {view === 'cases' && <CasesView key={caseKey} caseId={caseId} cases={cases.data ?? []} reload={cases.reload} select={setCaseId} />}
        {view === 'alerts' && <AlertsView caseId={caseId} alerts={alerts.data ?? []} reload={alerts.reload} />}
        {view === 'audit' && <AuditView />}
      </main>
      <CommandLine caseId={caseId} onRun={(id) => { setRunId(id); setRunStatus('planning') }}>
        {(voice) => runId && <AgentPanel key={runId} runId={runId} voice={voice} onStatus={setRunStatus} onClose={() => { setRunId(undefined); setRunStatus('') }} />}
      </CommandLine>
    </div>
  )
}

export function LangSwitch() {
  return <div className="lang" role="group" aria-label={tr('Language')}>{(['en', 'tr'] as const).map((l) => <button key={l} lang={l} aria-pressed={lang === l} aria-label={l === 'en' ? 'English' : 'Türkçe'} onClick={() => setLang(l)}>{l.toUpperCase()}</button>)}</div>
}

function CommandLine({ caseId, onRun, children }: { caseId: number; onRun: (id: number) => void; children: (voice: boolean) => React.ReactNode }) {
  const [text, setText] = useState('')
  const [listening, setListening] = useState(false)
  const [voice, setVoice] = useState(false)
  const [note, setNote] = useState('')
  const stop = useRef<() => void>(undefined)
  const { busy, error, run } = useAction()

  const ask = (request: string) => run(async () => {
    if (!caseId) throw new Error(tr('Create a case on the Cases screen first'))
    onRun((await post<{ id: number }>('/agent/runs', { case_id: caseId, request })).id)
    setText('')
  })
  const submit = (e: FormEvent) => { e.preventDefault(); if (text.trim().length >= 3) { setVoice(false); void ask(text.trim()) } }
  const talk = () => {
    if (listening) return stop.current?.()
    setNote('')
    setListening(true)
    stop.current = listen((heard) => { setText(heard); setVoice(true); void ask(heard) }, (failed) => { setListening(false); setNote(failed ?? '') })
  }
  return (
    <footer className="command">
      {children(voice)}
      <ErrorNote text={error || note} />
      <form onSubmit={submit}>
        <label htmlFor="ask" className="sr">{tr('Ask the assistant')}</label>
        <input id="ask" value={text} onChange={(e) => setText(e.target.value)} placeholder={listening ? tr('Listening…') : tr('What should I look into? Example: are any military aircraft moving together?')} autoComplete="off" />
        {canListen && <button type="button" aria-pressed={listening} onClick={talk}>{listening ? tr('Stop') : tr('Speak')}</button>}
        <button className="primary" disabled={busy || text.trim().length < 3}>{tr('Ask')}</button>
      </form>
    </footer>
  )
}
