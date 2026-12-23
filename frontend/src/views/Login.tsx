import { useState, type FormEvent } from 'react'
import { post } from '../api'
import { LangSwitch } from '../App'
import { ErrorNote } from '../components/ui'
import { tr } from '../i18n'
import { useAction } from '../hooks'

export function Login({ onDone }: { onDone: () => void }) {
  const [password, setPassword] = useState('')
  const { busy, error, run } = useAction()
  const submit = (e: FormEvent) => { e.preventDefault(); void run(async () => { await post('/login', { password }); onDone() }) }
  return (
    <main className="login"><form onSubmit={submit}>
      <div className="row between"><h1>CZ Intelligence</h1><LangSwitch /></div>
      <label>{tr('Admin password')}<input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" autoFocus required /></label>
      <button className="primary" disabled={busy}>{tr('Sign in')}</button>
      <ErrorNote text={error} />
      <p className="muted">{tr('The password is in the .env file. To see it, run')} <code>make password</code></p>
    </form></main>
  )
}
