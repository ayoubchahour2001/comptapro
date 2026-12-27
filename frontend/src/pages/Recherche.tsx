/**
 * Recherche d'écriture (barre du haut) : par numéro de compte / sous-compte,
 * par montant exact (tous journaux) ou par libellé. Téléchargement Excel / PDF
 * du résultat en un clic.
 */
import { useEffect, useMemo, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { api, download, type Paginated } from '../api'
import { searchComptes } from '../components/AccountPicker'
import { Badge, PageHeader, useToast } from '../components/ui'
import { useApp } from '../context/AppContext'
import { formatDate, formatMontant, parseMontant } from '../format'
import type { CompteSaisie, LigneConsultation } from '../types'

type Mode = 'compte' | 'montant' | 'libelle'
interface GLLigne { date: string; journal: string; piece: string; libelle: string; debit: string; credit: string; solde: string; lettrage: string; ecriture_id?: number }
interface GLCompte { numero: string; libelle: string; report_debit: string; report_credit: string; lignes: GLLigne[]; total_debit: string; total_credit: string; solde_final: string }

const MODES: { key: Mode; label: string; ph: string }[] = [
  { key: 'compte', label: 'N° de compte', ph: 'ex. 4411 0003 ou 5141' },
  { key: 'montant', label: 'Montant', ph: 'ex. 1 250,50' },
  { key: 'libelle', label: 'Libellé', ph: 'ex. loyer, Fournisseur X…' },
]

export default function Recherche() {
  const { fiscalYear, fiscalYears, company } = useApp()
  const navigate = useNavigate()
  const toast = useToast()
  const [params, setParams] = useSearchParams()
  const [mode, setMode] = useState<Mode>((params.get('mode') as Mode) || 'compte')
  const [q, setQ] = useState(params.get('q') ?? '')
  const [scope, setScope] = useState<'exercice' | 'tous'>('exercice')
  const [sens, setSens] = useState<'' | 'debit' | 'credit'>('')
  const [comptes, setComptes] = useState<CompteSaisie[]>([])
  const [lignes, setLignes] = useState<Paginated<LigneConsultation> & { total_debit?: string; total_credit?: string } | null>(null)
  const [gl, setGl] = useState<GLCompte[] | null>(null)
  const [busy, setBusy] = useState(false)
  const [searched, setSearched] = useState<{ mode: Mode; q: string } | null>(null)

  useEffect(() => { api<CompteSaisie[]>('/ecritures/comptes/').then(setComptes).catch(() => undefined) }, [company?.id])

  const suggestions = useMemo(() => (mode === 'compte' && q.trim() && !searched ? searchComptes(comptes, q, 8) : []), [mode, q, comptes, searched])
  const qNorm = mode === 'compte' ? q.replace(/\s/g, '').toUpperCase() : q.trim()
  const montantOk = mode !== 'montant' || parseMontant(q) !== null
  const exactCompte = mode === 'compte' ? comptes.find((c) => c.numero === qNorm) : undefined

  const baseParams = (m: Mode, text: string) => {
    const p: Record<string, string | number | undefined> = {}
    if (m === 'compte') p.compte = text.replace(/\s/g, '').toUpperCase()
    if (m === 'montant') p.montant = String(parseMontant(text) ?? '')
    if (m === 'libelle') p.libelle = text.trim()
    if (scope === 'exercice' && fiscalYear) p.fiscal_year = fiscalYear.id
    if (sens) p.sens = sens
    return p
  }

  const run = async (m = mode, text = q) => {
    if (!text.trim() || (m === 'montant' && parseMontant(text) === null)) return
    setBusy(true)
    setGl(null)
    setLignes(null)
    setParams({ mode: m, q: text }, { replace: true })
    try {
      if (m === 'compte' && fiscalYear) {
        const num = text.replace(/\s/g, '').toUpperCase()
        const acc = comptes.find((c) => c.numero === num)
        const aux = acc?.type === 'auxiliaire' || (!acc && /^[A-Z]/.test(num))
        const r = await api<{ comptes: GLCompte[] }>('/etats/grand-livre/', {
          params: { fiscal_year: fiscalYear.id, compte_debut: num, compte_fin: num, type: aux ? 'auxiliaire' : undefined },
        })
        setGl(r.comptes)
      } else {
        setLignes(await api('/lignes/', { params: { ...baseParams(m, text), page_size: 500 } }))
      }
      setSearched({ mode: m, q: text })
    } catch (e) {
      toast.error(e)
    } finally {
      setBusy(false)
    }
  }

  useEffect(() => { if (params.get('q')) run() }, []) // eslint-disable-line

  const exporter = async (fmt: 'xlsx' | 'pdf') => {
    if (!searched) return
    try {
      if (searched.mode === 'compte' && fiscalYear) {
        const num = searched.q.replace(/\s/g, '').toUpperCase()
        const acc = comptes.find((c) => c.numero === num)
        await download('/etats/grand-livre/', { fiscal_year: fiscalYear.id, compte_debut: num, compte_fin: num, type: acc?.type === 'auxiliaire' ? 'auxiliaire' : undefined, export: fmt })
      } else {
        await download('/lignes/exporter/', { ...baseParams(searched.mode, searched.q), export: fmt })
      }
    } catch (e) {
      toast.error(e)
    }
  }

  const soldeLabel = (v: string | number) => {
    const n = Number(v)
    if (!n) return <Badge>Soldé</Badge>
    return n > 0 ? <Badge tone="info">Débiteur {formatMontant(n)}</Badge> : <Badge tone="warn">Créditeur {formatMontant(-n)}</Badge>
  }

  return (
    <div>
      <PageHeader title="Recherche d'écriture"
        subtitle={<>Par numéro de compte ou sous-compte (grand livre du compte), par montant exact dans tous les journaux, ou par libellé.</>}
        actions={searched && (
          <>
            <button className="btn" onClick={() => exporter('xlsx')}>⬇ Excel</button>
            <button className="btn" onClick={() => exporter('pdf')}>⬇ PDF</button>
          </>
        )} />

      <section className="card">
        <div className="search-bar">
          <div className="seg">
            {MODES.map((m) => (
              <button key={m.key} className={mode === m.key ? 'on' : ''} onClick={() => { setMode(m.key); setSearched(null); setGl(null); setLignes(null) }}>{m.label}</button>
            ))}
          </div>
          <div className="search-input">
            <input autoFocus value={q} placeholder={MODES.find((m) => m.key === mode)?.ph} inputMode={mode === 'montant' ? 'decimal' : undefined}
              className={mode === 'compte' ? 'mono' : undefined}
              onChange={(e) => { setQ(e.target.value); setSearched(null) }}
              onKeyDown={(e) => e.key === 'Enter' && run()} />
            {suggestions.length > 0 && (
              <div className="acc-list">
                {suggestions.map((c) => (
                  <div key={c.id} className="acc-opt" onMouseDown={(e) => { e.preventDefault(); setQ(c.numero); run('compte', c.numero) }}>
                    <span className="mono">{c.numero}</span><span className="acc-lib">{c.libelle}</span>
                    {c.type === 'auxiliaire' && <span className="acc-tag">tiers</span>}
                  </div>
                ))}
              </div>
            )}
          </div>
          {mode !== 'compte' && (
            <>
              <select value={scope} onChange={(e) => setScope(e.target.value as 'exercice' | 'tous')} style={{ width: 'auto' }}>
                <option value="exercice">Exercice {fiscalYear?.code}</option>
                <option value="tous">Tous les exercices ({fiscalYears.length})</option>
              </select>
              <select value={sens} onChange={(e) => setSens(e.target.value as '' | 'debit' | 'credit')} style={{ width: 'auto' }}>
                <option value="">Débit et crédit</option>
                <option value="debit">Au débit</option>
                <option value="credit">Au crédit</option>
              </select>
            </>
          )}
          <button className="btn btn-primary" disabled={busy || !q.trim() || !montantOk} onClick={() => run()}>{busy ? 'Recherche…' : 'Rechercher'}</button>
        </div>
        {mode === 'montant' && q && !montantOk && <small className="error">Montant invalide — exemple : 1 250,50</small>}
        {mode === 'compte' && exactCompte && !searched && <small className="muted">{exactCompte.numero} — {exactCompte.libelle}</small>}
      </section>

      {gl && (
        gl.length === 0
          ? <section className="card"><p className="empty">Aucun mouvement sur ce compte pour l'exercice {fiscalYear?.code}.</p></section>
          : gl.map((g) => (
            <section className="card flush" key={g.numero}>
              <div className="card-head pad gl-head">
                <div><h2><span className="mono">{g.numero}</span> — {g.libelle}</h2><small className="muted">Grand livre · exercice {fiscalYear?.code}</small></div>
                <div className="gl-solde"><small>Solde final</small>{soldeLabel(g.solde_final)}</div>
              </div>
              <table className="table table-hover">
                <thead><tr><th>Date</th><th>Journal</th><th>Pièce</th><th>Libellé</th><th className="right">Débit</th><th className="right">Crédit</th><th className="right">Solde</th></tr></thead>
                <tbody>
                  {(Number(g.report_debit) || Number(g.report_credit)) ? (
                    <tr className="muted"><td colSpan={4}>Report à nouveau</td><td className="right">{formatMontant(g.report_debit)}</td><td className="right">{formatMontant(g.report_credit)}</td><td /></tr>
                  ) : null}
                  {g.lignes.map((l, i) => (
                    <tr key={i}>
                      <td>{formatDate(l.date)}</td><td><Badge>{l.journal}</Badge></td><td className="mono">{l.piece}</td><td>{l.libelle}</td>
                      <td className="right">{Number(l.debit) ? formatMontant(l.debit) : ''}</td>
                      <td className="right">{Number(l.credit) ? formatMontant(l.credit) : ''}</td>
                      <td className="right">{formatMontant(Math.abs(Number(l.solde)))} {Number(l.solde) > 0 ? 'D' : Number(l.solde) < 0 ? 'C' : ''}</td>
                    </tr>
                  ))}
                </tbody>
                <tfoot>
                  <tr><td colSpan={4}><b>Total {g.numero}</b></td><td className="right"><b>{formatMontant(g.total_debit)}</b></td><td className="right"><b>{formatMontant(g.total_credit)}</b></td>
                    <td className="right"><b>{formatMontant(Math.abs(Number(g.solde_final)))} {Number(g.solde_final) > 0 ? 'D' : Number(g.solde_final) < 0 ? 'C' : ''}</b></td></tr>
                </tfoot>
              </table>
            </section>
          ))
      )}

      {lignes && (
        <section className="card flush">
          <div className="card-head pad">
            <h2>{lignes.count} ligne(s) trouvée(s){searched?.mode === 'montant' ? ` pour ${formatMontant(parseMontant(searched.q) ?? 0)}` : ''}</h2>
            {lignes.count > lignes.results.length && <small className="muted">Les {lignes.results.length} premières sont affichées — téléchargez l'Excel pour la liste complète.</small>}
          </div>
          <table className="table table-hover">
            <thead><tr><th>Date</th><th>Journal</th><th>Pièce / facture</th><th>Compte</th><th>Libellé</th><th className="right">Débit</th><th className="right">Crédit</th><th>Sens</th>{scope === 'tous' && <th>Exercice</th>}</tr></thead>
            <tbody>
              {lignes.results.map((l) => (
                <tr key={l.id} className="clickable" title="Ouvrir l'écriture" onClick={() => navigate(`/saisie?id=${l.ecriture_id}`)}>
                  <td>{formatDate(l.date)}</td>
                  <td><Badge>{l.journal_code}</Badge></td>
                  <td className="mono">{l.piece || l.numero_piece}{l.reference ? <small className="muted"> · {l.reference}</small> : null}</td>
                  <td><span className="mono">{l.aux_numero ?? l.compte_numero}</span> <small className="muted">{l.aux_libelle ?? l.compte_libelle}</small></td>
                  <td>{l.libelle}</td>
                  <td className="right">{Number(l.debit) ? formatMontant(l.debit) : ''}</td>
                  <td className="right">{Number(l.credit) ? formatMontant(l.credit) : ''}</td>
                  <td>{Number(l.debit) ? <Badge tone="info">Débit</Badge> : <Badge tone="warn">Crédit</Badge>}{l.statut === 'brouillard' && <> <Badge>brouillard</Badge></>}</td>
                  {scope === 'tous' && <td>{l.exercice}</td>}
                </tr>
              ))}
              {!lignes.results.length && <tr><td colSpan={9} className="empty">Aucune écriture ne correspond.</td></tr>}
            </tbody>
            {lignes.results.length > 0 && (
              <tfoot><tr><td colSpan={5}><b>Total</b></td><td className="right"><b>{formatMontant(lignes.total_debit ?? 0)}</b></td><td className="right"><b>{formatMontant(lignes.total_credit ?? 0)}</b></td><td colSpan={2} /></tr></tfoot>
            )}
          </table>
        </section>
      )}
    </div>
  )
}
