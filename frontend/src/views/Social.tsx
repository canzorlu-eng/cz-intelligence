import { useState, type FormEvent } from 'react'
import { download, get, post, type Post, type Stats } from '../api'
import { Bars, Columns, Empty, ErrorNote, Ext, Panel, when } from '../components/ui'
import { useAction, useLoad } from '../hooks'
import { locale, tr } from '../i18n'

const NAMES: Record<string, string> = { bluesky: 'Bluesky', mastodon: 'Mastodon', hackernews: 'Hacker News', news: tr('News'), telegram: 'Telegram', instagram: 'Instagram', facebook: 'Facebook', x: 'X', tiktok: 'TikTok', linkedin: 'LinkedIn', reddit: 'Reddit', youtube: 'YouTube' }
const MOOD: Record<string, string> = { positive: `▲ ${tr('positive')}`, negative: `▼ ${tr('negative')}`, neutral: `● ${tr('neutral')}` }
type Result = { posts: Post[]; stats: Stats; errors: Record<string, string> }

export function SocialView({ caseId }: { caseId: number }) {
  const [tab, setTab] = useState<'posts' | 'people'>('posts')
  return <>
    <div className="tabs" role="tablist">{([['posts', tr('Posts')], ['people', tr('People and usernames')]] as const).map(([k, v]) => <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}>{v}</button>)}</div>
    {tab === 'posts' ? <Posts caseId={caseId} /> : <People />}
  </>
}

