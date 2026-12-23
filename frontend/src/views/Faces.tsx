import { useEffect, useMemo, useState } from 'react'
import { del, download, get, patch, post, type FaceSearch, type Hit } from '../api'
import { Empty, ErrorNote, Ext, Panel, when } from '../components/ui'
import { useAction, useLoad } from '../hooks'
import { label, tr } from '../i18n'

type Options = { facecheck: boolean; facecheck_testing: boolean; search4faces: boolean; s4f_sources: string[]; indexed: number }
type Detected = { width: number; height: number; faces: { box: number[]; age: number; sex: string; quality: string; minor: boolean }[] }
const BASIS = { self: tr('My own photo'), consent: tr('The person consented'), public_figure: tr('Public figure'), legal: tr('Lawful investigation') }
const band = (s: number) => (s >= 90 ? tr('very strong similarity') : s >= 75 ? tr('strong similarity') : tr('weak similarity'))

export function FacesView({ caseId }: { caseId: number }) {
  const [result, setResult] = useState<FaceSearch>()
  const past = useLoad(async () => (caseId ? get<(Omit<FaceSearch, 'hits'> & { hits: number })[]>(`/faces/searches?case_id=${caseId}`) : []), [caseId, result?.id])
  const open = useAction()
  if (!caseId) return <Panel title={tr('Face search')}><Empty>{tr('Every face search belongs to a case.')} <a href="#cases">{tr('Create a case')}</a></Empty></Panel>
  const refresh = async () => { if (result) setResult(await get(`/faces/searches/${result.id}`)) }
  return (
    <div className="split">
      <div className="stack">
        <SearchForm caseId={caseId} onResult={setResult} />
        <Panel title={tr('Earlier searches')}><ErrorNote text={past.error || open.error} />
          {past.data?.length ? <ul className="list">{past.data.map((s) => <li key={s.id}><button className="line" onClick={() => open.run(async () => setResult(await get(`/faces/searches/${s.id}`)))}>
            <span>#{s.id} {BASIS[s.basis as keyof typeof BASIS]}</span><span className="muted">{tr('{n} results', { n: s.hits })}, {when(s.created_at)}</span></button></li>)}</ul> : <Empty>{tr('No searches in this case.')}</Empty>}
        </Panel>
        <IndexTools caseId={caseId} />
      </div>
      {result ? <Results key={result.id} result={result} caseId={caseId} refresh={refresh} /> : <Panel title={tr('Results')}><Empty>{tr('Upload a photo and start a search. If the local index is empty, add photos or crawl a site first.')}</Empty></Panel>}
    </div>
  )
}

function SearchForm({ caseId, onResult }: { caseId: number; onResult: (r: FaceSearch) => void }) {
  const { data: opt } = useLoad(() => get<Options>('/faces/options'), [], 10000)
  const [files, setFiles] = useState<File[]>([])
  const [seen, setSeen] = useState<Detected>()
  const [face, setFace] = useState(0)
  const [basis, setBasis] = useState('self')
  const [note, setNote] = useState('')
  const [from, setFrom] = useState(['local'])
  const [name, setName] = useState('')
  const [min, setMin] = useState(50)
  const [db, setDb] = useState('vk_wall')
  const { busy, error, run } = useAction()
  const preview = useMemo(() => (files[0] ? URL.createObjectURL(files[0]) : ''), [files])
  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview) }, [preview])

  const choose = (list: FileList | null) => {
    const next = [...(list ?? [])]
    setFiles(next); setSeen(undefined); setFace(0)
    if (next[0]) void run(async () => { const f = new FormData(); f.append('file', next[0]); setSeen(await post<Detected>('/faces/detect', f)) })
  }
  const toggle = (key: string) => setFrom(from.includes(key) ? from.filter((k) => k !== key) : [...from, key])
  const search = () => run(async () => {
    const f = new FormData()
    files.forEach((x) => f.append('files', x))
    Object.entries({ case_id: caseId, basis, basis_note: note, providers: from.join(','), face_index: face, min_score: min, name, s4f_source: db }).forEach(([k, v]) => f.append(k, String(v)))
    onResult(await post<FaceSearch>('/faces/search', f))
  })
  const sources: [string, string, boolean][] = [
    ['local', tr('Local index ({n} faces)', { n: opt?.indexed ?? 0 }), true], ['profiles', tr('Social profiles found by name'), true],
    ['facecheck', `FaceCheck.ID (${!opt?.facecheck ? tr('no key') : opt.facecheck_testing ? tr('test mode, results are meaningless') : tr('paid')})`, Boolean(opt?.facecheck)],
    ['search4faces', `search4faces (${opt?.search4faces ? tr('paid') : tr('no key')})`, Boolean(opt?.search4faces)]]
  const needsNote = basis !== 'self'
  return (
    <Panel title={tr('Face search')}>
      <label>{tr('Photos (several of the same person are fine)')}<input type="file" accept="image/*" multiple onChange={(e) => choose(e.target.files)} /></label>
      {preview && <div className="photo"><img src={preview} alt={tr('Uploaded photo')} />
        {seen?.faces.map((f, i) => <button key={i} aria-pressed={face === i} aria-label={tr('Face {n}, estimated age {age}', { n: i + 1, age: f.age })} disabled={f.minor} onClick={() => setFace(i)}
          style={{ left: `${(f.box[0] / seen.width) * 100}%`, top: `${(f.box[1] / seen.height) * 100}%`, width: `${((f.box[2] - f.box[0]) / seen.width) * 100}%`, height: `${((f.box[3] - f.box[1]) / seen.height) * 100}%` }} />)}</div>}
      {seen && (seen.faces.length ? <p className="muted">{tr('{n} faces found. Quality of the selected face: {quality}.', { n: seen.faces.length, quality: label(seen.faces[face].quality) })}{seen.faces.some((f) => f.minor) && ` ${tr('Faces with an estimated age under 21 cannot be selected.')}`}</p> : <ErrorNote text={tr('No face found in this photo. Try a sharper one taken from the front.')} />)}
      <label>{tr('Basis for the search')}<select value={basis} onChange={(e) => setBasis(e.target.value)}>{Object.entries(BASIS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
      {needsNote && <label>{tr('Justification (goes into the audit log)')}<input value={note} onChange={(e) => setNote(e.target.value)} minLength={10} /></label>}
      <fieldset><legend>{tr('Sources')}</legend>{sources.map(([k, label, ok]) => <label key={k} className="check"><input type="checkbox" disabled={!ok} checked={from.includes(k)} onChange={() => toggle(k)} />{label}</label>)}</fieldset>
      {from.includes('profiles') && <label>{tr("Person's name")}<input value={name} onChange={(e) => setName(e.target.value)} /></label>}
      {from.includes('search4faces') && <label>{tr('search4faces database')}<select value={db} onChange={(e) => setDb(e.target.value)}>{opt?.s4f_sources.map((s) => <option key={s}>{s}</option>)}</select></label>}
      <label>{tr('Minimum similarity: {n}', { n: min })}<input type="range" min={0} max={95} step={5} value={min} onChange={(e) => setMin(Number(e.target.value))} /></label>
      <ErrorNote text={error} />
      <button className="primary" disabled={busy || !seen?.faces.length || !from.length || (needsNote && note.trim().length < 10) || (from.includes('profiles') && !name.trim())} onClick={search}>{busy ? tr('Running') : tr('Search this face')}</button>
      <p className="muted">{tr('Your photo and its face vector are deleted after 48 hours.')}</p>
    </Panel>
  )
}

function Results({ result, caseId, refresh }: { result: FaceSearch; caseId: number; refresh: () => Promise<void> }) {
  const [filter, setFilter] = useState({ category: '', domain: '', since: '', place: '', ages: '', hidden: false })
  const act = useAction()
  const [saved, setSaved] = useState('')
  const [seed, setSeed] = useState('')
  const set = (part: Partial<typeof filter>) => setFilter({ ...filter, ...part })
  const [lo, hi] = filter.ages.split('-').map(Number)
  const shown = result.hits.filter((h) => (filter.hidden || !['hidden', 'rejected'].includes(h.status)) && (!filter.category || h.category === filter.category)
    && h.domain.includes(filter.domain.toLowerCase()) && (!filter.since || h.found_at >= filter.since)
    && (!filter.place || `${h.meta.city ?? ''} ${h.meta.country ?? ''}`.toLocaleLowerCase('tr').includes(filter.place.toLocaleLowerCase('tr')))
    && (!filter.ages || (Number(h.meta.age) >= lo && Number(h.meta.age) <= (hi || lo))))
  const canWatch = result.active && ['self', 'consent'].includes(result.basis)
  return (
    <Panel title={tr('Search #{id}, candidates: {n}', { id: result.id, n: result.hits.length })} actions={<button disabled={!result.hits.length} onClick={() => act.run(() => download(`/faces/searches/${result.id}/csv`, `face-search-${result.id}.csv`))}>{tr('Download CSV')}</button>}>
      {result.warnings.map((w) => <p key={w} className="note">{w}</p>)}
      <p className="muted">{tr('The score shows similarity; it does not prove identity. Open the source and verify it yourself.')}</p>
      <div className="filters">
        <select aria-label={tr('Source type')} value={filter.category} onChange={(e) => set({ category: e.target.value })}><option value="">{tr('All types')}</option>{['social', 'news', 'blog', 'web', 'local'].map((c) => <option key={c} value={c}>{label(c)}</option>)}</select>
        <input aria-label={tr('Domain')} placeholder={tr('Domain')} value={filter.domain} onChange={(e) => set({ domain: e.target.value })} />
        <input aria-label={tr('City or country')} placeholder={tr('City or country')} value={filter.place} onChange={(e) => set({ place: e.target.value })} />
        <input aria-label={tr('Age range')} placeholder={tr('Age, e.g. 25-40')} value={filter.ages} onChange={(e) => set({ ages: e.target.value })} />
        <label>{tr('Since')}<input type="date" value={filter.since} onChange={(e) => set({ since: e.target.value })} /></label>
        <label className="check"><input type="checkbox" checked={filter.hidden} onChange={(e) => set({ hidden: e.target.checked })} />{tr('Hidden')}</label>
      </div>
      <ErrorNote text={act.error} />
      {shown.length ? <ul className="hits">{shown.map((h) => <HitCard key={h.id} hit={h} refresh={refresh} />)}</ul> : <Empty>{result.hits.length ? tr('No results match the filters.') : tr('No matches. This does not mean the person is not online, only that they are not in the sources you chose.')}</Empty>}
      {canWatch ? <div className="inline-form wrap"><label>{tr('Site to watch for the alert (optional)')}<input type="url" placeholder="https://" value={seed} onChange={(e) => setSeed(e.target.value)} /></label>
        <button disabled={act.busy || Boolean(saved)} onClick={() => act.run(async () => { await post('/monitors', { case_id: caseId, kind: 'face', name: tr('Face search #{id}', { id: result.id }), search_id: result.id, seed_url: seed || null, interval_min: 1440 }); setSaved(tr('Alert set')) })}>{saved || tr('Alert me on new matches')}</button><p className="muted">{tr('The face vector is kept until you delete the alert.')}</p></div>
        : <p className="muted">{result.active ? tr('Face alerts can only be set for yourself or people who gave consent.') : tr('This search has expired. Upload the photo again to set an alert.')}</p>}
    </Panel>
  )
}

function HitCard({ hit, refresh }: { hit: Hit; refresh: () => Promise<void> }) {
  const [name, setName] = useState('')
  const [letter, setLetter] = useState('')
  const { busy, error, run } = useAction()
  const mark = (status: string) => run(async () => { await patch(`/faces/hits/${hit.id}`, { status }); await refresh() })
  return (
    <li className={hit.status}>
      {hit.has_thumb ? <img src={`/api/faces/hits/${hit.id}/thumb`} alt={tr('Candidate face')} loading="lazy" /> : <span className="no-thumb">{tr('no preview')}</span>}
      <div>
        <p><b>{Math.round(hit.score)}</b> <span className="muted">{band(hit.score)}</span></p>
        <p><Ext href={hit.page_url}>{hit.title || hit.domain || tr('Local image')}</Ext></p>
        <p className="muted">{[...new Set([hit.domain, hit.category, hit.provider].map(label)), hit.meta.age && tr(hit.provider === 'local' ? 'estimated age {n}' : 'age {n}', { n: hit.meta.age }), hit.meta.city].filter(Boolean).join(', ')}</p>
        {hit.status === 'confirmed' ? <p className="ok-text">{tr('Confirmed and added to the graph')}</p> : <details><summary>{tr('Action')}</summary>
          <div className="row"><input aria-label={tr("Person's name")} placeholder={tr('Name, once you have verified it')} value={name} onChange={(e) => setName(e.target.value)} />
            <button disabled={busy || name.trim().length < 2} onClick={() => run(async () => { await post(`/faces/hits/${hit.id}/confirm`, { person: name.trim() }); await refresh() })}>{tr('Confirm')}</button></div>
          <div className="row"><button disabled={busy} onClick={() => mark('rejected')}>{tr('Not this person')}</button><button disabled={busy} onClick={() => mark(hit.status === 'hidden' ? 'candidate' : 'hidden')}>{hit.status === 'hidden' ? tr('Restore') : tr('Hide')}</button>
            {hit.provider === 'local' && <button disabled={busy} onClick={() => run(async () => { await del(`/faces/hits/${hit.id}/source`); await refresh() })}>{tr('Delete photo from index')}</button>}
            {hit.page_url && <button disabled={busy} onClick={() => run(async () => setLetter((await get<{ text: string }>(`/faces/hits/${hit.id}/takedown`)).text))}>{tr('Takedown letter')}</button>}</div>
        </details>}
        {letter && <textarea aria-label={tr('Takedown letter')} readOnly rows={10} value={letter} onFocus={(e) => e.target.select()} />}
        <ErrorNote text={error} />
      </div>
    </li>
  )
}

type Job = { id: number; url: string; status: string; pages: number; faces: number; error: string | null }
const JOB: Record<string, string> = { queued: tr('queued'), running: tr('crawling'), done: tr('done'), failed: tr('failed') }

function IndexTools({ caseId }: { caseId: number }) {
  const [url, setUrl] = useState('')
  const [pages, setPages] = useState(20)
  const [message, setMessage] = useState('')
  const { busy, error, run } = useAction()
  const jobs = useLoad(() => get<Job[]>(`/faces/crawl?case_id=${caseId}`), [caseId], 3000)
  const upload = (path: string, field: string, list: FileList | null, done: (r: Record<string, number>) => string) => list?.length && run(async () => {
    const f = new FormData()
    ;[...list].forEach((x) => f.append(field, x))
    setMessage(done(await post<Record<string, number>>(path, f)))
  })
  return (
    <Panel title={tr('Local index')}>
      <label>{tr('Add photos (20 at most)')}<input type="file" accept="image/*" multiple disabled={busy} onChange={(e) => upload('/faces/index', 'files', e.target.files, (r) => [tr('{n} faces added', { n: r.added }), r.duplicates && tr('{n} photos were already there', { n: r.duplicates }), r.minors && tr('{n} faces skipped (estimated age under 21)', { n: r.minors })].filter(Boolean).join(', '))} /></label>
      <div className="inline-form"><label>{tr('Crawl a site')}<input type="url" placeholder="https://example.com/gallery" value={url} onChange={(e) => setUrl(e.target.value)} /></label>
        <label>{tr('Pages')}<input type="number" min={1} max={200} value={pages} onChange={(e) => setPages(Number(e.target.value))} /></label>
        <button disabled={busy || !url} onClick={() => run(async () => { await post('/faces/crawl', { case_id: caseId, url, max_pages: pages }); setUrl(''); await jobs.reload() })}>{tr('Crawl')}</button></div>
      <ul className="list">{jobs.data?.slice(0, 5).map((j) => <li key={j.id}><span className="clip">{j.url}</span><br /><span className={j.error ? 'bad-text' : 'muted'}>{JOB[j.status]}: {tr('{pages} pages, {faces} faces', { pages: j.pages, faces: j.faces })} {j.error}</span></li>)}</ul>
      <details><summary>{tr('Opt someone out')}</summary><p className="muted">{tr('Their faces are deleted from the index, and they can no longer be searched or added.')}</p>
        <label>{tr('Photo with a single face')}<input type="file" accept="image/*" disabled={busy} onChange={(e) => upload('/faces/optout', 'file', e.target.files, (r) => tr('Person added to the list, {n} faces deleted', { n: r.removed }))} /></label></details>
      {message && <p className="note" role="status">{message}</p>}<ErrorNote text={error} />
    </Panel>
  )
}
