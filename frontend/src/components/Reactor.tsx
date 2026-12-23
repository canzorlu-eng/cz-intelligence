import type { Feed } from '../api'

const R = 48
const LEN = 2 * Math.PI * R

/** Ring around the globe: each segment is a live feed. It spins while the assistant works. */
export function Reactor({ feeds, thinking }: { feeds: [string, Feed | undefined][]; thinking: boolean }) {
  const part = LEN / Math.max(1, feeds.length)
  return (
    <svg className={`reactor ${thinking ? 'thinking' : ''}`} viewBox="0 0 100 100" aria-hidden="true">
      <g className="ring">{feeds.map(([name, f], i) => (
        <circle key={name} cx="50" cy="50" r={R} className={!f ? 'idle' : f.error ? 'bad' : 'ok'} strokeDasharray={`${part - 5} ${LEN - part + 5}`} strokeDashoffset={-i * part} />))}</g>
      <circle className="ticks" cx="50" cy="50" r="45.6" />
    </svg>
  )
}
