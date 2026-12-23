import cytoscape from 'cytoscape'
import { useEffect, useRef, useState } from 'react'
import { del, get, post, type CaseDetail, type GraphData } from '../api'
import { Empty, ErrorNote, Ext, Panel } from '../components/ui'
import { useAction, useLoad } from '../hooks'
import { tr } from '../i18n'

type Ontology = { entities: string[]; relations: Record<string, { from: string[]; to: string[] }> }
export const TYPE: Record<string, string> = { Person: tr('Person'), Organization: tr('Organization'), Account: tr('Account'), Website: tr('Website'), Document: tr('Document'), Location: tr('Location'), Event: tr('Event'), Aircraft: tr('Aircraft'), Vessel: tr('Ships') }
export const REL: Record<string, string> = { owns_account: tr('owns account'), works_for: tr('works for'), associated_with: tr('associated with'), located_in: tr('located in'), mentioned_in: tr('mentioned in'), participated_in: tr('took part in'), operates: tr('operates'), moves_with: tr('moves with'), published: tr('published') }
// Identity comes from shape and text, not colour
const SHAPE: Record<string, string> = { Person: 'ellipse', Organization: 'rectangle', Account: 'round-tag', Website: 'round-rectangle', Document: 'cut-rectangle', Location: 'diamond', Event: 'star', Aircraft: 'triangle', Vessel: 'pentagon' }
const short = (s: string) => { const t = s.replace(/^https?:\/\/(www\.)?/, ''); return t.length > 34 ? `${t.slice(0, 32)}…` : t }

export function GraphView({ caseId }: { caseId: number }) {
  const host = useRef<HTMLDivElement>(null)
  const { data, error, reload } = useLoad(async () => (caseId ? get<GraphData>(`/cases/${caseId}/graph`) : undefined), [caseId])
  const [picked, setPicked] = useState<number>()
  const remove = useAction()
  const entity = data?.entities.find((e) => e.id === picked)

  useEffect(() => {
    if (!data?.entities.length || !host.current) return
    const cy = cytoscape({
      container: host.current, maxZoom: 2.5, minZoom: 0.2,
      elements: [...data.entities.map((e) => ({ data: { id: String(e.id), label: `${short(e.props.title || e.name)}\n${TYPE[e.type]}`, shape: SHAPE[e.type] } })),
        ...data.relations.map((r) => ({ data: { id: `r${r.id}`, source: String(r.src), target: String(r.dst), label: REL[r.type] } }))],
      style: [
        { selector: 'node', style: { label: 'data(label)', shape: 'data(shape)' as never, 'background-color': '#0d2a34', 'border-color': '#5fe3f0', 'border-width': 1.5, color: '#d5eef2', 'font-family': 'Chakra Petch', 'font-size': 11, 'text-wrap': 'wrap', 'text-valign': 'bottom', 'text-margin-y': 6, width: 30, height: 30 } },
        { selector: 'node:selected', style: { 'background-color': '#5fe3f0' } },
        { selector: 'edge', style: { label: 'data(label)', width: 1, 'line-color': '#2b5a68', 'target-arrow-color': '#2b5a68', 'target-arrow-shape': 'triangle', 'curve-style': 'bezier', color: '#7fa3ad', 'font-family': 'Chakra Petch', 'font-size': 9, 'text-rotation': 'autorotate', 'text-background-color': '#04090d', 'text-background-opacity': 1 } }],
      layout: { name: 'cose', animate: false, nodeRepulsion: () => 12000, idealEdgeLength: () => 110, padding: 50 },
    })
    cy.on('tap', 'node', (e) => setPicked(Number(e.target.id())))
    cy.on('tap', (e) => { if (e.target === cy) setPicked(undefined) })
    return () => cy.destroy()
  }, [data])

  if (!caseId) return <Panel title={tr('Graph')}><Empty>{tr('A graph belongs to a case.')} <a href="#cases">{tr('Create a case')}</a></Empty></Panel>
  return (
    <div className="split">
      <div className="stack">
        {entity && data && <Panel title={entity.props.title || entity.name} actions={<button disabled={remove.busy} onClick={() => remove.run(async () => { await del(`/cases/${caseId}/entities/${entity.id}`); setPicked(undefined); await reload() })}>{tr('Delete')}</button>}>
          <p className="muted">{TYPE[entity.type]}</p><p className="clip"><Ext href={entity.name}>{entity.name}</Ext></p><ErrorNote text={remove.error} />
          <h3>{tr('Connections')}</h3><ul className="list">{data.relations.filter((r) => r.src === entity.id || r.dst === entity.id).map((r) => {
            const other = data.entities.find((e) => e.id === (r.src === entity.id ? r.dst : r.src))!
            return <li key={r.id}>{r.src === entity.id ? '→' : '←'} {REL[r.type]}: <button className="link" onClick={() => setPicked(other.id)}>{short(other.props.title || other.name)}</button><br /><span className="muted">{tr('Evidence')} E{r.evidence_id}: <Ext href={r.source_url}>{r.evidence_title}</Ext></span></li>
          })}</ul></Panel>}
        <AddEntity caseId={caseId} reload={reload} />
        {data && data.entities.length > 1 && <AddRelation caseId={caseId} graph={data} reload={reload} />}
      </div>
      <Panel title={data ? tr('{n} entities, {m} relations', { n: data.entities.length, m: data.relations.length }) : tr('Graph')} className="graph"><ErrorNote text={error} />
        {data && !data.entities.length ? <Empty>{tr('The graph is empty. Add a post to the case, confirm a face match, or add an entity on the left.')}</Empty> : <div className="cy" ref={host} role="img" aria-label={tr('Entity relation graph; the same information is in the connection list on the left')} />}
        {data && data.entities.length > 0 && <label className="graph-pick">{tr('Select an entity')}<select value={picked ?? ''} onChange={(e) => setPicked(Number(e.target.value) || undefined)}><option value="">{tr('None selected')}</option>{data.entities.map((e) => <option key={e.id} value={e.id}>{TYPE[e.type]}: {short(e.props.title || e.name)}</option>)}</select></label>}
      </Panel>
    </div>
  )
}

