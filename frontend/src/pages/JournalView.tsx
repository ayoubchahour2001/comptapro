import { useCallback, useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, download } from '../api'
import { MonthTabs, PeriodFilter, usePeriod } from '../components/PeriodFilter'
import { Badge, Confirm, PageHeader, useToast } from '../components/ui'
import { useApp } from '../context/AppContext'
import { formatDate, formatEntier, formatMontant } from '../format'
import type { Journal, LigneConsultation } from '../types'

interface Resp {
  count: number
  results: LigneConsultation[]
  total_debit: string
  total_credit: string
  brouillards: number
}

const COLS: [string, string][] = [
  ['date', 'Date'], ['journal', 'Journal'], ['piece', 'Pièce'], ['reference', 'Référence'], ['compte', 'Compte'],
  ['libelle', 'Libellé'], ['debit', 'Débit'], ['credit', 'Crédit'], ['lettrage', 'Lettrage'], ['statut', 'Statut'],
]
const LS_COLS = 'compta.journal.cols'

export default function JournalView() {
  const { company, fiscalYear, can } = useApp()
  const toast = useToast()
  const navigate = useNavigate()
  const p = usePeriod()
  const [journals, setJournals] = useState<Journal[]>([])
  const [journal, setJournal] = useState('')
  const [f, setF] = useState({ compte: '', libelle: '', piece: '', montant: '', lettrage: '', statut: '' })
  const [page, setPage] = useState(1)
  const [data, setData] = useState<Resp | null>(null)
  const [selected, setSelected] = useState<Set<number>>(new Set())
  const [confirm, setConfirm] = useState(false)
  const [cols, setCols] = useState<string[]>(() => {
    try {
      return JSON.parse(localStorage.getItem(LS_COLS) ?? '') as string[]
    } catch {
      return COLS.map(([k]) => k).filter((k) => k !== 'reference')
    }
  })
  const [colMenu, setColMenu] = useState(false)
  const show = (k: string) => cols.includes(k)
  const PAGE = 100

  useEffect(() => { api<Journal[]>('/journals/').then(setJournals).catch(() => undefined) }, [company?.id])

  const params = useMemo(() => ({
    journal, fiscal_year: fiscalYear?.id, date_debut: p.debut, date_fin: p.fin, ...f,
  }), [journal, fiscalYear?.id, p.debut, p.fin, f])

  const load = useCallback(async () => {
    if (!fiscalYear) return
    setData(await api<Resp>('/lignes/', { params: { ...params, page, page_size: PAGE } }))
  }, [params, page, fiscalYear])
  useEffect(() => {
    const t = setTimeout(() => load().catch((e) => toast.error(e)), 250)
    return () => clearTimeout(t)
  }, [load]) // eslint-disable-line

  useEffect(() => setPage(1), [p.debut, p.fin])
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => { setF({ ...f, [k]: e.target.value }); setPage(1) }
  const toggleCol = (k: string) => {
    const next = cols.includes(k) ? cols.filter((c) => c !== k) : [...cols, k]
    setCols(next)
    try { localStorage.setItem(LS_COLS, JSON.stringify(next)) } catch { /* */ }
  }
  const brouillardIds = [...new Set((data?.results ?? []).filter((l) => l.statut === 'brouillard').map((l) => l.ecriture_id))]
  const pages = data ? Math.max(1, Math.ceil(data.count / PAGE)) : 1
  const j = journals.find((x) => String(x.id) === journal)

  return (
    <div>
      <PageHeader title="Consultation des journaux"
        subtitle={<>Écritures de <b>{company?.raison_sociale}</b>, exercice {fiscalYear?.code}. Cliquez sur une ligne pour ouvrir l'écriture.</>}
        actions={<>
          {can('ecriture.exporter') && <button className="btn" onClick={() => download('/exports/ecritures/', { journal, fiscal_year: fiscalYear?.id, date_debut: p.debut, date_fin: p.fin, statut: f.statut }).catch((e) => toast.error(e))}>⭳ Exporter en Excel</button>}
          {can('ecriture.saisir') && <button className="btn btn-primary" onClick={() => navigate('/saisie')}>+ Saisir une écriture</button>}
        </>} />

      <MonthTabs p={p} />
      <div className="toolbar wrap">
        <select className="compact" value={journal} onChange={(e) => { setJournal(e.target.value); setPage(1) }}>
          <option value="">Tous les journaux</option>
          {journals.map((x) => <option key={x.id} value={x.id}>{x.code} — {x.libelle}</option>)}
        </select>
        <PeriodFilter p={p} />
        <select className="compact" value={f.statut} onChange={set('statut')}>
          <option value="">Tous statuts</option>
          <option value="brouillard">Brouillard</option>
          <option value="validee">Validées</option>
        </select>
      </div>
      <div className="toolbar wrap">
        <input className="compact search" placeholder="Compte ou tiers" value={f.compte} onChange={set('compte')} />
        <input className="compact" placeholder="Libellé" value={f.libelle} onChange={set('libelle')} />
        <input className="compact" placeholder="N° de pièce" value={f.piece} onChange={set('piece')} />
        <input className="compact" placeholder="Montant exact (1 250,00)" value={f.montant} onChange={set('montant')} />
        <input className="compact mono" placeholder="Lettrage" maxLength={3} style={{ width: 100, minWidth: 0 }} value={f.lettrage} onChange={set('lettrage')} />
        <div className="col-menu">
          <button className="btn btn-sm" onClick={() => setColMenu(!colMenu)}>Colonnes ▾</button>
          {colMenu && (
            <div className="dropdown dropdown-right" onMouseLeave={() => setColMenu(false)}>
              {COLS.map(([k, l]) => <label key={k} className="check"><input type="checkbox" checked={show(k)} onChange={() => toggleCol(k)} /> {l}</label>)}
            </div>
          )}
        </div>
      </div>

      {can('ecriture.valider') && brouillardIds.length > 0 && (
        <div className="selection-bar">
          <span>{selected.size ? `${selected.size} écriture(s) sélectionnée(s)` : `${brouillardIds.length} écriture(s) en brouillard sur cette page`}</span>
          <button className="btn btn-sm" onClick={() => setSelected(new Set(brouillardIds))}>Tout sélectionner</button>
          {selected.size > 0 && <button className="btn btn-sm btn-primary" onClick={() => setConfirm(true)}>Valider la sélection</button>}
        </div>
      )}

      <section className="card flush">
        <table className="table table-hover dense">
          <thead>
            <tr>
              {can('ecriture.valider') && <th style={{ width: 28 }} />}
              {show('date') && <th>Date</th>}
              {show('journal') && <th>Jnl</th>}
              {show('piece') && <th>Pièce</th>}
              {show('reference') && <th>Référence</th>}
              {show('compte') && <th>Compte</th>}
              {show('libelle') && <th>Libellé</th>}
              {show('debit') && <th className="right">Débit</th>}
              {show('credit') && <th className="right">Crédit</th>}
              {show('lettrage') && <th>Let.</th>}
              {show('statut') && <th>Statut</th>}
            </tr>
          </thead>
          <tbody>
            {data?.results.map((l, i) => {
              const first = i === 0 || data.results[i - 1].ecriture_id !== l.ecriture_id
              return (
                <tr key={l.id} className={`clickable${first ? ' first-of-entry' : ''}`} onClick={() => navigate(`/saisie?id=${l.ecriture_id}`)}>
                  {can('ecriture.valider') && (
                    <td onClick={(e) => e.stopPropagation()}>
                      {first && l.statut === 'brouillard' && (
                        <input type="checkbox" checked={selected.has(l.ecriture_id)} onChange={(e) => {
                          const s = new Set(selected)
                          if (e.target.checked) s.add(l.ecriture_id)
                          else s.delete(l.ecriture_id)
                          setSelected(s)
                        }} />
                      )}
                    </td>
                  )}
                  {show('date') && <td>{first ? formatDate(l.date) : ''}</td>}
                  {show('journal') && <td className="mono">{first ? l.journal_code : ''}</td>}
                  {show('piece') && <td className="mono">{first ? l.numero_piece : ''}</td>}
                  {show('reference') && <td className="small">{first ? l.reference : ''}</td>}
                  {show('compte') && <td className="mono" title={l.compte_libelle}>{l.compte_numero}{l.aux_numero && <span className="muted"> / {l.aux_numero}</span>}</td>}
                  {show('libelle') && <td>{l.libelle}</td>}
                  {show('debit') && <td className="right num-cell">{Number(l.debit) ? formatMontant(l.debit) : ''}</td>}
                  {show('credit') && <td className="right num-cell">{Number(l.credit) ? formatMontant(l.credit) : ''}</td>}
                  {show('lettrage') && <td className="mono">{l.lettrage}</td>}
                  {show('statut') && <td>{first && (l.statut === 'validee' ? <Badge tone="ok">Validée</Badge> : <Badge tone="warn">Brouillard</Badge>)}</td>}
                </tr>
              )
            })}
            {data && !data.results.length && <tr><td colSpan={11} className="empty">Aucune écriture pour ces critères{j ? ` dans le journal ${j.code}` : ''}.</td></tr>}
          </tbody>
        </table>
        {data && (
          <div className="table-foot">
            <span className="muted">{formatEntier(data.count)} ligne(s){data.brouillards ? ` · ${data.brouillards} écriture(s) en brouillard` : ''}</span>
            <span className="foot-totals">Total débit <b>{formatMontant(data.total_debit)}</b> · Total crédit <b>{formatMontant(data.total_credit)}</b></span>
            {pages > 1 && (
              <div className="pager">
                <button className="btn btn-sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>‹</button>
                <span>Page {page} / {pages}</span>
                <button className="btn btn-sm" disabled={page >= pages} onClick={() => setPage(page + 1)}>›</button>
              </div>
            )}
          </div>
        )}
      </section>

      {confirm && (
        <Confirm title="Valider les écritures sélectionnées"
          message={<>Les {selected.size} écriture(s) sélectionnée(s) seront <b>validées définitivement</b> : elles ne pourront plus être modifiées ni supprimées (correction par extourne uniquement).</>}
          confirmLabel="Valider"
          onConfirm={async () => {
            const r = await api<{ validees: number }>('/ecritures/valider/', { method: 'POST', body: { ids: [...selected] } })
            toast.ok(`${r.validees} écriture(s) validée(s).`)
            setSelected(new Set())
            load()
          }}
          onClose={() => setConfirm(false)} />
      )}
    </div>
  )
}
