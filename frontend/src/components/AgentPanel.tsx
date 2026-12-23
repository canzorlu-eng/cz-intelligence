import { useEffect, useState } from 'react'
import { get, post, type Run, type Step } from '../api'
import { useAction, useLoad } from '../hooks'
import { speak } from '../voice'
import { ErrorNote, Markdown, Panel } from './ui'
import { tr } from '../i18n'

const STATE: Record<string, string> = { planning: tr('Planning'), awaiting_approval: tr('Waiting for your approval'), running: tr('Running'), done: tr('Done'), failed: tr('Failed'), rejected: tr('Rejected') }
const STEP: Record<string, string> = { planned: tr('queued'), done: tr('done'), failed: tr('error'), skipped: tr('skipped') }
const RISK: Record<string, string> = { low: tr('low risk'), medium: tr('medium risk'), high: tr('high risk') }
export const isActive = (status?: string) => status === 'planning' || status === 'running'

function StepRow({ step, checked, onToggle }: { step: Step; checked?: boolean; onToggle?: () => void }) {
  const args = Object.entries(step.args).map(([k, v]) => `${k}: ${v}`).join(', ')
  return (
    <li className={`step ${step.status}`}>
      <label>{onToggle && <input type="checkbox" checked={checked} onChange={onToggle} />}
        <span><b>{step.tool}</b> <code>{args}</code><br /><span className="muted">{step.reason}</span></span></label>
      <span className={step.risk === 'high' ? 'warn' : 'muted'}>{step.status === 'planned' ? RISK[step.risk] : STEP[step.status]}</span>
      {step.error && <p className="muted">{step.error}</p>}
    </li>
  )
}

export function AgentPanel({ runId, voice, onClose, onStatus }: { runId: number; voice: boolean; onClose: () => void; onStatus: (s: string) => void }) {
  const { data: run, error, reload } = useLoad(() => get<Run>(`/agent/runs/${runId}`), [runId], 1500)
  const [chosen, setChosen] = useState<number[]>()
  const act = useAction()
  const gated = run?.steps.flatMap((s, i) => (s.needs_approval ? [i] : [])) ?? []
  // High-risk steps start unselected on purpose
  const selected = chosen ?? gated.filter((i) => run!.steps[i].risk !== 'high')

  useEffect(() => { if (run) onStatus(run.status) }, [run?.status])
  useEffect(() => { if (voice && run?.status === 'done' && run.answer) speak(run.answer) }, [run?.status])

  if (!run) return <Panel title={tr('Assistant')}><ErrorNote text={error} /></Panel>
  const waiting = run.status === 'awaiting_approval'
  return (
    <Panel title={STATE[run.status] ?? run.status} className="agent" actions={<button onClick={onClose}>{tr('Close')}</button>}>
      <p className="quote">{run.request}</p>
      {run.goal && <p><b>{tr('Goal:')}</b> {run.goal.objective}</p>}
      {run.violations.length > 0 && <ul className="note bad">{run.violations.map((v) => <li key={v}>{v}</li>)}</ul>}
      {run.status !== 'rejected' && <ol className="steps">{run.steps.map((s, i) => (
        <StepRow key={i} step={s} checked={selected.includes(i)}
          onToggle={waiting && s.needs_approval ? () => setChosen(selected.includes(i) ? selected.filter((x) => x !== i) : [...selected, i]) : undefined} />))}</ol>}
      {waiting && <button className="primary" disabled={act.busy} onClick={() => act.run(async () => { await post(`/agent/runs/${runId}/approve`, { steps: selected }); await reload() })}>
        {selected.length ? tr('Approve {n} steps and run', { n: selected.length }) : tr('Run without external steps')}</button>}
      {run.status !== 'rejected' && <ErrorNote text={run.error ?? ''} />}
      <ErrorNote text={act.error} />
      {run.answer && <Markdown text={run.answer} />}
      {run.proposals.length > 0 && <><h3>{tr('Relations you can add to the graph')}</h3><ul className="list">{run.proposals.map((p, i) => (
        <li key={i} className="row between"><span>{p.src_name} <span className="muted">{p.type}</span> {p.dst_name} <code>E{p.evidence_id}</code></span>
          <button disabled={p.status === 'accepted' || act.busy} onClick={() => act.run(async () => { await post(`/agent/runs/${runId}/proposals/${i}/accept`); await reload() })}>{p.status === 'accepted' ? tr('Added') : tr('Add to graph')}</button></li>))}</ul></>}
    </Panel>
  )
}
