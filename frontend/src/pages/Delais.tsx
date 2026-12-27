/**
 * Déclaration des délais de paiement : factures fournisseurs non rapprochées de leur paiement,
 * en alerte quand le délai légal de 60 jours est dépassé (date de facture, échéance, jours de retard).
 * La comptable peut retirer une facture de la liste (accord particulier avec le fournisseur).
 */
import { useCallback, useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, download } from '../api'
import { Badge, Loading, Modal, PageHeader, useToast } from '../components/ui'
import { useApp } from '../context/AppContext'
import { formatDate, formatMontant } from '../format'

interface Ligne {
  ligne_id: number; ecriture_id: number; journal: string; piece: string; numero_facture: string; date_facture: string
  echeance_legale: string; echeance_convenue: string | null; jours_retard: number; depasse: boolean
  fournisseur: string; fournisseur_numero: string; if: string; ice: string; designation: string; montant: string
  masquee: boolean; motif: string
}
interface Decl { id: number; annee: number; trimestre: number; statut: string; date_depot: string | null; reference_depot: string; nb_factures: number; montant: string }
interface Data { date_ref: string; delai_legal: number; resume: { non_rapprochees: number; depassees: number; montant_depasse: string; masquees: number }; factures: Ligne[]; declarations: Decl[] }

const today = () => new Date().toISOString().slice(0, 10)

