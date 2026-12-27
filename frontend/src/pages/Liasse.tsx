/**
 * Liasse fiscale (modèle normal) présentée comme le classeur Excel de la liasse :
 * une feuille par tableau (ACTIF, PASSIF, CPC, T04…) avec onglets en bas,
 * bandeau « Tableau n° / société / exercice clos le », en-têtes à deux niveaux,
 * libellés de section écrits lettre par lettre, cases sans objet hachurées.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api, download } from '../api'
import { Badge, Loading, useToast } from '../components/ui'
import { useApp } from '../context/AppContext'
import { formatMontant, parseMontant } from '../format'

type Cell = string | number | null
interface Ligne { c?: Cell[]; s?: string; bloc?: string; v?: string }
interface Bloc { titre: string; colonnes: string[]; types: ('texte' | 'montant')[]; lignes: string[][]; positions?: number[] }
interface Colonne { label: string; court?: string; type: 'montant' | 'texte' }
interface Tableau {
  code: string; numero: number; ref: string; titre: string; mode: 'auto' | 'manuel' | 'mixte'; note?: string
  onglet: string; exercice_clos: string; identifiant_fiscal: string
  colonnes: Colonne[]
  entetes?: { label: string; de: number; a: number }[]
  lignes: Ligne[]
  blocs?: Record<string, Bloc>
  controle?: { equilibre: boolean; ecart: string | number }
}

const NATURE: Record<string, { label: string; tone: 'ok' | 'warn' | 'info' }> = {
  auto: { label: 'Calculé', tone: 'ok' },
  mixte: { label: 'Calculé + à compléter', tone: 'info' },
  manuel: { label: 'À compléter', tone: 'warn' },
}
const DETAIL_ETOILE = new Set(['T1', 'T2', 'T3', 'T4'])

const num = (v: Cell) => {
  if (v === null || v === '' || v === undefined) return ''
  const n = typeof v === 'number' ? v : Number(v)
  return Number.isNaN(n) ? String(v) : formatMontant(n)
}

/** Colonne « Réf. » masquée quand chaque référence figure déjà dans le libellé « … (A) ». */
function dropRef(t: Tableau) {
  if (t.colonnes.length < 2 || !t.colonnes[0].label.startsWith('Réf') || t.colonnes[1].type !== 'texte') return false
  return t.lignes.every((l) => {
    const r = String(l.c?.[0] ?? '').trim()
    return !r || String(l.c?.[1] ?? '').includes(`(${r})`)
  })
}

/** Libellé vertical lettre par lettre, centré sur le groupe de lignes. */
function lettres(label: string, n: number): string[] | null {
  const mots = label.toUpperCase().split(/\s+/)
  let seq = [...mots.join(' ')]
  if (seq.length > n) seq = [...mots.join('')]
  if (seq.length > n) return null
  const pad = Math.floor((n - seq.length) / 2)
  return [...Array(pad).fill(''), ...seq, ...Array(n - seq.length - pad).fill('')]
}

