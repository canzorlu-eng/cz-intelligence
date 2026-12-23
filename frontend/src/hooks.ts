import { useCallback, useEffect, useRef, useState } from 'react'

/** Tracks the pending and error state of an action. */
export function useAction() {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const run = useCallback(async <T,>(job: () => Promise<T>): Promise<T | undefined> => {
    setBusy(true)
    setError('')
    try { return await job() } catch (e) { setError(e instanceof Error ? e.message : String(e)) } finally { setBusy(false) }
  }, [])
  return { busy, error, run }
}

/** Loads data; with ms it repeats while the tab is visible. A late reply cannot overwrite a newer one. */
export function useLoad<T>(load: () => Promise<T>, deps: unknown[], ms?: number) {
  const [data, setData] = useState<T>()
  const [error, setError] = useState('')
  const turn = useRef(0)
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const reload = useCallback(async () => {
    const mine = ++turn.current
    try {
      const next = await load()
      if (mine === turn.current) { setData(next); setError('') }
    } catch (e) { if (mine === turn.current) setError(e instanceof Error ? e.message : String(e)) }
  }, deps)
  useEffect(() => {
    void reload()
    if (!ms) return
    const timer = setInterval(() => { if (!document.hidden) void reload() }, ms)
    return () => clearInterval(timer)
  }, [reload, ms])
  return { data, error, reload }
}
