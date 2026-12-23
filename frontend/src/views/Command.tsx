import type { Alert, Case, Feed, Live } from '../api'
import { Empty, Ext, Panel, when } from '../components/ui'
import { tr } from '../i18n'

type Props = { live?: Live; feeds: [string, Feed | undefined][]; alerts?: Alert[]; current?: Case }

export function CommandView({ live, feeds, alerts, current }: Props) {
  const items = live?.items ?? []
  const count = (test: (c: Live['items'][number]) => boolean) => items.filter(test).length
  return (
    <div className="sides">
      <Panel title={tr('Status')}>
        <dl className="stats">
          <div><dt>{tr('Aircraft')}</dt><dd>{count((c) => c.kind === 'air')}</dd></div>
          <div><dt>{tr('Ships')}</dt><dd>{count((c) => c.kind === 'sea')}</dd></div>
          <div className="mil"><dt>{tr('Military')}</dt><dd>{count((c) => c.military)}</dd></div>
        </dl>
        <h3>{tr('Live feeds')}</h3>
        <ul className="list">{feeds.map(([name, f]) => (
          <li key={name} className="row between"><span>{name}</span><span className={f?.error ? 'bad-text' : 'muted'} title={f?.error ?? ''}>{!f ? tr('waiting') : f.error ? tr('not responding') : tr('{n} records', { n: f.count ?? 0 })}</span></li>))}</ul>
      </Panel>
      <div className="stack">
        <Panel title={current ? current.title : tr('Case')}>
          {current ? <><p className="muted">{current.description || tr('No description added.')}</p><p>{tr('{n} evidence', { n: current.evidence })}, {tr('{n} entities', { n: current.entities })}. <a href="#cases">{tr('Open the file')}</a></p></>
            : <Empty>{tr('No cases yet. Searches and evidence are collected under a case.')} <a href="#cases">{tr('Create a case')}</a></Empty>}
        </Panel>
        <Panel title={tr('Latest alerts')}>
          {alerts?.some((a) => !a.read) ? <ul className="list">{alerts.filter((a) => !a.read).slice(0, 5).map((a) => <li key={a.id}><Ext href={a.url}>{a.title}</Ext><br /><span className="muted">{a.monitor}, {when(a.created_at)}</span></li>)}</ul>
            : <Empty>{tr('No unread alerts.')} <a href="#alerts">{tr('Set up a monitor')}</a></Empty>}
        </Panel>
      </div>
    </div>
  )
}
