/**
 * Rapprochement (lettrage) : on tape n'importe quel compte ou tiers, toutes ses écritures
 * s'affichent avec le solde ; on coche les lignes et on lettre (code A, B, C… unique par compte).
 */
import { useCallback, useEffect, useMemo, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { api } from '../api'
import { searchComptes } from '../components/AccountPicker'
import { Badge, Loading, PageHeader, useToast } from '../components/ui'
import { useApp } from '../context/AppContext'
import { formatDate, formatMontant } from '../format'
import type { CompteSaisie } from '../types'

interface Ligne {
  id: number; ecriture_id: number; date: string; journal_code: string; numero_piece: string; piece: string; libelle: string
  compte_numero: string; aux_numero: string | null; aux_libelle: string | null; debit: string; credit: string
  lettrage: string; date_lettrage: string | null; echeance: string | null; statut: string; compte_auxiliaire_id: number | null
}

export default function Rapprochement() {
  const { can, company } = useApp()
  const toast = useToast()
  const navigate = useNavigate()
  const [sp, setSp] = useSearchParams()
  const [comptes, setComptes] = useState<CompteSaisie[]>([])
  const [q, setQ] = useState(sp.get('compte') ?? '')
  const [open, setOpen] = useState(false)
  const [compte, setCompte] = useState<CompteSaisie | null>(null)
  const [lignes, setLignes] = useState<Ligne[] | null>(null)
  const [filtre, setFiltre] = useState<'tous' | 'non' | 'oui'>('non')
  const [sel, setSel] = useState<Set<number>>(new Set())
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    api<CompteSaisie[]>('/ecritures/comptes/').then((cs) => {
      setComptes(cs)
      const init = sp.get('compte')
      if (init) { const c = cs.find((x) => x.numero === init); if (c) setCompte(c) }
    })
  }, [company?.id]) // eslint-disable-line

  const load = useCallback(async () => {
    if (!compte) return
    setLignes(null)
    const r = await api<{ results: Ligne[] }>('/lignes/', { params: { compte_id: compte.id, page_size: 5000, lettre: filtre === 'tous' ? undefined : filtre } })
    setLignes(r.results)
    setSel(new Set())
  }, [compte, filtre])
  useEffect(() => { load().catch((e) => toast.error(e)) }, [load]) // eslint-disable-line

  const choose = (c: CompteSaisie) => {
    setCompte(c)
    setQ(c.numero)
    setOpen(false)
    setSp({ compte: c.numero }, { replace: true })
  }
  const sugg = useMemo(() => (open ? searchComptes(comptes, q, 12) : []), [open, comptes, q])

  const withSolde = useMemo(() => {
    let s = 0
    return (lignes ?? []).map((l) => { s += Number(l.debit) - Number(l.credit); return { ...l, solde: s } })
  }, [lignes])
  const tot = useMemo(() => (lignes ?? []).reduce((a, l) => ({ d: a.d + Number(l.debit), c: a.c + Number(l.credit) }), { d: 0, c: 0 }), [lignes])
  const selLines = (lignes ?? []).filter((l) => sel.has(l.id))
  const sd = selLines.reduce((a, l) => a + Number(l.debit), 0)
  const sc = selLines.reduce((a, l) => a + Number(l.credit), 0)
  const ecart = Math.round((sd - sc) * 100) / 100
  const selLettrees = selLines.filter((l) => l.lettrage).length

  const toggle = (id: number) => setSel((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n })
  const run = async (fn: () => Promise<{ code?: string; lignes?: number; paires?: number }>, msg: (r: { code?: string; lignes?: number; paires?: number }) => string) => {
    setBusy(true)
    try { const r = await fn(); toast.ok(msg(r)); await load() } catch (e) { toast.error(e) } finally { setBusy(false) }
  }
  const lettrer = (partiel = false) => run(() => api('/lignes/lettrer/', { method: 'POST', body: { lignes: [...sel], partiel } }), (r) => `Lettrage ${r.code} : ${r.lignes} ligne(s).`)
  const delettrer = () => run(() => api('/lignes/delettrer/', { method: 'POST', body: { lignes: [...sel] } }), (r) => `${r.lignes} ligne(s) délettrée(s).`)
  const auto = () => run(() => api('/lignes/lettrage-auto/', { method: 'POST', body: { compte: compte!.id } }), (r) => `${r.paires} paire(s) de même montant lettrée(s).`)

  const solde = tot.d - tot.c
  return (
    <div>
      <PageHeader title="Rapprochement (lettrage)"
        subtitle="Tapez un compte ou un tiers (ex. 4411, F0001, Lydec) : ses écritures s'affichent avec le solde. Cochez les lignes qui se compensent (facture et règlement) puis « Lettrer »." />
      <section className="card">
        <div className="search-bar">
          <div className="search-input">
            <input autoFocus className="mono" value={q} placeholder="N° de compte, code tiers ou nom…" onChange={(e) => { setQ(e.target.value); setOpen(true) }}
              onFocus={() => setOpen(true)} onBlur={() => setTimeout(() => setOpen(false), 150)}
              onKeyDown={(e) => { if (e.key === 'Enter' && sugg[0]) choose(sugg[0]) }} />
            {open && sugg.length > 0 && (
              <div className="acc-list">
                {sugg.map((c) => (
                  <div key={c.id} className="acc-opt" onMouseDown={(e) => { e.preventDefault(); choose(c) }}>
                    <span className="mono">{c.numero}</span><span className="acc-lib">{c.libelle}</span>
                    {c.type === 'auxiliaire' && <span className="acc-tag">tiers</span>}{c.collectif && <span className="acc-tag">collectif</span>}
                  </div>
                ))}
              </div>
            )}
          </div>
          <div className="seg">
            <button className={filtre === 'non' ? 'on' : ''} onClick={() => setFiltre('non')}>Non lettrées</button>
            <button className={filtre === 'oui' ? 'on' : ''} onClick={() => setFiltre('oui')}>Lettrées</button>
            <button className={filtre === 'tous' ? 'on' : ''} onClick={() => setFiltre('tous')}>Toutes</button>
          </div>
          {compte && can('ecriture.lettrer') && <button className="btn" disabled={busy} onClick={auto} title="Lettre les paires débit/crédit de même montant">Lettrage automatique</button>}
        </div>
      </section>

      {!compte ? <p className="empty">Choisissez un compte pour afficher ses écritures.</p> : (
        <>
          <div className="kpi-strip">
            <div className="kpi-mini"><small>Compte</small><b className="mono">{compte.numero}</b><small>{compte.libelle}</small></div>
            <div className="kpi-mini accent-cyan"><small>Total débit</small><b>{formatMontant(tot.d)}</b></div>
            <div className="kpi-mini accent-pink"><small>Total crédit</small><b>{formatMontant(tot.c)}</b></div>
            <div className="kpi-mini accent-amber"><small>Solde {filtre === 'non' ? 'non lettré' : filtre === 'oui' ? 'lettré' : ''}</small><b>{formatMontant(Math.abs(solde))} {solde > 0 ? 'D' : solde < 0 ? 'C' : ''}</b></div>
            <div className="kpi-mini"><small>Lignes</small><b>{lignes?.length ?? '…'}</b></div>
          </div>
          <section className="card flush">
            {!lignes ? <Loading /> : (
              <table className="table table-hover lettrage-table">
                <thead><tr>
                  <th style={{ width: 34 }}><input type="checkbox" checked={!!lignes.length && sel.size === lignes.length} onChange={(e) => setSel(e.target.checked ? new Set(lignes.map((l) => l.id)) : new Set())} /></th>
                  <th>Date</th><th>Jnl</th><th>Pièce</th>{compte.collectif && <th>Tiers</th>}<th>Libellé</th><th>Échéance</th>
                  <th className="right">Débit</th><th className="right">Crédit</th><th className="right">Solde</th><th>Lettrage</th>
                </tr></thead>
                <tbody>
                  {withSolde.map((l) => (
                    <tr key={l.id} className={sel.has(l.id) ? 'selected' : ''} onClick={() => toggle(l.id)}>
                      <td><input type="checkbox" checked={sel.has(l.id)} onChange={() => toggle(l.id)} onClick={(e) => e.stopPropagation()} /></td>
                      <td>{formatDate(l.date)}</td><td><Badge>{l.journal_code}</Badge></td>
                      <td className="mono"><button className="link-btn" onClick={(e) => { e.stopPropagation(); navigate(`/saisie?id=${l.ecriture_id}`) }}>{l.piece || l.numero_piece}</button></td>
                      {compte.collectif && <td className="small">{l.aux_libelle ?? '—'}</td>}
                      <td>{l.libelle}</td><td className="muted">{l.echeance ? formatDate(l.echeance) : ''}</td>
                      <td className="right">{Number(l.debit) ? formatMontant(l.debit) : ''}</td>
                      <td className="right">{Number(l.credit) ? formatMontant(l.credit) : ''}</td>
                      <td className="right muted">{formatMontant(Math.abs(l.solde))} {l.solde > 0 ? 'D' : l.solde < 0 ? 'C' : ''}</td>
                      <td>{l.lettrage ? <span className={`let-code${l.lettrage === l.lettrage.toLowerCase() ? ' partiel' : ''}`} title={l.date_lettrage ? `lettré le ${formatDate(l.date_lettrage)}` : ''}>{l.lettrage}</span> : ''}</td>
                    </tr>
                  ))}
                  {!lignes.length && <tr><td colSpan={11} className="empty">{filtre === 'non' ? 'Tout est lettré sur ce compte. ✓' : 'Aucune écriture.'}</td></tr>}
                </tbody>
              </table>
            )}
          </section>
          {sel.size > 0 && can('ecriture.lettrer') && (
            <div className="let-bar">
              <span><b>{sel.size}</b> ligne(s)</span>
              <span>Débit <b>{formatMontant(sd)}</b></span>
              <span>Crédit <b>{formatMontant(sc)}</b></span>
              <span className={ecart ? 'warn' : 'ok'}>{ecart ? `Écart ${formatMontant(Math.abs(ecart))}` : 'Équilibré ✓'}</span>
              <span style={{ flex: 1 }} />
              <button className="btn btn-sm" onClick={() => setSel(new Set())}>Annuler</button>
              {selLettrees > 0 && <button className="btn btn-sm" disabled={busy} onClick={delettrer}>Délettrer</button>}
              {selLettrees === 0 && ecart !== 0 && <button className="btn btn-sm" disabled={busy || sel.size < 2} onClick={() => lettrer(true)}>Lettrage partiel</button>}
              {selLettrees === 0 && <button className="btn btn-sm btn-primary" disabled={busy || sel.size < 2 || ecart !== 0} onClick={() => lettrer(false)}>Lettrer</button>}
            </div>
          )}
        </>
      )}
    </div>
  )
}
