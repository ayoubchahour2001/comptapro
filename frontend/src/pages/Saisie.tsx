import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { ApiError, api, type Paginated } from '../api'
import { Badge, Confirm, PageHeader, useToast } from '../components/ui'
import { useApp } from '../context/AppContext'
import { formatDate, formatMontant, parseMontant } from '../format'
import AccountPicker from '../components/AccountPicker'
import type { CompteSaisie, Ecriture, Journal } from '../types'

interface Row {
  key: number
  compte: string
  libelle: string
  piece: string
  debit: string
  credit: string
  echeance: string
}
interface Draft {
  key: number
  id: number | null
  statut: 'nouvelle' | 'brouillard' | 'validee'
  journal: number | ''
  date: string
  numero_piece: string
  pieceTouched: boolean
  reference: string
  libelle: string
  rows: Row[]
  errors: string[]
  warnings: string[]
  readOnly: boolean
  cloture?: boolean
}

let seq = 1
const emptyRow = (): Row => ({ key: seq++, compte: '', libelle: '', piece: '', debit: '', credit: '', echeance: '' })

function today() {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

const n = (s: string) => parseMontant(s) ?? 0
const round2 = (x: number) => Math.round(x * 100) / 100
const fmtInput = (s: string) => {
  const v = parseMontant(s)
  return v === null ? '' : formatMontant(v)
}

export default function Saisie() {
  const { company, fiscalYear, can, range } = useApp()
  const toast = useToast()
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const [journals, setJournals] = useState<Journal[]>([])
  const [comptes, setComptes] = useState<CompteSaisie[]>([])
  const byNumero = useMemo(() => new Map(comptes.map((c) => [c.numero.toUpperCase(), c])), [comptes])
  const byId = useMemo(() => new Map(comptes.map((c) => [c.id, c])), [comptes])

  const defaultDate = useCallback(() => {
    const t = today()
    if (fiscalYear && t >= fiscalYear.date_debut && t <= fiscalYear.date_fin) return t
    return range?.debut ?? fiscalYear?.date_debut ?? t
  }, [fiscalYear, range])

  const newDraft = useCallback((journal: number | '' = ''): Draft => ({
    key: seq++, id: null, statut: 'nouvelle', journal, date: defaultDate(), numero_piece: '', pieceTouched: false,
    reference: '', libelle: '', rows: [emptyRow(), emptyRow()], errors: [], warnings: [], readOnly: false,
  }), [defaultDate])

  const [tabs, setTabs] = useState<Draft[]>(() => [newDraft()])
  const [active, setActive] = useState(0)
  const [recent, setRecent] = useState<Ecriture[]>([])
  const [busy, setBusy] = useState(false)
  const [confirmDelete, setConfirmDelete] = useState(false)
  const [extourne, setExtourne] = useState(false)
  const firstCell = useRef<HTMLInputElement | null>(null)
  const d = tabs[Math.min(active, tabs.length - 1)]

  const [autoLib, setAutoLib] = useState<boolean>(() => {
    try { return localStorage.getItem('compta.saisie.autolib') !== '0' } catch { return true }
  })
  const toggleAutoLib = (v: boolean) => {
    setAutoLib(v)
    try { localStorage.setItem('compta.saisie.autolib', v ? '1' : '0') } catch { /* */ }
  }
  const loadComptes = useCallback(() => api<CompteSaisie[]>('/ecritures/comptes/').then(setComptes), [])

  const update = (patch: Partial<Draft>) => setTabs((ts) => ts.map((t, i) => (i === active ? { ...t, ...patch } : t)))
  const updateRow = (key: number, patch: Partial<Row>) => update({ rows: d.rows.map((r) => (r.key === key ? { ...r, ...patch } : r)) })

  useEffect(() => {
    api<Journal[]>('/journals/', { params: { actif: 1 } }).then((js) => {
      const usable = js.filter((j) => j.type_journal !== 'anouveaux')
      setJournals(usable)
      let last = 0
      try { last = Number(localStorage.getItem(`compta.saisie.journal.${company?.id}`)) } catch { /* */ }
      const def = usable.find((j) => j.id === last)?.id ?? usable.find((j) => j.code === 'VE')?.id ?? usable[0]?.id ?? ''
      setTabs((ts) => ts.map((t) => (t.journal ? t : { ...t, journal: def })))
    })
    loadComptes()
  }, [company?.id]) // eslint-disable-line

  // Ouverture d'une écriture existante : /saisie?id=123
  const loadEcriture = useCallback(async (id: number, inNewTab = false) => {
    const e = await api<Ecriture>(`/ecritures/${id}/`)
    const draft: Draft = {
      key: seq++, id: e.id, statut: e.statut, journal: e.journal, date: e.date, numero_piece: e.numero_piece,
      pieceTouched: true, reference: e.reference, libelle: e.libelle, errors: [], warnings: [],
      readOnly: e.statut === 'validee' || e.fiscal_year_cloture, cloture: e.fiscal_year_cloture,
      rows: e.lignes.map((l) => ({
        key: seq++, compte: l.aux_numero ?? l.compte_numero ?? '', libelle: l.libelle,
        piece: l.piece && l.piece !== e.numero_piece ? l.piece : '',
        debit: Number(l.debit) ? formatMontant(l.debit) : '', credit: Number(l.credit) ? formatMontant(l.credit) : '',
        echeance: l.echeance ?? '',
      })),
    }
    setTabs((ts) => {
      const existing = ts.findIndex((t) => t.id === e.id)
      if (existing >= 0) {
        setActive(existing)
        return ts.map((t, i) => (i === existing ? draft : t))
      }
      if (inNewTab || ts[active]?.id || ts[active]?.rows.some((r) => r.compte)) {
        setActive(ts.length)
        return [...ts, draft]
      }
      return ts.map((t, i) => (i === active ? draft : t))
    })
  }, [active])

  useEffect(() => {
    const id = Number(params.get('id'))
    if (id) {
      loadEcriture(id).catch((e) => toast.error(e))
      setParams({}, { replace: true })
    }
  }, [params]) // eslint-disable-line

  // Numéro de pièce proposé
  useEffect(() => {
    if (!d || d.pieceTouched || !d.journal || !d.date || d.readOnly) return
    api<{ numero_piece: string }>('/ecritures/prochaine-piece/', { params: { journal: d.journal, date: d.date } })
      .then((r) => setTabs((ts) => ts.map((t) => (t.key === d.key && !t.pieceTouched ? { ...t, numero_piece: r.numero_piece } : t))))
      .catch(() => undefined)
  }, [d?.journal, d?.date, d?.key]) // eslint-disable-line

  const loadRecent = useCallback(() => {
    if (!d?.journal || !fiscalYear) return
    api<Paginated<Ecriture>>('/ecritures/', { params: { journal: d.journal, fiscal_year: fiscalYear.id, page_size: 8 } })
      .then((r) => setRecent([...r.results].reverse()))
      .catch(() => undefined)
  }, [d?.journal, fiscalYear])
  useEffect(() => { loadRecent() }, [loadRecent])

  const totals = useMemo(() => {
    const td = round2(d.rows.reduce((s, r) => s + n(r.debit), 0))
    const tc = round2(d.rows.reduce((s, r) => s + n(r.credit), 0))
    const lines = d.rows.filter((r) => r.compte || n(r.debit) || n(r.credit)).length
    return { td, tc, diff: round2(td - tc), lines }
  }, [d.rows])
  const balanced = totals.td > 0 && totals.diff === 0

  const addRow = (focus = true) => {
    const r = emptyRow()
    const last = d.rows[d.rows.length - 1]
    r.libelle = autoLib ? (last?.libelle || d.libelle) : ''
    r.piece = autoLib ? (last?.piece ?? '') : ''
    if (totals.diff > 0) r.credit = formatMontant(totals.diff)
    if (totals.diff < 0) r.debit = formatMontant(-totals.diff)
    update({ rows: [...d.rows, r] })
    if (focus) setTimeout(() => document.querySelector<HTMLInputElement>(`[data-row="${r.key}"]`)?.focus(), 30)
  }

  /** Libellé automatique : la saisie d'un libellé se recopie sur les lignes suivantes vides ou identiques. */
  const setRowLibelle = (i: number, v: string) => {
    const old = d.rows[i].libelle
    update({ rows: d.rows.map((r, j) => (j === i || (autoLib && j > i && (r.libelle === '' || r.libelle === old)) ? { ...r, libelle: v } : r)) })
  }
  const setRowPiece = (i: number, v: string) => {
    const old = d.rows[i].piece
    update({ rows: d.rows.map((r, j) => (j === i || (autoLib && j > i && (r.piece === '' || r.piece === old)) ? { ...r, piece: v } : r)) })
  }

  const resolve = (txt: string): CompteSaisie | undefined => {
    const t = txt.trim()
    const k = (/^[\d\s.]+$/.test(t) ? t.replace(/[\s.]/g, '') : t.split(/\s|—/)[0]).toUpperCase()
    if (!k) return undefined
    const direct = byNumero.get(k)
    if (direct) return direct
    const L = company?.longueur_comptes
    if (L && /^\d+$/.test(k) && k.length < L) return byNumero.get(k.padEnd(L, '0'))
    return undefined
  }

  const save = async (valider: boolean) => {
    if (d.readOnly || !can('ecriture.saisir') || busy) return
    const errs: string[] = []
    const lignes = d.rows.filter((r) => r.compte || n(r.debit) || n(r.credit)).map((r, i) => {
      const c = resolve(r.compte)
      if (!c) errs.push(`Ligne ${i + 1} : compte « ${r.compte} » introuvable.`)
      return {
        compte: c && c.type === 'general' ? c.id : null,
        compte_auxiliaire: c && c.type === 'auxiliaire' ? c.id : null,
        libelle: r.libelle || d.libelle, piece: r.piece.trim(), debit: n(r.debit).toFixed(2), credit: n(r.credit).toFixed(2),
        echeance: r.echeance || null,
      }
    })
    if (errs.length) {
      update({ errors: errs, warnings: [] })
      return
    }
    setBusy(true)
    try {
      const body = { journal: d.journal, date: d.date, numero_piece: d.numero_piece, reference: d.reference, libelle: d.libelle, valider, lignes }
      const e = d.id
        ? await api<Ecriture>(`/ecritures/${d.id}/`, { method: 'PUT', body })
        : await api<Ecriture>('/ecritures/', { method: 'POST', body })
      toast.ok(`Écriture ${e.numero_piece} ${valider ? 'validée' : 'enregistrée en brouillard'}.`)
      loadRecent()
      if (e.avertissements?.length) toast.info(e.avertissements.join(' '))
      // Nouvelle écriture prête dans le même journal, même date
      setTabs((ts) => ts.map((t, i) => (i === active ? { ...newDraft(t.journal), date: t.date } : t)))
      setTimeout(() => firstCell.current?.focus(), 50)
    } catch (err) {
      const fields = err instanceof ApiError ? err.fields : {}
      const list = [...(fields.lignes ?? []), ...Object.entries(fields).filter(([k]) => k !== 'lignes').map(([k, v]) => `${k} : ${v.join(' ')}`)]
      update({ errors: list.length ? list : [err instanceof Error ? err.message : String(err)], warnings: [] })
    } finally {
      setBusy(false)
    }
  }

  const onKeyDown = (e: KeyboardEvent) => {
    if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
      e.preventDefault()
      save(can('ecriture.valider'))
    } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') {
      e.preventDefault()
      save(false)
    }
  }

  const journal = journals.find((j) => j.id === d.journal)
  const outOfYear = fiscalYear && d.date && (d.date < fiscalYear.date_debut || d.date > fiscalYear.date_fin)

  const ro = d.readOnly || !can('ecriture.saisir')
  return (
    <div onKeyDown={onKeyDown}>
      <PageHeader title="Saisie des écritures"
        subtitle={<>Total débit = Total crédit. <kbd>Entrée</kbd> sur le crédit ajoute une ligne équilibrée · <kbd>Ctrl</kbd>+<kbd>S</kbd> brouillard · <kbd>Ctrl</kbd>+<kbd>Entrée</kbd> {can('ecriture.valider') ? 'valider' : 'enregistrer'}</>}
        actions={<button className="btn" onClick={() => navigate('/journaux')}>Consulter les journaux</button>} />

      <div className="tabs">
        {tabs.map((t, i) => (
          <button key={t.key} className={`tab${i === active ? ' on' : ''}`} onClick={() => setActive(i)}>
            {t.id ? `${journals.find((j) => j.id === t.journal)?.code ?? ''} ${t.numero_piece}` : `Nouvelle ${i + 1}`}
            {t.statut === 'validee' && ' 🔒'}
            {tabs.length > 1 && <span className="tab-x" onClick={(e) => { e.stopPropagation(); setTabs(tabs.filter((_, j) => j !== i)); setActive(Math.max(0, i - 1)) }}>×</span>}
          </button>
        ))}
        <button className="tab tab-add" onClick={() => { setTabs([...tabs, newDraft(d.journal)]); setActive(tabs.length) }} title="Nouvel onglet de saisie">+</button>
      </div>

      <section className="card saisie">
        {ro && (
          <div className="alert alert-info">
            {!can('ecriture.saisir') ? 'Consultation seule : votre profil ne permet pas de saisir des écritures.' : d.cloture ? "Écriture d'un exercice clôturé : consultation seule." : <>Écriture validée : elle ne peut plus être modifiée. Pour la corriger, créez une <b>extourne</b> (écriture inverse) puis saisissez l'écriture correcte.</>}
          </div>
        )}
        <div className="saisie-head">
          <label className="field"><span>Journal</span>
            <select value={d.journal} disabled={ro} onChange={(e) => {
              update({ journal: Number(e.target.value), pieceTouched: d.id !== null })
              try { localStorage.setItem(`compta.saisie.journal.${company?.id}`, e.target.value) } catch { /* */ }
            }}>
              {journals.map((j) => <option key={j.id} value={j.id}>{j.code} — {j.libelle}</option>)}
            </select>
          </label>
          <label className="field"><span>Date</span>
            <input type="date" value={d.date} disabled={ro} min={fiscalYear?.date_debut} max={fiscalYear?.date_fin} onChange={(e) => update({ date: e.target.value })} />
          </label>
          <label className="field"><span>N° de pièce</span>
            <input className="mono" value={d.numero_piece} disabled={ro} onChange={(e) => update({ numero_piece: e.target.value, pieceTouched: true })} />
          </label>
          <label className="field"><span>Référence</span>
            <input value={d.reference} disabled={ro} placeholder="n° facture…" onChange={(e) => update({ reference: e.target.value })} />
          </label>
          <label className="field wide2"><span>Libellé de l'écriture</span>
            <input value={d.libelle} disabled={ro} onChange={(e) => update({ libelle: e.target.value, rows: autoLib ? d.rows.map((r) => (r.libelle === d.libelle ? { ...r, libelle: e.target.value } : r)) : d.rows })} />
          </label>
        </div>
        {outOfYear && <div className="alert alert-error">La date est en dehors de l'exercice {fiscalYear?.code} sélectionné ; elle sera rattachée à l'exercice qui la couvre.</div>}

        <div className="saisie-toolbar">
          <span className="muted small">Compte : tapez un numéro (ex. 4411 0003) ou un nom — <kbd>F2</kbd> pour modifier le compte</span>
          <label className="toggle" title="Recopier le libellé (et le n° de pièce) sur les lignes suivantes">
            <input type="checkbox" checked={autoLib} onChange={(e) => toggleAutoLib(e.target.checked)} />
            Libellé automatique
          </label>
        </div>
        <table className="table saisie-grid">
          <thead>
            <tr><th style={{ width: 36 }}>#</th><th style={{ width: 200 }}>Compte / tiers</th><th>Libellé</th><th style={{ width: 120 }}>N° pièce</th><th style={{ width: 140 }} className="right">Débit</th><th style={{ width: 140 }} className="right">Crédit</th><th style={{ width: 140 }}>Échéance</th><th style={{ width: 40 }} /></tr>
          </thead>
          <tbody>
            {d.rows.map((r, i) => {
              const c = resolve(r.compte)
              const coll = c?.type === 'general' && c.collectif
              return (
                <tr key={r.key}>
                  <td className="muted">{i + 1}</td>
                  <td>
                    <AccountPicker value={r.compte} comptes={comptes} resolve={resolve} disabled={ro}
                      inputRef={i === 0 ? firstCell : undefined} dataRow={r.key}
                      onChange={(v) => updateRow(r.key, { compte: v })}
                      onCreated={async () => { await loadComptes() }} />
                    <small className={`acc-hint${coll ? ' warn' : c ? ' name' : ''}`} title={c?.libelle}>
                      {c ? (coll ? `${c.libelle} — saisir plutôt un tiers` : c.type === 'auxiliaire' ? `${c.libelle} · ${byId.get(c.compte_collectif ?? 0)?.numero ?? ''}` : c.libelle) : r.compte ? 'Compte introuvable' : ''}
                    </small>
                  </td>
                  <td><input value={r.libelle} disabled={ro} placeholder={autoLib ? d.libelle : ''} onChange={(e) => setRowLibelle(i, e.target.value)} /></td>
                  <td><input className="mono" value={r.piece} disabled={ro} placeholder={d.numero_piece} title="N° de pièce de la ligne (facture…) — par défaut celui de l'écriture"
                    onChange={(e) => setRowPiece(i, e.target.value)} /></td>
                  <td><input className="num" inputMode="decimal" value={r.debit} disabled={ro}
                    onChange={(e) => updateRow(r.key, { debit: e.target.value, credit: e.target.value ? '' : r.credit })}
                    onBlur={(e) => updateRow(r.key, { debit: fmtInput(e.target.value) })} /></td>
                  <td><input className="num" inputMode="decimal" value={r.credit} disabled={ro}
                    onChange={(e) => updateRow(r.key, { credit: e.target.value, debit: e.target.value ? '' : r.debit })}
                    onBlur={(e) => updateRow(r.key, { credit: fmtInput(e.target.value) })}
                    onKeyDown={(e) => { if (e.key === 'Enter' && !e.ctrlKey && i === d.rows.length - 1) { e.preventDefault(); updateRow(r.key, { credit: fmtInput(r.credit) }); if (!balanced) addRow() } }} /></td>
                  <td><input type="date" value={r.echeance} disabled={ro} onChange={(e) => updateRow(r.key, { echeance: e.target.value })} /></td>
                  <td>{!ro && d.rows.length > 2 && <button className="icon-btn" title="Supprimer la ligne" onClick={() => update({ rows: d.rows.filter((x) => x.key !== r.key) })}>×</button>}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
        {!ro && <button className="btn btn-sm" onClick={() => addRow()}>+ Ajouter une ligne</button>}

        <div className={`totals-bar${balanced ? ' ok' : totals.td || totals.tc ? ' ko' : ''}`}>
          <div><small>Total débit</small><b>{formatMontant(totals.td)}</b></div>
          <div><small>Total crédit</small><b>{formatMontant(totals.tc)}</b></div>
          <div><small>Différence</small><b>{formatMontant(Math.abs(totals.diff))}</b></div>
          <div><small>Lignes</small><b>{totals.lines}</b></div>
          <div className="eq">{balanced ? <Badge tone="ok">✓ Écriture équilibrée</Badge> : totals.td || totals.tc ? <Badge tone="danger">Déséquilibrée</Badge> : <Badge>Vide</Badge>}</div>
        </div>

        {d.errors.length > 0 && <div className="alert alert-error"><b>L'écriture n'a pas été enregistrée :</b><ul>{d.errors.map((e) => <li key={e}>{e}</li>)}</ul></div>}

        <div className="saisie-actions">
          {ro ? (
            <>
              {d.statut === 'validee' && !d.cloture && can('ecriture.valider') && <button className="btn" onClick={() => setExtourne(true)}>Extourner…</button>}
              <button className="btn" onClick={() => update({ ...newDraft(d.journal) })}>Nouvelle écriture</button>
            </>
          ) : (
            <>
              {d.id && can('ecriture.supprimer') && <button className="btn btn-danger-ghost" onClick={() => setConfirmDelete(true)}>Supprimer</button>}
              <span style={{ flex: 1 }} />
              <button className="btn" onClick={() => update({ ...newDraft(d.journal), date: d.date })}>Effacer</button>
              <button className="btn" disabled={busy || !balanced} onClick={() => save(false)}>Enregistrer en brouillard</button>
              {can('ecriture.valider') && <button className="btn btn-primary" disabled={busy || !balanced} onClick={() => save(true)}>Enregistrer et valider</button>}
            </>
          )}
        </div>
      </section>

      <section className="card flush">
        <div className="card-head pad"><h2>Dernières écritures du journal {journal?.code}</h2></div>
        <table className="table table-hover">
          <thead><tr><th>Date</th><th>Pièce</th><th>Libellé</th><th className="right">Montant</th><th>Statut</th><th /></tr></thead>
          <tbody>
            {recent.map((e) => (
              <tr key={e.id} className="clickable" onClick={() => loadEcriture(e.id, true)}>
                <td>{formatDate(e.date)}</td>
                <td className="mono">{e.numero_piece}</td>
                <td>{e.libelle}</td>
                <td className="right">{formatMontant(e.total)}</td>
                <td>{e.statut === 'validee' ? <Badge tone="ok">Validée</Badge> : <Badge tone="warn">Brouillard</Badge>}</td>
                <td className="right"><span className="link">Ouvrir</span></td>
              </tr>
            ))}
            {!recent.length && <tr><td colSpan={6} className="empty">Aucune écriture dans ce journal pour l'exercice.</td></tr>}
          </tbody>
        </table>
      </section>

      {confirmDelete && d.id && (
        <Confirm title={`Supprimer l'écriture ${d.numero_piece}`} danger confirmLabel="Supprimer"
          message="Cette écriture en brouillard sera supprimée. L'opération est enregistrée dans l'historique."
          onConfirm={async () => {
            await api(`/ecritures/${d.id}/`, { method: 'DELETE' })
            toast.ok('Écriture supprimée.')
            update({ ...newDraft(d.journal) })
            loadRecent()
          }}
          onClose={() => setConfirmDelete(false)} />
      )}
      {extourne && d.id && (
        <ExtourneDialog id={d.id} defaultDate={defaultDate()} onClose={() => setExtourne(false)}
          onDone={(e) => { setExtourne(false); loadEcriture(e.id, true); loadRecent() }} />
      )}
    </div>
  )
}

function ExtourneDialog({ id, defaultDate, onClose, onDone }: { id: number; defaultDate: string; onClose: () => void; onDone: (e: Ecriture) => void }) {
  const [date, setDate] = useState(defaultDate)
  const toast = useToast()
  return (
    <Confirm title="Extourner l'écriture" confirmLabel="Créer l'extourne"
      message={<>
        <p>Une nouvelle écriture aux montants inversés sera créée en brouillard. L'écriture d'origine reste inchangée ; les deux s'annulent.</p>
        <label className="field"><span>Date de l'extourne</span><input type="date" value={date} onChange={(e) => setDate(e.target.value)} /></label>
      </>}
      requireReason={{ label: "Motif de l'extourne", min: 5 }}
      onConfirm={async (motif) => {
        const e = await api<Ecriture>(`/ecritures/${id}/extourner/`, { method: 'POST', body: { date, motif } })
        toast.ok(`Extourne ${e.numero_piece} créée en brouillard.`)
        onDone(e)
      }}
      onClose={onClose} />
  )
}
