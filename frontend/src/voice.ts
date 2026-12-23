import { speech, tr } from './i18n'
/** The browser's Web Speech API. In Chrome, recognition runs on Google's servers. */
type Recognition = { lang: string; onresult: (e: { results: { transcript: string }[][] }) => void; onerror: (e: { error: string }) => void; onend: () => void; start(): void; stop(): void }
const Ctor = (window as unknown as { webkitSpeechRecognition?: new () => Recognition }).webkitSpeechRecognition

export const canListen = Boolean(Ctor)

export function listen(onText: (text: string) => void, onEnd: (error?: string) => void): () => void {
  const rec = new Ctor!()
  let failed: string | undefined
  rec.lang = speech
  rec.onresult = (e) => onText(e.results[0][0].transcript)
  rec.onerror = (e) => { failed = e.error === 'not-allowed' ? tr('Microphone access was not allowed') : e.error === 'no-speech' ? tr('No speech detected') : tr('Speech recognition failed') }
  rec.onend = () => onEnd(failed)
  rec.start()
  return () => rec.stop()
}

export function speak(text: string) {
  speechSynthesis.cancel()
  const say = new SpeechSynthesisUtterance(text.replace(/\[[EK]\d+\]|[#*_`]/g, '').slice(0, 900))
  say.lang = speech
  speechSynthesis.speak(say)
}
