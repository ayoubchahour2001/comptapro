/** Graphiques SVG légers (aucune dépendance) : barres groupées, anneau, jauge, aire. */
import { useState, type ReactNode } from 'react'
import { formatMontant } from '../format'

export const PALETTE = ['#6d7dff', '#ff4f7f', '#22c98a', '#f6bd16', '#3cc8ff', '#a678ff', '#ff7a45', '#14b8a6']

function Tip({ tip }: { tip: { x: number; y: number; content: ReactNode } | null }) {
  if (!tip) return null
  return <div className="chart-tip" style={{ left: tip.x + 14, top: tip.y - 10 }}>{tip.content}</div>
}

function niceMax(v: number) {
  if (v <= 0) return 1
  const p = Math.pow(10, Math.floor(Math.log10(v)))
  const n = v / p
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10) * p
}
const short = (v: number) => (Math.abs(v) >= 1e6 ? `${(v / 1e6).toFixed(1).replace('.', ',')} M` : Math.abs(v) >= 1e3 ? `${Math.round(v / 1e3)} k` : `${Math.round(v)}`)

/** Barres groupées (ex. produits / charges par mois). */
export function BarChart({ labels, series, height = 240 }: {
  labels: string[]
  series: { name: string; color: [string, string]; values: number[] }[]
  height?: number
}) {
  const [tip, setTip] = useState<{ x: number; y: number; content: ReactNode } | null>(null)
  const W = 640, H = height, L = 46, B = 26, T = 10
  const max = niceMax(Math.max(1, ...series.flatMap((s) => s.values)))
  const n = Math.max(1, labels.length)
  const slot = (W - L - 8) / n
  const bw = Math.min(16, (slot * 0.72) / series.length)
  const y = (v: number) => T + (H - T - B) * (1 - Math.max(0, v) / max)
  return (
    <div onMouseLeave={() => setTip(null)}>
      <svg viewBox={`0 0 ${W} ${H}`} className="svg-chart" role="img" aria-label="Graphique en barres">
        <defs>
          {series.map((s, i) => (
            <linearGradient key={i} id={`bg${i}`} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor={s.color[0]} /><stop offset="100%" stopColor={s.color[1]} />
            </linearGradient>
          ))}
        </defs>
        <g className="grid">
          {[0, 0.25, 0.5, 0.75, 1].map((f) => (
            <g key={f}>
              <line x1={L} x2={W - 4} y1={y(max * f)} y2={y(max * f)} />
              <text x={L - 8} y={y(max * f) + 4} textAnchor="end">{short(max * f)}</text>
            </g>
          ))}
        </g>
        {labels.map((lab, i) => {
          const x0 = L + slot * i + (slot - bw * series.length - 3 * (series.length - 1)) / 2
          return (
            <g key={lab + i}>
              {series.map((s, k) => {
                const v = s.values[i] ?? 0
                const yy = y(v)
                return (
                  <rect key={k} className="cbar" x={x0 + k * (bw + 3)} y={yy} width={bw} height={Math.max(0, H - B - yy)} rx={Math.min(5, bw / 2)}
                    fill={`url(#bg${k})`}
                    onMouseMove={(e) => setTip({ x: e.clientX, y: e.clientY, content: <>{lab}<br />{series.map((ss) => <div key={ss.name}><span style={{ color: ss.color[0] }}>●</span> {ss.name} : <b>{formatMontant(ss.values[i] ?? 0)}</b></div>)}</> })} />
                )
              })}
              <text x={L + slot * i + slot / 2} y={H - 8} textAnchor="middle">{lab}</text>
            </g>
          )
        })}
      </svg>
      <Tip tip={tip} />
    </div>
  )
}

