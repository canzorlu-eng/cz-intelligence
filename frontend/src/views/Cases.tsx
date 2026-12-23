import { useState } from 'react'
import { del, get, patch, post, type Case, type CaseDetail } from '../api'
import { Empty, ErrorNote, Ext, Markdown, Panel, when } from '../components/ui'
import { useAction, useLoad } from '../hooks'
import { label, tr } from '../i18n'

const KIND: Record<string, string> = { evidence: tr('Evidence'), face_search: tr('Face search'), agent: tr('Assistant') }

export function CasesView({ caseId, cases, reload, select }: { caseId: number; cases: Case[]; reload: () => Promise<void>; select: (id: number) => void }) {
  const [title, setTitle] = useState('')
  const [about, setAbout] = useState('')
  const { busy, error, run } = useAction()
  return (
    <div className="split">
      <div className="stack">
        <Panel title={tr('New case')}><form onSubmit={(e) => { e.preventDefault(); void run(async () => { const c = await post<{ id: number }>('/cases', { title, description: about }); setTitle(''); setAbout(''); await reload(); select(c.id) }) }}>
          <label>{tr('Title')}<input value={title} onChange={(e) => setTitle(e.target.value)} required minLength={2} /></label><label>{tr('Purpose and scope')}<textarea rows={3} value={about} onChange={(e) => setAbout(e.target.value)} /></label>
          <ErrorNote text={error} /><button className="primary" disabled={busy}>{tr('Create case')}</button></form></Panel>
        <Panel title={tr('Cases')}>{cases.length ? <ul className="list">{cases.map((c) => <li key={c.id}><button className="line" aria-current={c.id === caseId} onClick={() => select(c.id)}><span>{c.title}</span><span className="muted">{c.status === 'closed' ? tr('closed') : tr('{n} evidence', { n: c.evidence })}</span></button></li>)}</ul> : <Empty>{tr('No cases yet.')}</Empty>}</Panel>
      </div>
      {caseId ? <Detail key={caseId} id={caseId} onChange={reload} /> : <Panel title={tr('Case file')}><Empty>{tr('Create a case on the left.')}</Empty></Panel>}
    </div>
  )
}

function Detail({ id, onChange }: { id: number; onChange: () => Promise<void> }) {
  const { data, error, reload } = useLoad(() => get<CaseDetail>(`/cases/${id}`), [id])
  const [note, setNote] = useState({ title: '', content: '' })
  const [sure, setSure] = useState(false)
  const act = useAction()
  const report = useAction()
  if (!data) return <Panel title={tr('Case file')}><ErrorNote text={error} /></Panel>
  const closed = data.status === 'closed'
  return (
    <div className="stack">
      <Panel title={data.title} actions={<><button onClick={() => act.run(async () => { await patch(`/cases/${id}`, { status: closed ? 'open' : 'closed' }); await reload(); await onChange() })}>{closed ? tr('Reopen') : tr('Close case')}</button>
        <button className={sure ? 'danger' : ''} onBlur={() => setSure(false)} onClick={() => (sure ? act.run(async () => { await del(`/cases/${id}`); await onChange() }) : setSure(true))}>{sure ? tr('Delete permanently') : tr('Delete')}</button></>}>
        <p className="muted">{data.description || tr('No description.')}</p><ErrorNote text={act.error} />
      </Panel>
      <Panel title={tr('Report')} className="report" actions={<><button disabled={report.busy} onClick={() => report.run(async () => { await post(`/cases/${id}/report`); await reload() })}>{report.busy ? tr('Writing') : data.report ? tr('Rewrite') : tr('Write report')}</button>{data.report && <button onClick={() => print()}>{tr('Print or PDF')}</button>}</>}>
        <ErrorNote text={report.error} />{data.report ? <><p className="muted">{when(data.report_at)}</p><Markdown text={data.report} /></> : <Empty>{tr('AI writes a report from the evidence in this case, with evidence numbers.')}</Empty>}
      </Panel>
      <Panel title={tr('Add a note')}><form onSubmit={(e) => { e.preventDefault(); void act.run(async () => { await post(`/cases/${id}/notes`, note); setNote({ title: '', content: '' }); await reload(); await onChange() }) }}>
        <label>{tr('Title')}<input value={note.title} onChange={(e) => setNote({ ...note, title: e.target.value })} required minLength={2} /></label><label>{tr('Content')}<textarea rows={3} value={note.content} onChange={(e) => setNote({ ...note, content: e.target.value })} required /></label><button disabled={act.busy}>{tr('Save as evidence')}</button></form></Panel>
      <Panel title={tr('Timeline')}>{data.timeline.length ? <ol className="timeline">{data.timeline.map((t) => <li key={`${t.kind}${t.id}`}><time>{when(t.at)}</time><div><p>{t.kind === 'evidence' ? <code>E{t.id}</code> : <span className="muted">{KIND[t.kind]}</span>} <Ext href={t.url}>{t.title}</Ext></p>{t.content && <details><summary>{label(t.label)}</summary><p className="content">{t.content}</p></details>}</div></li>)}</ol> : <Empty>{tr('Nothing recorded in this case yet.')}</Empty>}</Panel>
    </div>
  )
}