export default function Liasse() {
  const { fiscalYear, company, can } = useApp()
  const toast = useToast()
  const [tables, setTables] = useState<Tableau[] | null>(null)
  const [code, setCode] = useState<string>(() => { try { return localStorage.getItem('compta.liasse.code') ?? 'T1' } catch { return 'T1' } })
  const [busy, setBusy] = useState('')
  const tabsRef = useRef<HTMLDivElement>(null)

  const load = useCallback(() => {
    if (!fiscalYear) return
    setTables(null)
    api<{ tableaux: Tableau[] }>('/etats/liasse/', { params: { fiscal_year: fiscalYear.id } })
      .then((r) => setTables(r.tableaux)).catch((e) => toast.error(e))
  }, [fiscalYear]) // eslint-disable-line
  useEffect(load, [load])

  const t = useMemo(() => tables?.find((x) => x.code === code) ?? tables?.[1] ?? null, [tables, code])
  const pick = (c: string) => {
    setCode(c)
    try { localStorage.setItem('compta.liasse.code', c) } catch { /* */ }
  }
  useEffect(() => { tabsRef.current?.querySelector('.on')?.scrollIntoView({ block: 'nearest', inline: 'nearest' }) }, [t?.code])

  const exporter = async (fmt: 'xlsx' | 'pdf', seul = false) => {
    if (!fiscalYear) return
    setBusy(fmt + (seul ? '1' : ''))
    try {
      await download('/etats/liasse/', { fiscal_year: fiscalYear.id, export: fmt, tableau: seul && t ? t.code : undefined })
    } catch (e) {
      toast.error(e)
    } finally {
      setBusy('')
    }
  }

  if (!fiscalYear) return <p className="empty">Choisissez un exercice.</p>
  const idx = tables && t ? tables.findIndex((x) => x.code === t.code) : -1

  return (
    <div className="lx">
      <div className="lx-bar">
        <div className="lx-bar-title">
          <strong>Liasse fiscale {fiscalYear.code}</strong>
          <span className="muted small">Modèle normal — tableaux n°1 à n°28 · à faire valider par l'expert-comptable</span>
        </div>
        {t && (
          <select className="compact lx-goto" value={t.code} onChange={(e) => pick(e.target.value)} aria-label="Aller au tableau">
            {tables!.map((x) => <option key={x.code} value={x.code}>{x.onglet} — {x.titre}</option>)}
          </select>
        )}
        <div className="row-gap">
          {t && <Badge tone={NATURE[t.mode].tone}>{NATURE[t.mode].label}</Badge>}
          {t?.controle && (t.controle.equilibre ? <Badge tone="ok">✓ Actif = Passif</Badge> : <Badge tone="danger">Écart {formatMontant(t.controle.ecart)}</Badge>)}
          <span className="lx-sep" />
          <button className="btn btn-sm" disabled={!!busy || !t} onClick={() => exporter('xlsx', true)} title="Cette feuille en Excel">Feuille Excel</button>
          <button className="btn btn-sm" disabled={!!busy || !t} onClick={() => exporter('pdf', true)} title="Cette feuille en PDF">Feuille PDF</button>
          <button className="btn btn-sm btn-primary" disabled={!!busy} onClick={() => exporter('xlsx')}>{busy === 'xlsx' ? '…' : '⬇ Liasse Excel'}</button>
          <button className="btn btn-sm btn-primary" disabled={!!busy} onClick={() => exporter('pdf')}>{busy === 'pdf' ? '…' : '⬇ Liasse PDF'}</button>
        </div>
      </div>

      {!tables ? <Loading /> : t && (
        <div className="lx-book">
          <div className="lx-scroll">
            <Feuille key={t.code + fiscalYear.id} t={t} societe={company?.raison_sociale ?? ''}
              editable={can('liasse.saisir') && fiscalYear.statut !== 'cloture'}
              onSaved={(nt) => setTables((ts) => ts?.map((x) => (x.code === nt.code ? nt : x)) ?? ts)} />
          </div>
          <div className="lx-tabs" ref={tabsRef} role="tablist">
            <button className="lx-nav" disabled={idx <= 0} onClick={() => pick(tables[idx - 1].code)} title="Feuille précédente">◀</button>
            <button className="lx-nav" disabled={idx >= tables.length - 1} onClick={() => pick(tables[idx + 1].code)} title="Feuille suivante">▶</button>
            {tables.map((x) => (
              <button key={x.code} role="tab" aria-selected={x.code === t.code} className={`lx-tab ${x.mode}${x.code === t.code ? ' on' : ''}`}
                title={`${x.numero ? `Tableau n°${x.numero} — ` : ''}${x.titre}`} onClick={() => pick(x.code)}>
                {x.onglet}
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}

function Feuille({ t, societe, editable, onSaved }: { t: Tableau; societe: string; editable: boolean; onSaved: (t: Tableau) => void }) {
  const { fiscalYear } = useApp()
  const toast = useToast()
  const [blocs, setBlocs] = useState<Record<string, Bloc>>(() => structuredClone(t.blocs ?? {}))
  const [dirty, setDirty] = useState(false)
  const [saving, setSaving] = useState(false)

  const drop = dropRef(t)
  const keep = t.colonnes.map((_, i) => i).filter((i) => !(drop && i === 0))
  const desig = keep.includes(1) && t.colonnes[1].type === 'texte' ? 1 : keep[0]
  const hasV = t.lignes.some((l) => l.v)

  // lettres verticales par ligne
  const vletters = useMemo(() => {
    const out: (string | { rot: string; span: number } | null)[] = t.lignes.map(() => '')
    let i = 0
    while (i < t.lignes.length) {
      const v = t.lignes[i].v
      let j = i
      while (j + 1 < t.lignes.length && t.lignes[j + 1].v === v && v) j++
      if (v) {
        const seq = lettres(v, j - i + 1)
        if (seq) seq.forEach((ch, k) => { out[i + k] = ch })
        else { out[i] = { rot: v, span: j - i + 1 }; for (let k = i + 1; k <= j; k++) out[k] = null }
      }
      i = j + 1
    }
    return out
  }, [t.lignes])
  const groupStart = useMemo(() => t.lignes.map((l, i) => i === 0 || (!!l.v && l.v !== t.lignes[i - 1].v)), [t.lignes])

  const setCell = (k: string, i: number, j: number, v: string) => {
    setBlocs((b) => ({ ...b, [k]: { ...b[k], lignes: b[k].lignes.map((r, x) => (x === i ? r.map((c, y) => (y === j ? v : c)) : r)) } }))
    setDirty(true)
  }
  const addRow = (k: string) => {
    setBlocs((b) => ({ ...b, [k]: { ...b[k], lignes: [...b[k].lignes, b[k].colonnes.map(() => '')] } }))
    setDirty(true)
  }
  const delRow = (k: string, i: number) => {
    setBlocs((b) => ({ ...b, [k]: { ...b[k], lignes: b[k].lignes.filter((_, x) => x !== i) } }))
    setDirty(true)
  }
  const save = async () => {
    if (!fiscalYear) return
    for (const b of Object.values(blocs)) {
      for (const r of b.lignes) {
        for (let j = 0; j < r.length; j++) {
          if (b.types[j] === 'montant' && r[j].trim() && parseMontant(r[j]) === null) {
            toast.error(`Montant invalide : « ${r[j]} » (${b.titre || t.titre}).`)
            return
          }
        }
      }
    }
    setSaving(true)
    try {
      const data = Object.fromEntries(Object.entries(blocs).map(([k, b]) => [k, b.lignes.filter((r) => r.some((c) => c.trim()))]))
      const nt = await api<Tableau>('/etats/liasse/saisie/', { method: 'PUT', body: { fiscal_year: fiscalYear.id, code: t.code, data } })
      toast.ok(`${t.onglet} enregistré.`)
      setDirty(false)
      onSaved({ ...t, ...nt })
      setBlocs(structuredClone(nt.blocs ?? {}))
    } catch (e) {
      toast.error(e)
    } finally {
      setSaving(false)
    }
  }

  const ent = t.entetes ?? []
  const covered = new Set<number>()
  ent.forEach((e) => { for (let i = e.de; i <= e.a; i++) covered.add(i) })
  const lab = (i: number) => t.colonnes[i].court ?? t.colonnes[i].label

  const renderBloc = (k: string, ri: number) => {
    const b = blocs[k]
    if (!b) return null
    return (
      <tr key={'bloc-' + k + ri} className="lx-bloc">
        {hasV && <td className="lx-v" />}
        <td colSpan={keep.length}>
          <div className="lx-bloc-box">
            {b.titre && <div className="lx-bloc-title">{b.titre}</div>}
            <table className="lx-bloc-table">
              <thead><tr>{b.colonnes.map((c, j) => <th key={j}>{c}</th>)}{editable && <th style={{ width: 26 }} />}</tr></thead>
              <tbody>
                {b.lignes.map((r, i) => (
                  <tr key={i}>
                    {r.map((c, j) => (
                      <td key={j} className={b.types[j] === 'montant' ? 'num' : ''}>
                        {editable
                          ? (b.types[j] === 'montant'
                            ? <input className="num" inputMode="decimal" value={c} onChange={(e) => setCell(k, i, j, e.target.value)}
                                onBlur={(e) => { const v = parseMontant(e.target.value); if (v !== null) setCell(k, i, j, formatMontant(v)) }} />
                            : <input value={c} onChange={(e) => setCell(k, i, j, e.target.value)} />)
                          : (b.types[j] === 'montant' ? num(parseMontant(c) ?? c) : c)}
                      </td>
                    ))}
                    {editable && <td><button className="icon-btn" title="Supprimer la ligne" onClick={() => delRow(k, i)}>×</button></td>}
                  </tr>
                ))}
                {!b.lignes.length && <tr><td colSpan={b.colonnes.length + 1} className="muted small">Aucune ligne — à compléter.</td></tr>}
              </tbody>
            </table>
            {editable && <button className="btn btn-sm" onClick={() => addRow(k)}>+ Ajouter une ligne</button>}
          </div>
        </td>
      </tr>
    )
  }

  return (
    <div className="lx-sheet">
      <div className="lx-head">
        <div className="lx-head-row lx-top">
          <b>{t.numero ? `Tableau n°${t.numero}` : 'Pièce annexe'}</b>
          <b className="lx-if">IF : {t.identifiant_fiscal || <span className="cell-warn">à renseigner (fiche société)</span>}</b>
          <b>{societe}</b>
        </div>
        <h2 className="lx-title">{t.titre.toUpperCase()}</h2>
        <div className="lx-head-row">
          <span />
          <b className="lx-modele">({['T1', 'T2', 'T3'].includes(t.code) ? '' : `${t.ref} — `}modèle normal)</b>
          <span><b>Exercice clos le :</b> {t.exercice_clos}</span>
        </div>
      </div>
      <table className="lx-grid">
        <colgroup>
          {hasV && <col style={{ width: 26 }} />}
          {keep.map((i) => <col key={i} style={{ width: t.colonnes[i].type === 'montant' ? 128 : i === desig ? undefined : t.colonnes[i].label.startsWith('Réf') ? 46 : 200 }} />)}
        </colgroup>
        <thead>
          {ent.length > 0 && (
            <tr>
              {hasV && <th rowSpan={2} className="lx-v" />}
              {keep.map((i) => {
                const e = ent.find((x) => x.de === i)
                if (e) return <th key={i} colSpan={keep.filter((k) => k >= e.de && k <= e.a).length}>{e.label}</th>
                if (covered.has(i)) return null
                return <th key={i} rowSpan={2}>{lab(i)}</th>
              })}
            </tr>
          )}
          <tr>
            {!ent.length && hasV && <th className="lx-v" />}
            {keep.filter((i) => !ent.length || covered.has(i)).map((i) => <th key={i}>{lab(i)}</th>)}
          </tr>
        </thead>
        <tbody>
          {t.lignes.map((l, ri) => {
            if (l.bloc) return renderBloc(l.bloc, ri)
            const ref = String(l.c?.[0] ?? '').trim()
            const head = l.s === 'section' || (l.s === 'sub' && (!!ref || String(l.c?.[desig] ?? '') === String(l.c?.[desig] ?? '').toUpperCase()))
            const vl = vletters[ri]
            return (
              <tr key={ri} className={`${l.s ? 'lx-' + l.s : ''}${groupStart[ri] && ri > 0 ? ' lx-gtop' : ''}${head ? ' lx-head-line' : ''}`}>
                {hasV && vl !== null && (
                  typeof vl === 'object'
                    ? <td className="lx-v" rowSpan={vl.span}><span className="lx-rot">{vl.rot.toUpperCase()}</span></td>
                    : <td className="lx-v">{vl}</td>
                )}
                {keep.map((i) => {
                  const v = l.c?.[i]
                  if (v === null) return <td key={i} className="lx-na" aria-label="sans objet" />
                  if (t.colonnes[i].type === 'montant') return <td key={i} className="num">{typeof v === 'number' || (typeof v === 'string' && v !== '' && !Number.isNaN(Number(v))) ? num(v) : v}</td>
                  let txt = v === undefined || v === '' ? '' : String(v)
                  if (i === desig && txt && !l.s && DETAIL_ETOILE.has(t.code)) txt = '* ' + txt
                  return <td key={i} className={i === desig ? 'lx-lib' : ''}>{txt}</td>
                })}
              </tr>
            )
          })}
        </tbody>
      </table>
      {t.note && <p className="lx-note">{t.note}</p>}
      {editable && Object.keys(blocs).length > 0 && (
        <div className="lx-save">
          {dirty && <span className="muted small">Modifications non enregistrées</span>}
          <button className="btn btn-primary" disabled={saving || !dirty} onClick={save}>{saving ? 'Enregistrement…' : 'Enregistrer la feuille'}</button>
        </div>
      )}
    </div>
  )
}