function AddEntity({ caseId, reload }: { caseId: number; reload: () => Promise<void> }) {
  const [type, setType] = useState('Person')
  const [name, setName] = useState('')
  const { busy, error, run } = useAction()
  return <Panel title={tr('Add an entity')}><form className="inline-form" onSubmit={(e) => { e.preventDefault(); void run(async () => { await post(`/cases/${caseId}/entities`, { type, name }); setName(''); await reload() }) }}>
    <label>{tr('Type')}<select value={type} onChange={(e) => setType(e.target.value)}>{Object.entries(TYPE).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
    <label>{tr('Name')}<input value={name} onChange={(e) => setName(e.target.value)} required /></label><button disabled={busy}>{tr('Add')}</button></form><ErrorNote text={error} /></Panel>
}

function AddRelation({ caseId, graph, reload }: { caseId: number; graph: GraphData; reload: () => Promise<void> }) {
  const onto = useLoad(() => get<Ontology>('/agent/ontology'), [])
  const evidence = useLoad(async () => (await get<CaseDetail>(`/cases/${caseId}`)).timeline.filter((t) => t.kind === 'evidence'), [caseId])
  const [form, setForm] = useState({ src: '', type: '', dst: '', ev: '' })
  const { busy, error, run } = useAction()
  const typeOf = (id: string) => graph.entities.find((e) => String(e.id) === id)?.type ?? ''
  const rels = Object.entries(onto.data?.relations ?? {}).filter(([, r]) => r.from.includes(typeOf(form.src)))
  const targets = graph.entities.filter((e) => String(e.id) !== form.src && onto.data?.relations[form.type]?.to.includes(e.type))
  return <Panel title={tr('Add a relation')}><form onSubmit={(e) => { e.preventDefault(); void run(async () => { await post(`/cases/${caseId}/relations`, { type: form.type, src: Number(form.src), dst: Number(form.dst), evidence_id: Number(form.ev) }); setForm({ src: '', type: '', dst: '', ev: '' }); await reload() }) }}>
    <label>{tr('From')}<select required value={form.src} onChange={(e) => setForm({ ...form, src: e.target.value, type: '', dst: '' })}><option value="">{tr('Choose')}</option>{graph.entities.map((e) => <option key={e.id} value={e.id}>{short(e.props.title || e.name)}</option>)}</select></label>
    <label>{tr('Relation')}<select required value={form.type} onChange={(e) => setForm({ ...form, type: e.target.value, dst: '' })}><option value="">{tr('Choose')}</option>{rels.map(([k]) => <option key={k} value={k}>{REL[k]}</option>)}</select></label>
    <label>{tr('To')}<select required value={form.dst} onChange={(e) => setForm({ ...form, dst: e.target.value })}><option value="">{tr('Choose')}</option>{targets.map((e) => <option key={e.id} value={e.id}>{short(e.props.title || e.name)}</option>)}</select></label>
    <label>{tr('Evidence')}<select required value={form.ev} onChange={(e) => setForm({ ...form, ev: e.target.value })}><option value="">{tr('Choose')}</option>{evidence.data?.map((t) => <option key={t.id} value={t.id}>E{t.id}: {short(t.title)}</option>)}</select></label>
    {evidence.data?.length === 0 && <p className="muted">{tr('This case has no evidence. Add a note on the Cases screen.')}</p>}
    <ErrorNote text={error || onto.error || evidence.error} /><button disabled={busy}>{tr('Add relation')}</button></form></Panel>
}
