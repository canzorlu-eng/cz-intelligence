import { lang, tr } from './i18n'
export class ApiError extends Error {
  constructor(message: string, readonly status: number) { super(message) }
}

function detail(body: unknown): string {
  const d = (body as { detail?: unknown } | null)?.detail
  if (typeof d === 'string') return d
  if (Array.isArray(d)) return d.map((e) => `${e.loc?.at(-1) ?? 'field'}: ${e.msg}`).join(' · ')
  return tr('Something unexpected went wrong. For details, run: make logs')
}

async function send(method: string, path: string, body?: unknown): Promise<Response> {
  const form = body instanceof FormData
  let res: Response
  try {
    res = await fetch(`/api${path}`, {
      method, headers: { 'X-Lang': lang, ...(body && !form ? { 'Content-Type': 'application/json' } : {}) },
      body: form ? body : body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    throw new ApiError(tr('Could not reach the server. Check that it is running with "make up".'), 0)
  }
  if (!res.ok) {
    if (res.status === 401 && path !== '/login') window.dispatchEvent(new Event('cz:logout'))
    throw new ApiError(detail(await res.json().catch(() => null)), res.status)
  }
  return res
}

const json = async <T,>(method: string, path: string, body?: unknown) => (await send(method, path, body)).json() as Promise<T>

export const get = <T,>(path: string) => json<T>('GET', path)
export const post = <T,>(path: string, body: unknown = {}) => json<T>('POST', path, body)
export const patch = <T,>(path: string, body: unknown) => json<T>('PATCH', path, body)
export const del = (path: string) => json('DELETE', path)

export async function download(path: string, filename: string, body?: unknown) {
  const blob = await (await send(body ? 'POST' : 'GET', path, body)).blob()
  const a = Object.assign(document.createElement('a'), { href: URL.createObjectURL(blob), download: filename })
  a.click()
  URL.revokeObjectURL(a.href)
}

export type Case = { id: number; title: string; description: string; status: 'open' | 'closed'; created_at: string; evidence: number; entities: number }
export type TimelineItem = { id: number; kind: 'evidence' | 'face_search' | 'agent'; label: string; title: string; url: string | null; content: string; at: string }
export type CaseDetail = Omit<Case, 'evidence' | 'entities'> & { report: string | null; report_at: string | null; timeline: TimelineItem[] }
export type Entity = { id: number; type: string; name: string; props: Record<string, string> }
export type Relation = { id: number; type: string; src: number; dst: number; evidence_id: number; evidence_title: string; source_url: string | null }
export type GraphData = { entities: Entity[]; relations: Relation[] }
export type Hit = { id: number; provider: string; score: number; page_url: string | null; domain: string; category: string; title: string
  meta: Record<string, string | number | null>; status: 'candidate' | 'confirmed' | 'rejected' | 'hidden'; has_thumb: boolean; found_at: string }
export type FaceSearch = { id: number; basis: string; providers: string[]; warnings: string[]; created_at: string; active: boolean; hits: Hit[] }
export type Post = { id: number; network: string; url: string; author: string; text: string; published_at: string | null; likes: number; shares: number; replies: number; sentiment: string | null }
export type Stats = { total: number; engagement: number; by_network: Count[]; by_sentiment: Count[]; top_authors: Count[]; top_hashtags: Count[]; timeline: Count[] }
export type Count = [string, number]
export type Craft = { kind: 'air' | 'sea'; ident: string; name: string; model: string; military: boolean; squawk: string | null; destination: string | null
  lat: number; lon: number; alt: number | null; speed: number | null; course: number | null; source: string; seen_at: string }
export type Feed = { at: string; count: number | null; error: string | null }
export type Live = { items: Craft[]; feeds: Record<string, Feed> }
export type Pt = { lat: number; lon: number }
export type CraftDetail = { craft: Craft; track: Pt[]; prediction: (Pt & { minute: number; radius_nm: number })[]; accuracy: { minutes: number; samples: number; median_nm: number; p80_nm: number }[] }
export type Formation = { kind: string; score: number; size: number; military: number; max_gap_nm: number; lat: number; lon: number; members: Craft[] }
export type Step = { tool: string; reason: string; args: Record<string, unknown>; risk: string; needs_approval: boolean; status: string; error?: string; evidence_ids?: number[] }
export type Proposal = { type: string; src_type: string; src_name: string; dst_type: string; dst_name: string; evidence_id: number; status: string }
export type Run = { id: number; request: string; status: string; goal: { objective: string; target: string; permitted_effects: string[]; prohibited_effects: string[] } | null
  steps: Step[]; violations: string[]; answer: string | null; proposals: Proposal[]; error: string | null }
export type Alert = { id: number; title: string; url: string | null; read: boolean; created_at: string; monitor: string; kind: string }
export type Monitor = { id: number; kind: string; name: string; query: string; networks: string[]; interval_min: number; last_run: string | null; last_error: string | null; unread: number }