export default function Delais() {
  const { can, company, fiscalYear } = useApp()
  const toast = useToast()
  const navigate = useNavigate()
  const [dateRef, setDateRef] = useState(today())
  const [data, setData] = useState<Data | null>(null)
  const [vue, setVue] = useState<'depassees' | 'toutes' | 'masquees'>('depassees')
  const [q, setQ] = useState('')
  const [masquer, setMasquer] = useState<Ligne | null>(null)
  const [motif, setMotif] = useState('')
  const [decl, setDecl] = useState<{ annee: number; trimestre: number; date: string; ref: string } | null>(null)

  const load = useCallback(() => {
    api<Data>('/tva/delais/', { params: { date_ref: dateRef } }).then(setData).catch((e) => toast.error(e))
  }, [dateRef]) // eslint-disable-line
  useEffect(load, [load, company?.id])

  const post = async (body: Record<string, unknown>, msg: string) => {
    try { await api('/tva/delais/', { method: 'POST', body }); toast.ok(msg); load() } catch (e) { toast.error(e) }
  }
  const rows = useMemo(() => (data?.factures ?? []).filter((r) => {
    if (vue === 'masquees' ? !r.masquee : r.masquee) return false
    if (vue === 'depassees' && !r.depasse) return false
    const t = q.trim().toLowerCase()
    return !t || r.fournisseur.toLowerCase().includes(t) || r.numero_facture.toLowerCase().includes(t)
  }).sort((a, b) => b.jours_retard - a.jours_retard), [data, vue, q])

  const annee = fiscalYear ? Number(fiscalYear.code.slice(0, 4)) : new Date().getFullYear()
  const declOf = (t: number) => data?.declarations.find((d) => d.annee === annee && d.trimestre === t)

  return (
    <div>
      <PageHeader title="Délais de paiement"
        subtitle={<>Factures fournisseurs non rapprochées de leur paiement. Alerte au-delà du délai légal de <b>60 jours</b> après la date de facture. Retirez de la liste les factures couvertes par un accord avec le fournisseur.</>}
        actions={<div className="row-gap">
          <label className="field-inline"><span>Situation au</span><input type="date" className="compact" value={dateRef} onChange={(e) => setDateRef(e.target.value)} /></label>
          <button className="btn" onClick={() => download('/tva/delais/', { date_ref: dateRef, export: 'xlsx' }).catch((e) => toast.error(e))}>⬇ Excel</button>
        </div>} />

      {!data ? <Loading /> : (
        <>
          <div className="kpi-strip">
            <div className="kpi-mini accent-pink"><small>Factures &gt; 60 jours</small><b>{data.resume.depassees}</b></div>
            <div className="kpi-mini accent-amber"><small>Montant en retard</small><b>{formatMontant(data.resume.montant_depasse)}</b></div>
            <div className="kpi-mini"><small>Non rapprochées (total)</small><b>{data.resume.non_rapprochees}</b></div>
            <div className="kpi-mini accent-cyan"><small>Retirées de la liste</small><b>{data.resume.masquees}</b></div>
          </div>

          <section className="card">
            <div className="tva-detail-head" style={{ marginBottom: 6 }}>
              <h2 style={{ margin: 0 }}>Déclarations trimestrielles {annee}</h2>
              <small className="muted">Marquez chaque trimestre déposé sur le portail DGI (il apparaît dans le Suivi).</small>
            </div>
            <div className="tva-periods trimestrielle">
              {[1, 2, 3, 4].map((t) => {
                const d = declOf(t)
                return (
                  <div key={t} className={`tva-period${d ? ' deposee' : ''}`}>
                    <span className="tp-label">{t === 1 ? '1er' : `${t}e`} trimestre {annee}</span>
                    <span className={`tp-amount${d ? ' credit' : ''}`}>{d ? `Déposée le ${formatDate(d.date_depot!)}` : 'Non déposée'}</span>
                    <span className="tp-status">{d ? `${d.nb_factures} facture(s) · ${formatMontant(d.montant)}${d.reference_depot ? ` · réf. ${d.reference_depot}` : ''}` : ''}</span>
                    {can('tva.declarer') && (d
                      ? <button className="link-btn small muted" onClick={() => post({ action: 'annuler', id: d.id }, 'Dépôt annulé.')}>annuler</button>
                      : <button className="btn btn-sm" onClick={() => setDecl({ annee, trimestre: t, date: today(), ref: '' })}>Marquer déposée</button>)}
                  </div>
                )
              })}
            </div>
          </section>

          <div className="toolbar wrap">
            <div className="seg">
              <button className={vue === 'depassees' ? 'on' : ''} onClick={() => setVue('depassees')}>Échéance de 60 jours dépassée</button>
              <button className={vue === 'toutes' ? 'on' : ''} onClick={() => setVue('toutes')}>Toutes les non rapprochées</button>
              <button className={vue === 'masquees' ? 'on' : ''} onClick={() => setVue('masquees')}>Retirées ({data.resume.masquees})</button>
            </div>
            <input className="compact search" style={{ width: 240 }} placeholder="Fournisseur ou n° de facture…" value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
          <section className="card flush">
            <table className="table table-hover">
              <thead><tr><th>Fournisseur</th><th>N° facture</th><th>Date facture</th><th>Échéance (60 j)</th><th>Échéance convenue</th><th className="right">Jours de retard</th><th className="right">Montant TTC</th><th>Pièce</th><th /></tr></thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.ligne_id}>
                    <td>{r.fournisseur} <small className="muted mono">{r.fournisseur_numero}</small></td>
                    <td className="mono">{r.numero_facture}</td>
                    <td>{formatDate(r.date_facture)}</td>
                    <td>{formatDate(r.echeance_legale)}</td>
                    <td className="muted">{r.echeance_convenue ? formatDate(r.echeance_convenue) : '—'}</td>
                    <td className="right">{r.depasse ? <Badge tone={r.jours_retard > 90 ? 'danger' : 'warn'}>{r.jours_retard} j</Badge> : <span className="muted">dans le délai</span>}</td>
                    <td className="right"><b>{formatMontant(r.montant)}</b></td>
                    <td><button className="link-btn" onClick={() => navigate(`/saisie?id=${r.ecriture_id}`)}><Badge>{r.journal} {r.piece}</Badge></button></td>
                    <td><div className="row-gap nowrap">
                      <button className="btn btn-sm" onClick={() => navigate(`/rapprochement?compte=${encodeURIComponent(r.fournisseur_numero)}`)} title="Rapprocher avec son paiement">Rapprocher</button>
                      {can('tva.saisir') && (r.masquee
                        ? <button className="btn btn-sm" onClick={() => post({ action: 'afficher', ligne: r.ligne_id }, 'Facture remise dans la liste.')} title={r.motif}>Remettre</button>
                        : <button className="icon-btn" title="Retirer de la liste (accord fournisseur)" onClick={() => { setMasquer(r); setMotif('') }}>×</button>)}
                    </div></td>
                  </tr>
                ))}
                {!rows.length && <tr><td colSpan={9} className="empty">{vue === 'depassees' ? 'Aucune facture au-delà de 60 jours. ✓' : 'Aucune facture.'}</td></tr>}
              </tbody>
            </table>
          </section>
        </>
      )}

      {masquer && (
        <Modal title={`Retirer la facture ${masquer.numero_facture}`} onClose={() => setMasquer(null)} width={460}
          footer={<><button className="btn" onClick={() => setMasquer(null)}>Annuler</button>
            <button className="btn btn-primary" onClick={() => { post({ action: 'masquer', ligne: masquer.ligne_id, motif }, 'Facture retirée de la liste.'); setMasquer(null) }}>Retirer</button></>}>
          <p>{masquer.fournisseur} — {formatMontant(masquer.montant)} ({masquer.jours_retard} jours de retard).</p>
          <label className="field"><span>Motif (facultatif)</span><input value={motif} onChange={(e) => setMotif(e.target.value)} placeholder="Accord de paiement à 120 jours…" /></label>
        </Modal>
      )}
      {decl && (
        <Modal title={`Délais de paiement — ${decl.trimestre === 1 ? '1er' : `${decl.trimestre}e`} trimestre ${decl.annee}`} onClose={() => setDecl(null)} width={440}
          footer={<><button className="btn" onClick={() => setDecl(null)}>Annuler</button>
            <button className="btn btn-primary" onClick={() => { post({ action: 'declarer', annee: decl.annee, trimestre: decl.trimestre, date_depot: decl.date, reference_depot: decl.ref }, 'Déclaration marquée déposée.'); setDecl(null) }}>Enregistrer</button></>}>
          <div className="form-grid">
            <label className="field"><span>Date de dépôt</span><input type="date" value={decl.date} onChange={(e) => setDecl({ ...decl, date: e.target.value })} /></label>
            <label className="field"><span>Référence (accusé DGI)</span><input value={decl.ref} onChange={(e) => setDecl({ ...decl, ref: e.target.value })} /></label>
          </div>
        </Modal>
      )}
    </div>
  )
}
