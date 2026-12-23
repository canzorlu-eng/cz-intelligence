import DOMPurify from 'dompurify'
import { marked } from 'marked'
import type { ReactNode } from 'react'
import type { Count } from '../api'
import { locale, tr } from '../i18n'

export function Panel({ title, actions, children, className = '' }: { title: string; actions?: ReactNode; children: ReactNode; className?: string }) {
  return <section className={`panel ${className}`}><header><h2>{title}</h2>{actions && <div className="row">{actions}</div>}</header>{children}</section>
}

export const ErrorNote = ({ text }: { text?: string }) => (text ? <p className="note bad" role="alert">{text}</p> : null)
export const Empty = ({ children }: { children: ReactNode }) => <p className="empty">{children}</p>

export const when = (iso: string | null) => (iso ? new Date(iso).toLocaleString(locale, { dateStyle: 'short', timeStyle: 'short' }) : tr('no date'))

/** Links only http(s) addresses, so javascript: URLs from external data cannot run. */
export function Ext({ href, children }: { href: string | null; children: ReactNode }) {
  return href && /^https?:\/\//i.test(href) ? <a href={href} target="_blank" rel="noreferrer noopener">{children}</a> : <>{children}</>
}

export function Markdown({ text }: { text: string }) {
  return <div className="md" dangerouslySetInnerHTML={{ __html: DOMPurify.sanitize(marked.parse(text, { async: false }), { FORBID_TAGS: ['img', 'style', 'form'] }) }} />
}

/** Horizontal bars for one measure, with the value next to each bar. */
export function Bars({ rows, label }: { rows: Count[]; label: string }) {
  const max = Math.max(1, ...rows.map((r) => r[1]))
  return (
    <table className="bars"><caption>{label}</caption><tbody>
      {rows.map(([name, n]) => <tr key={name} title={`${name}: ${n}`}><th scope="row">{name}</th><td><i style={{ width: `${(n / max) * 100}%` }} /></td><td className="num">{n}</td></tr>)}
    </tbody></table>
  )
}

/** Number of posts over time. */
export function Columns({ rows, label }: { rows: Count[]; label: string }) {
  const max = Math.max(1, ...rows.map((r) => r[1]))
  if (!rows.length) return null
  return (
    <figure className="columns"><figcaption>{label}, {tr('peak {n}', { n: max })}</figcaption>
      <div>{rows.map(([t, n]) => <span key={t} tabIndex={0} aria-label={`${t}: ${n}`} data-tip={`${t} · ${n}`}><i style={{ height: `${(n / max) * 100}%` }} /></span>)}</div>
      <p className="row between muted"><span>{rows[0][0]}</span><span>{rows.at(-1)![0]}</span></p>
    </figure>
  )
}
