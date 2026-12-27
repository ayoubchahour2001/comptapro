import { useEffect, useState } from 'react'
import { useApp } from '../context/AppContext'

/** Dates de travail : reprennent la période de la barre supérieure, modifiables localement. */
export function usePeriod() {
  const { range, fiscalYear } = useApp()
  const [debut, setDebut] = useState(range?.debut ?? '')
  const [fin, setFin] = useState(range?.fin ?? '')
  useEffect(() => {
    setDebut(range?.debut ?? '')
    setFin(range?.fin ?? '')
  }, [range?.debut, range?.fin])
  return { debut, fin, setDebut, setFin, fiscalYear, label: range?.label }
}

export function PeriodFilter({ p }: { p: ReturnType<typeof usePeriod> }) {
  const { range } = useApp()
  const custom = range && (p.debut !== range.debut || p.fin !== range.fin)
  return (
    <div className="period-filter">
      <label className="inline">Du <input type="date" value={p.debut} min={p.fiscalYear?.date_debut} max={p.fiscalYear?.date_fin} onChange={(e) => p.setDebut(e.target.value)} /></label>
      <label className="inline">au <input type="date" value={p.fin} min={p.fiscalYear?.date_debut} max={p.fiscalYear?.date_fin} onChange={(e) => p.setFin(e.target.value)} /></label>
      {custom ? (
        <button className="btn btn-sm btn-ghost" onClick={() => { p.setDebut(range!.debut); p.setFin(range!.fin) }}>↺ {range!.label}</button>
      ) : (
        <span className="muted small">{range?.label}</span>
      )}
    </div>
  )
}

const MOIS = ['Janv.', 'Févr.', 'Mars', 'Avr.', 'Mai', 'Juin', 'Juil.', 'Août', 'Sept.', 'Oct.', 'Nov.', 'Déc.']
const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`

/** Onglets mois par mois de l'exercice (consultation des journaux). */
export function MonthTabs({ p }: { p: ReturnType<typeof usePeriod> }) {
  const fy = p.fiscalYear
  if (!fy) return null
  const months: { key: string; label: string; debut: string; fin: string }[] = []
  const start = new Date(fy.date_debut + 'T00:00:00')
  const end = new Date(fy.date_fin + 'T00:00:00')
  for (let d = new Date(start.getFullYear(), start.getMonth(), 1); d <= end && months.length < 24; d = new Date(d.getFullYear(), d.getMonth() + 1, 1)) {
    const last = new Date(d.getFullYear(), d.getMonth() + 1, 0)
    months.push({
      key: iso(d), label: `${MOIS[d.getMonth()]}${start.getFullYear() !== end.getFullYear() || d.getFullYear() !== start.getFullYear() ? ' ' + String(d.getFullYear()).slice(2) : ''}`,
      debut: iso(d < start ? start : d), fin: iso(last > end ? end : last),
    })
  }
  const whole = p.debut === fy.date_debut && p.fin === fy.date_fin
  return (
    <div className="month-tabs" role="tablist" aria-label="Mois de l'exercice">
      <button className={whole ? 'on' : ''} onClick={() => { p.setDebut(fy.date_debut); p.setFin(fy.date_fin) }}>Exercice {fy.code}</button>
      {months.map((m) => (
        <button key={m.key} className={p.debut === m.debut && p.fin === m.fin ? 'on' : ''} onClick={() => { p.setDebut(m.debut); p.setFin(m.fin) }}>{m.label}</button>
      ))}
    </div>
  )
}
