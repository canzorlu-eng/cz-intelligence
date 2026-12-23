import { TR, TR_LABELS } from './locale.tr'

export type Lang = 'en' | 'tr'
const KEY = 'cz:lang'

export const lang: Lang = localStorage.getItem(KEY) === 'tr' ? 'tr' : 'en'
export const locale = lang === 'tr' ? 'tr-TR' : 'en-GB'
export const speech = lang === 'tr' ? 'tr-TR' : 'en-US'
document.documentElement.lang = lang

/** shortcut: reloads the page, so unsaved form input is lost; move to a context if switching becomes frequent. */
export function setLang(next: Lang) {
  if (next === lang) return
  localStorage.setItem(KEY, next)
  location.reload()
}

export function tr(text: keyof typeof TR, values: object = {}): string {
  const out: string = lang === 'tr' ? TR[text] : text
  return out.replace(/\{(\w+)\}/g, (all, name) => String((values as Record<string, unknown>)[name] ?? all))
}

export const label = (value: string) => (lang === 'tr' && TR_LABELS[value]) || value