/** Anneau de répartition. */
export function Donut({ items, center, sub, size = 190 }: {
  items: { label: string; value: number }[]
  center: string
  sub?: string
  size?: number
}) {
  const [tip, setTip] = useState<{ x: number; y: number; content: ReactNode } | null>(null)
  const total = items.reduce((s, i) => s + Math.max(0, i.value), 0) || 1
  const r = 70, c = 2 * Math.PI * r
  let acc = 0
  return (
    <div className="donut-wrap" onMouseLeave={() => setTip(null)}>
      <svg viewBox="0 0 200 200" width={size} height={size} style={{ width: size, height: size }} className="svg-chart" role="img" aria-label="Répartition">
        <circle cx="100" cy="100" r={r} fill="none" stroke="var(--soft)" strokeWidth="26" />
        {items.map((it, i) => {
          const frac = Math.max(0, it.value) / total
          const dash = Math.max(0, frac * c - 3)
          const el = (
            <circle key={it.label} cx="100" cy="100" r={r} fill="none" stroke={PALETTE[i % PALETTE.length]} strokeWidth="26"
              strokeDasharray={`${dash} ${c - dash}`} strokeDashoffset={-acc * c} transform="rotate(-90 100 100)" strokeLinecap="butt"
              style={{ cursor: 'pointer' }}
              onMouseMove={(e) => setTip({ x: e.clientX, y: e.clientY, content: <>{it.label}<br /><b>{formatMontant(it.value)}</b> · {(frac * 100).toFixed(1).replace('.', ',')} %</> })} />
          )
          acc += frac
          return el
        })}
        <text x="100" y="98" textAnchor="middle" className="donut-center">{center}</text>
        {sub && <text x="100" y="118" textAnchor="middle">{sub}</text>}
      </svg>
      <div className="donut-legend">
        {items.map((it, i) => (
          <div key={it.label}>
            <i style={{ background: PALETTE[i % PALETTE.length] }} />
            <span title={it.label}>{it.label}</span>
            <b>{((Math.max(0, it.value) / total) * 100).toFixed(0)} %</b>
          </div>
        ))}
      </div>
      <Tip tip={tip} />
    </div>
  )
}

/** Jauge circulaire (ex. avancement de l'exercice). */
export function Ring({ value, label, color = '#6d7dff', size = 120 }: { value: number; label: string; color?: string; size?: number }) {
  const r = 46, c = 2 * Math.PI * r
  const v = Math.max(0, Math.min(100, value))
  return (
    <svg viewBox="0 0 120 120" width={size} height={size} style={{ width: size, height: size, flex: "none" }} className="svg-chart" role="img" aria-label={label}>
      <circle cx="60" cy="60" r={r} fill="none" stroke="var(--soft)" strokeWidth="11" />
      <circle cx="60" cy="60" r={r} fill="none" stroke={color} strokeWidth="11" strokeLinecap="round"
        strokeDasharray={`${(v / 100) * c} ${c}`} transform="rotate(-90 60 60)" />
      <text x="60" y="64" textAnchor="middle" className="donut-center" style={{ fontSize: 20 }}>{Math.round(v)} %</text>
    </svg>
  )
}

/** Courbe en aire (ex. résultat cumulé). */
export function AreaChart({ labels, values, color = ['#a678ff', '#6b4cf0'], height = 170 }: {
  labels: string[]; values: number[]; color?: [string, string]; height?: number
}) {
  const [tip, setTip] = useState<{ x: number; y: number; content: ReactNode } | null>(null)
  const W = 1100, H = height, L = 46, B = 24, T = 12
  const lo = Math.min(0, ...values), hi = niceMax(Math.max(1, ...values))
  const n = Math.max(2, values.length)
  const x = (i: number) => L + ((W - L - 12) * i) / (n - 1)
  const y = (v: number) => T + (H - T - B) * (1 - (v - lo) / (hi - lo || 1))
  const pts = values.map((v, i) => `${x(i)},${y(v)}`).join(' ')
  const id = `ag${color[0].replace('#', '')}`
  return (
    <div onMouseLeave={() => setTip(null)}>
      <svg viewBox={`0 0 ${W} ${H}`} className="svg-chart" role="img" aria-label="Courbe">
        <defs>
          <linearGradient id={id} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={color[0]} stopOpacity=".55" /><stop offset="100%" stopColor={color[1]} stopOpacity=".05" />
          </linearGradient>
        </defs>
        <g className="grid">
          {[0, 0.5, 1].map((f) => {
            const v = lo + (hi - lo) * f
            return <g key={f}><line x1={L} x2={W - 4} y1={y(v)} y2={y(v)} /><text x={L - 8} y={y(v) + 4} textAnchor="end">{short(v)}</text></g>
          })}
        </g>
        {values.length > 0 && <polygon points={`${x(0)},${y(Math.max(lo, 0))} ${pts} ${x(values.length - 1)},${y(Math.max(lo, 0))}`} fill={`url(#${id})`} />}
        <polyline points={pts} fill="none" stroke={color[0]} strokeWidth="2.5" strokeLinejoin="round" />
        {values.map((v, i) => (
          <circle key={i} cx={x(i)} cy={y(v)} r="4.5" fill="var(--card)" stroke={color[0]} strokeWidth="2.5" style={{ cursor: 'pointer' }}
            onMouseMove={(e) => setTip({ x: e.clientX, y: e.clientY, content: <>{labels[i]}<br /><b>{formatMontant(v)}</b></> })} />
        ))}
        {labels.map((l, i) => <text key={i} x={x(i)} y={H - 6} textAnchor="middle">{l}</text>)}
      </svg>
      <Tip tip={tip} />
    </div>
  )
}