function Posts({ caseId }: { caseId: number }) {
  const nets = useLoad(() => get<{ direct: string[]; via_search: string[] }>('/social/networks'), [])
  const trends = useLoad(() => get<{ tag: string; uses: number }[]>('/social/trends'), [])
  const [query, setQuery] = useState('')
  const [on, setOn] = useState(['bluesky', 'mastodon', 'hackernews', 'news'])
  const [channels, setChannels] = useState('')
  const [mood, setMood] = useState(true)
  const [res, setRes] = useState<Result>()
  const [watched, setWatched] = useState(false)
  const { busy, error, run } = useAction()
  const search = (q: string) => run(async () => { setWatched(false); setRes(await post('/social/search', { query: q, networks: on, channels: channels.split(/[\s,]+/).filter(Boolean), sentiment: mood })) })
  const submit = (e: FormEvent) => { e.preventDefault(); void search(query) }
  const boxes = (list: string[] = []) => list.map((n) => <label key={n} className="check"><input type="checkbox" checked={on.includes(n)} onChange={() => setOn(on.includes(n) ? on.filter((x) => x !== n) : [...on, n])} />{NAMES[n] ?? n}</label>)
  return (
    <div className="split">
      <div className="stack">
        <Panel title={tr('Search posts')}><form onSubmit={submit}>
          <label>{tr('Keyword, hashtag or phrase')}<input value={query} onChange={(e) => setQuery(e.target.value)} required maxLength={300} /></label>
          <p className="muted"><code>{tr('"exact phrase"')}</code> <code>{tr('-exclude')}</code> <code>{tr('apple OR pear')}</code></p>
          <fieldset><legend>{tr('Direct')}</legend>{boxes(nets.data?.direct)}</fieldset>
          {on.includes('telegram') && <label>{tr('Telegram channels')}<input placeholder={tr('channel1, channel2')} value={channels} onChange={(e) => setChannels(e.target.value)} /></label>}
          <fieldset><legend>{tr('Through a search engine (partial results)')}</legend>{boxes(nets.data?.via_search)}</fieldset>
          <label className="check"><input type="checkbox" checked={mood} onChange={(e) => setMood(e.target.checked)} />{tr('Sentiment analysis (texts are sent to OpenAI)')}</label>
          <ErrorNote text={error || nets.error} />
          <button className="primary" disabled={busy || !on.length}>{busy ? tr('Searching') : tr('Search')}</button>
        </form></Panel>
        <Panel title={tr('Trending on Mastodon')}><ErrorNote text={trends.error} /><div className="tags">{trends.data?.map((t) => <button key={t.tag} onClick={() => { setQuery(`#${t.tag}`); void search(`#${t.tag}`) }}>#{t.tag}</button>)}</div></Panel>
        {res && res.posts.length > 0 && <Panel title={tr('Statistics')}>
          <p>{tr('{n} posts', { n: res.stats.total })}, {tr('{n} interactions', { n: res.stats.engagement.toLocaleString(locale) })}</p>
          <Columns rows={res.stats.timeline} label={tr('Posts over time')} />
          <Bars rows={res.stats.by_network.map(([n, c]) => [NAMES[n] ?? n, c])} label={tr('Networks')} />
          {res.stats.by_sentiment.length > 0 && <Bars rows={res.stats.by_sentiment.map(([n, c]) => [MOOD[n], c])} label={tr('Sentiment')} />}
          <Bars rows={res.stats.top_authors.slice(0, 6)} label={tr('Most active authors')} />
          {res.stats.top_hashtags.length > 0 && <Bars rows={res.stats.top_hashtags.slice(0, 8).map(([t, c]) => [`#${t}`, c])} label={tr('Hashtags')} />}
        </Panel>}
      </div>
      <Panel title={res ? tr('{n} posts', { n: res.posts.length }) : tr('Results')} actions={res && res.posts.length > 0 && <>
        <button disabled={!caseId || watched || busy} onClick={() => run(async () => { await post('/monitors', { case_id: caseId, kind: 'keyword', name: query, query, networks: on.filter((n) => n !== 'telegram') }); setWatched(true) })}>{watched ? tr('Watching') : tr('Watch this search')}</button>
        <button onClick={() => run(() => download('/social/csv', 'social-search.csv', { ids: res.posts.map((p) => p.id) }))}>{tr('Download CSV')}</button></>}>
        {res && Object.entries(res.errors).map(([k, v]) => <p key={k} className="note bad">{tr('{source} did not respond: {error}', { source: NAMES[k] ?? k, error: v })}</p>)}
        {!res ? <Empty>{tr('Posts appear here once you search.')}</Empty> : !res.posts.length ? <Empty>{tr('No matching posts. Try a broader keyword or add another network.')}</Empty>
          : <ul className="posts">{res.posts.map((p) => <PostRow key={p.id} post={p} caseId={caseId} />)}</ul>}
      </Panel>
    </div>
  )
}

function PostRow({ post: p, caseId }: { post: Post; caseId: number }) {
  const [saved, setSaved] = useState(false)
  const { busy, error, run } = useAction()
  return (
    <li><p className="row between"><span><b>{p.author || NAMES[p.network]}</b> <span className="muted">{NAMES[p.network]}, {when(p.published_at)}</span></span><span className={p.sentiment === 'negative' ? 'bad-text' : 'muted'}>{p.sentiment && MOOD[p.sentiment]}</span></p>
      <p className="clamp">{p.text}</p>
      <p className="row between"><span className="muted">{tr('{likes} likes, {shares} shares, {replies} replies', p)}</span><span className="row"><Ext href={p.url}>{tr('Open source')}</Ext>
        <button disabled={!caseId || saved || busy} onClick={() => run(async () => { await post('/social/pin', { case_id: caseId, post_id: p.id }); setSaved(true) })}>{saved ? tr('In case') : tr('Add to case')}</button></span></p><ErrorNote text={error} /></li>
  )
}

type Profile = { network: string; handle: string; name: string; url: string; bio: string }
type Scan = { username: string; checked: number; unreachable: number; found: { site: string; category: string; url: string }[] }

function People() {
  const [name, setName] = useState('')
  const [user, setUser] = useState('')
  const [profiles, setProfiles] = useState<{ profiles: Profile[]; errors: string[] }>()
  const [scan, setScan] = useState<Scan>()
  const a = useAction()
  const b = useAction()
  return (
    <div className="split even">
      <Panel title={tr('Find profiles by name')}>
        <form className="inline-form" onSubmit={(e) => { e.preventDefault(); void a.run(async () => setProfiles(await post('/people/search', { name }))) }}><label>{tr('Full name')}<input value={name} onChange={(e) => setName(e.target.value)} required minLength={2} /></label><button className="primary" disabled={a.busy}>{a.busy ? tr('Searching') : tr('Find')}</button></form>
        <ErrorNote text={a.error} />{profiles?.errors.map((e) => <p key={e} className="note">{e}</p>)}
        {profiles ? <ul className="list">{profiles.profiles.map((p) => <li key={p.url}><Ext href={p.url}>{p.name}</Ext> <span className="muted">{NAMES[p.network] ?? p.network}, @{p.handle}</span><p className="clamp muted">{p.bio}</p></li>)}</ul> : <Empty>{tr('To compare with a photo, choose the source "Social profiles found by name" on the Faces screen.')}</Empty>}
      </Panel>
      <Panel title={tr('Scan a username')}>
        <form className="inline-form" onSubmit={(e) => { e.preventDefault(); void b.run(async () => setScan(await post('/people/username', { username: user.replace(/^@/, '') }))) }}><label>{tr('Username')}<input value={user} onChange={(e) => setUser(e.target.value)} required minLength={2} /></label><button className="primary" disabled={b.busy}>{b.busy ? tr('Scanning') : tr('Crawl')}</button></form>
        <ErrorNote text={b.error} />
        {scan ? <><p>{tr('Checked {checked} sites, found {found} accounts.', { checked: scan.checked, found: scan.found.length })}{scan.unreachable > 0 && ` ${tr('{n} sites were unreachable.', { n: scan.unreachable })}`}</p><p className="muted">{tr('The same username does not mean the same person.')}</p>
          <ul className="list two">{scan.found.map((f) => <li key={f.url}><Ext href={f.url}>{f.site}</Ext> <span className="muted">{f.category}</span></li>)}</ul></> : <Empty>{tr('Sends requests to hundreds of sites and can take about a minute. Dating, health and political sites are not scanned.')}</Empty>}
      </Panel>
    </div>
  )
}
