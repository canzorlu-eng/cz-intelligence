import { get } from '../api'
import { Empty, ErrorNote, Panel, when } from '../components/ui'
import { useLoad } from '../hooks'
import { tr } from '../i18n'

export function AuditView() {
  const { data, error } = useLoad(() => get<{ id: number; ts: string; action: string; detail: object }[]>('/audit'), [], 10000)
  return <Panel title={tr('Audit log')}><p className="muted">{tr('The last 100 actions. Entries cannot be changed or deleted from the app.')}</p><ErrorNote text={error} />
    {data?.length ? <table className="plain wide"><thead><tr><th>{tr('Time')}</th><th>{tr('Action')}</th><th>{tr('Details')}</th></tr></thead><tbody>{data.map((r) => <tr key={r.id}><td>{when(r.ts)}</td><td>{r.action}</td><td><code>{Object.entries(r.detail).map(([k, v]) => `${k}: ${typeof v === 'object' ? JSON.stringify(v) : v}`).join(' · ')}</code></td></tr>)}</tbody></table> : <Empty>{tr('No entries.')}</Empty>}</Panel>
}
