import { useState } from 'react'
import { del, get, post, type Alert, type Monitor } from '../api'
import { Empty, ErrorNote, Ext, Panel, when } from '../components/ui'
import { useAction, useLoad } from '../hooks'
import { tr } from '../i18n'

export function AlertsView({ caseId, alerts, reload }: { caseId: number; alerts: Alert[]; reload: () => Promise<void> }) {
  const monitors = useLoad(() => get<Monitor[]>('/monitors'), [], 15000)
  const [query, setQuery] = useState('')
  const [every, setEvery] = useState(60)
  const { busy, error, run } = useAction()
  const again = async () => { await monitors.reload(); await reload() }
  return (
    <div className="split">
      <div className="stack">
        <Panel title={tr('Watch a keyword')}><form onSubmit={(e) => { e.preventDefault(); void run(async () => { await post('/monitors', { case_id: caseId, kind: 'keyword', name: query, query, networks: ['bluesky', 'mastodon', 'hackernews', 'news'], interval_min: every }); setQuery(''); await again() }) }}>
          <label>{tr('Search query')}<input value={query} onChange={(e) => setQuery(e.target.value)} required /></label>
          <label>{tr('How often')}<select value={every} onChange={(e) => setEvery(Number(e.target.value))}><option value={15}>{tr('Every 15 minutes')}</option><option value={60}>{tr('Every hour')}</option><option value={1440}>{tr('Every day')}</option></select></label>
          <button className="primary" disabled={busy || !caseId}>{tr('Start watching')}</button>{!caseId && <p className="muted"><a href="#cases">{tr('Create a case')}</a></p>}</form><ErrorNote text={error} /></Panel>
        <Panel title={tr('Monitors')}><ErrorNote text={monitors.error} />{monitors.data?.length ? <ul className="list">{monitors.data.map((m) => <li key={m.id}><p className="row between"><span>{m.name} <span className="muted">{m.kind === 'face' ? tr('face') : tr('keyword')}, {m.interval_min} {tr('min')}</span></span>
          <span className="row"><button disabled={busy} onClick={() => run(async () => { await post(`/monitors/${m.id}/run`); await again() })}>{tr('Check now')}</button><button disabled={busy} onClick={() => run(async () => { await del(`/monitors/${m.id}`); await again() })}>{tr('Delete')}</button></span></p>
          <p className={m.last_error ? 'bad-text' : 'muted'}>{m.last_error ?? (m.last_run ? tr('Last check {when}', { when: when(m.last_run) }) : tr('First check coming up'))}</p></li>)}</ul> : <Empty>{tr('No monitors. Set up a face alert from a search result on the Faces screen.')}</Empty>}</Panel>
      </div>
      <Panel title={tr('Alerts')} actions={<button disabled={!alerts.some((a) => !a.read)} onClick={() => run(async () => { await post('/alerts/read'); await reload() })}>{tr('Mark all as read')}</button>}>
        {alerts.length ? <ul className="list">{alerts.map((a) => <li key={a.id} className={a.read ? 'read' : ''}><Ext href={a.url}>{a.title}</Ext><br /><span className="muted">{a.monitor}, {when(a.created_at)}</span></li>)}</ul> : <Empty>{tr('No alerts. The first check sets the baseline; anything new after that appears here.')}</Empty>}
      </Panel>
    </div>
  )
}
