import { useEffect, useMemo, useState } from 'react'
import { get, post, type Craft, type CraftDetail, type Formation } from '../api'
import { Empty, ErrorNote, Markdown, Panel, when } from '../components/ui'
import { useAction } from '../hooks'
import { locale, tr } from '../i18n'

type Selection = { detail?: CraftDetail; error: string; minutes: number; setMinutes: (n: number) => void; pick: (c?: { kind: string; ident: string }) => void }
type Props = { craft: Craft[]; selection: Selection; military: boolean; setMilitary: (v: boolean) => void; formations: Formation[]; setFormations: (f: Formation[]) => void }
const SHOWN = 60

export function TrackingView({ craft, selection, military, setMilitary, formations, setFormations }: Props) {
  const [text, setText] = useState('')
  const [kind, setKind] = useState<'air' | 'sea'>('air')
  const [brief, setBrief] = useState('')
  const [searched, setSearched] = useState(false)
  const groups = useAction()
  const report = useAction()
  const found = useMemo(() => craft.filter((c) => c.kind === kind && `${c.name} ${c.ident} ${c.model}`.toLowerCase().includes(text.toLowerCase())), [craft, kind, text])
  useEffect(() => { setFormations([]); setSearched(false) }, [kind])

  return (
    <div className="sides">
      <Panel title={tr('Aircraft and ships')} actions={<select aria-label={tr('Craft type')} value={kind} onChange={(e) => setKind(e.target.value as 'air')}><option value="air">{tr('Aircraft')}</option><option value="sea">{tr('Ships')}</option></select>}>
        <div className="row"><input aria-label={tr('Search craft')} placeholder={tr('Callsign, code or type')} value={text} onChange={(e) => setText(e.target.value)} />
          <label className="check"><input type="checkbox" checked={military} onChange={(e) => setMilitary(e.target.checked)} />{tr('Military')}</label></div>
        <p className="muted">{tr('{n} craft', { n: found.length })}{found.length > SHOWN && `, ${tr('showing the first {n}', { n: SHOWN })}`}</p>
        <ul className="list scroll">{found.slice(0, SHOWN).map((c) => (
          <li key={c.ident}><button className="line" onClick={() => selection.pick(c)}><span className={c.military ? 'mil-text' : ''}>{c.name || c.ident}</span><span className="muted">{c.model} {c.speed != null && `${Math.round(c.speed)} kn`}</span></button></li>))}</ul>
      </Panel>
      <div className="stack">
        {selection.error && <ErrorNote text={selection.error} />}
        {selection.detail && <Detail {...selection} detail={selection.detail} />}
        <Panel title={tr('Moving together')} actions={<button disabled={groups.busy} onClick={() => groups.run(async () => { setFormations(await get<Formation[]>(`/tracking/formations?kind=${kind}`)); setSearched(true) })}>{groups.busy ? tr('Calculating') : tr('Find')}</button>}>
          <ErrorNote text={groups.error} />
          {formations.length ? <ul className="list scroll">{formations.map((g) => (
            <li key={g.members[0].ident}><button className="line" onClick={() => selection.pick(g.members[0])}><span>{g.members.map((m) => m.name || m.ident).slice(0, 3).join(', ')}{g.size > 3 && ` +${g.size - 3}`}</span>
              <span className={g.military ? 'mil-text' : 'muted'}>{Math.round(g.score)}/100, {g.max_gap_nm} nm</span></button></li>))}</ul>
            : <Empty>{searched ? tr('No group passes the threshold. Track history builds up in the first few minutes, so try again shortly.') : tr('Scores distance, course, speed and time spent together.')}</Empty>}
        </Panel>
        <Panel title={tr('Situation briefing')} actions={<button disabled={report.busy} onClick={() => report.run(async () => setBrief((await post<{ text: string }>('/tracking/brief')).text))}>{report.busy ? tr('Writing') : tr('Prepare')}</button>}>
          <ErrorNote text={report.error} />{brief ? <Markdown text={brief} /> : <Empty>{tr('AI summarizes the visible traffic.')}</Empty>}
        </Panel>
      </div>
    </div>
  )
}

function Detail({ detail, minutes, setMinutes, pick }: Selection & { detail: CraftDetail }) {
  const c = detail.craft
  return (
    <Panel title={c.name || c.ident} actions={<button onClick={() => pick(undefined)}>{tr('Close')}</button>}>
      <dl className="facts">
        <dt>{tr('ID')}</dt><dd><code>{c.ident}</code> {c.model}</dd>
        <dt>{tr('Position')}</dt><dd><code>{c.lat.toFixed(3)}, {c.lon.toFixed(3)}</code></dd>
        <dt>{tr('Speed, course')}</dt><dd>{c.speed != null ? `${Math.round(c.speed)} kn` : tr('unknown')}, {c.course != null ? `${Math.round(c.course)}°` : tr('unknown')}</dd>
        {c.kind === 'air' && <><dt>{tr('Altitude')}</dt><dd>{c.alt == null ? tr('unknown') : c.alt ? `${c.alt.toLocaleString(locale)} ft` : tr('on the ground')}</dd></>}
        {c.destination && <><dt>{tr('Destination')}</dt><dd>{c.destination}</dd></>}
        <dt>{tr('Source')}</dt><dd><code>{c.source}</code></dd>
        <dt>{tr('Last signal')}</dt><dd>{when(c.seen_at)}</dd>
      </dl>
      <label>{tr('Route prediction: {n} minutes', { n: minutes })}<input type="range" min={5} max={60} step={5} value={minutes} onChange={(e) => setMinutes(Number(e.target.value))} /></label>
      {!detail.prediction.length ? <p className="muted">{tr('It is stationary or its course is unknown, so there is no prediction.')}</p>
        : detail.accuracy.length ? <table className="plain"><caption>{tr('Error measured on its past track')}</caption><thead><tr><th>{tr('Ahead')}</th><th>{tr('Median')}</th><th>{tr('80% within')}</th><th>{tr('Samples')}</th></tr></thead>
          <tbody>{detail.accuracy.map((a) => <tr key={a.minutes}><td>{a.minutes} {tr('min')}</td><td>{a.median_nm} nm</td><td>{a.p80_nm} nm</td><td>{a.samples}</td></tr>)}</tbody></table>
          : <p className="muted">{tr('Not enough track yet to measure the error; the uncertainty area uses a default value.')}</p>}
    </Panel>
  )
}
