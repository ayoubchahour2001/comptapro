/**
 * TVA : saisie des factures d'achat / de vente (HT + taux → TVA et TTC calculés,
 * écriture comptable générée), règlements, et déclaration mensuelle ou trimestrielle
 * calculée automatiquement (TVA facturée − TVA récupérable − crédit antérieur).
 */
import { useCallback, useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ApiError, api, download } from '../api'
import AccountPicker from '../components/AccountPicker'
import { PeriodFilter, usePeriod } from '../components/PeriodFilter'
import { Badge, Loading, Modal, PageHeader, useToast } from '../components/ui'
import { useApp } from '../context/AppContext'
import { formatDate, formatMontant, parseMontant } from '../format'
import type { CompteSaisie } from '../types'

type TypeFacture = 'vente' | 'achat'
interface FactureLigne { compte: number; compte_numero: string; compte_libelle: string; libelle: string; montant_ht: string; taux_tva: string; montant_tva: string }
interface Facture {
  id: number; type_facture: TypeFacture; numero: string; date: string; echeance: string | null
  tiers: number; tiers_numero: string; tiers_libelle: string; tiers_ice: string; libelle: string
  journal: number; journal_code: string; ecriture: number | null; ecriture_statut: string | null
  total_ht: string; total_tva: string; total_ttc: string
  date_paiement: string | null; mode_paiement: string; mode_paiement_label: string; ecriture_reglement: number | null
  lignes: FactureLigne[]
}
interface Journal { id: number; code: string; libelle: string; type_journal: string; est_actif: boolean }

const TAUX = ['20', '14', '10', '7', '0']
/** Codes des modes de paiement du relevé des déductions DGI (SIMPL-TVA). */
const MODES = [
  { code: '4', label: 'Virement' }, { code: '2', label: 'Chèque' }, { code: '1', label: 'Espèces' },
  { code: '3', label: 'Prélèvement' }, { code: '5', label: 'Effet' }, { code: '6', label: 'Compensation' }, { code: '7', label: 'Autres' },
]
const today = () => new Date().toISOString().slice(0, 10)
const round2 = (n: number) => Math.round((n + Number.EPSILON) * 100) / 100

// =========================================================================== Factures

export function Factures({ type }: { type: TypeFacture }) {
  const { can, company } = useApp()
  const toast = useToast()
  const navigate = useNavigate()
  const p = usePeriod()
  const [rows, setRows] = useState<Facture[] | null>(null)
  const [q, setQ] = useState('')
  const [paiement, setPaiement] = useState('')
  const [montant, setMontant] = useState('')
  const [dateF, setDateF] = useState('')
  const [edit, setEdit] = useState<Facture | 'new' | null>(null)
  const [regler, setRegler] = useState<Facture | null>(null)
  const vente = type === 'vente'

  const load = useCallback(() => {
    const m = montant.trim() ? parseMontant(montant) : null
    api<Facture[] | { results: Facture[] }>('/factures/', { params: { type, date_debut: dateF ? undefined : p.debut, date_fin: dateF ? undefined : p.fin, date: dateF || undefined, montant: m ?? undefined, q: q || undefined, paiement: paiement || undefined, page_size: 5000 } })
      .then((r) => setRows(Array.isArray(r) ? r : r.results)).catch((e) => toast.error(e))
  }, [type, p.debut, p.fin, q, paiement, montant, dateF]) // eslint-disable-line
  useEffect(() => { const t = setTimeout(load, q || montant ? 300 : 0); return () => clearTimeout(t) }, [load, q, montant, company?.id])

  const tot = useMemo(() => (rows ?? []).reduce((a, f) => ({ ht: a.ht + Number(f.total_ht), tva: a.tva + Number(f.total_tva), ttc: a.ttc + Number(f.total_ttc) }), { ht: 0, tva: 0, ttc: 0 }), [rows])
  const nonPayees = (rows ?? []).filter((f) => !f.date_paiement)

  const supprimer = async (f: Facture) => {
    if (!window.confirm(`Supprimer la facture ${f.numero} et son écriture ?`)) return
    try { await api(`/factures/${f.id}/`, { method: 'DELETE' }); toast.ok('Facture supprimée.'); load() } catch (e) { toast.error(e) }
  }
  const annulerReglement = async (f: Facture) => {
    try { await api(`/factures/${f.id}/annuler-reglement/`, { method: 'POST' }); toast.ok('Règlement annulé.'); load() } catch (e) { toast.error(e) }
  }

  return (
    <div>
      <PageHeader title={vente ? 'Factures de vente' : "Factures d'achat"}
        subtitle={<>Saisissez le HT et le taux : la TVA et le TTC sont calculés et l'écriture est passée au journal {vente ? 'des ventes' : 'des achats'}. La date de paiement sert à la déclaration de TVA (régime des encaissements).</>}
        actions={can('tva.saisir') && <button className="btn btn-primary" onClick={() => setEdit('new')}>+ Nouvelle facture {vente ? 'de vente' : "d'achat"}</button>} />

      <div className="kpi-strip">
        <div className="kpi-mini"><small>Factures</small><b>{rows?.length ?? '…'}</b></div>
        <div className="kpi-mini"><small>Total HT</small><b>{formatMontant(tot.ht)}</b></div>
        <div className={`kpi-mini ${vente ? 'accent-pink' : 'accent-cyan'}`}><small>{vente ? 'TVA facturée' : 'TVA récupérable'}</small><b>{formatMontant(tot.tva)}</b></div>
        <div className="kpi-mini"><small>Total TTC</small><b>{formatMontant(tot.ttc)}</b></div>
        <div className="kpi-mini accent-amber"><small>{vente ? 'Non encaissées' : 'Non payées'}</small><b>{nonPayees.length} · {formatMontant(nonPayees.reduce((a, f) => a + Number(f.total_ttc), 0))}</b></div>
      </div>

      <div className="toolbar wrap">
        <PeriodFilter p={p} />
        <input className="compact search" style={{ width: 230 }} placeholder={`${vente ? 'Client' : 'Fournisseur'} ou n° de facture…`} value={q} onChange={(e) => setQ(e.target.value)} />
        <input className="compact num" style={{ width: 130 }} inputMode="decimal" placeholder="Montant (HT/TVA/TTC)" value={montant} onChange={(e) => setMontant(e.target.value)} />
        <input className="compact" type="date" style={{ width: 150 }} value={dateF} onChange={(e) => setDateF(e.target.value)} title="Date de facture exacte" />
        {(q || montant || dateF) && <button className="btn btn-sm" onClick={() => { setQ(''); setMontant(''); setDateF('') }}>Effacer</button>}
        <select className="compact" style={{ width: 'auto' }} value={paiement} onChange={(e) => setPaiement(e.target.value)}>
          <option value="">Toutes</option>
          <option value="payee">{vente ? 'Encaissées' : 'Payées'}</option>
          <option value="non_payee">{vente ? 'Non encaissées' : 'Non payées'}</option>
        </select>
      </div>

      <section className="card flush">
        {!rows ? <Loading /> : (
          <table className="table table-hover">
            <thead><tr>
              <th>Date</th><th>N° facture</th><th>{vente ? 'Client' : 'Fournisseur'}</th><th>Désignation</th>
              <th className="right">HT</th><th className="right">TVA</th><th className="right">TTC</th><th>{vente ? 'Encaissement' : 'Paiement'}</th><th>Écriture</th><th />
            </tr></thead>
            <tbody>
              {rows.map((f) => (
                <tr key={f.id} className="clickable" onClick={() => setEdit(f)}>
                  <td>{formatDate(f.date)}</td>
                  <td className="mono">{f.numero}</td>
                  <td>{f.tiers_libelle} <small className="muted mono">{f.tiers_numero}</small></td>
                  <td className="muted">{f.libelle}</td>
                  <td className="right">{formatMontant(f.total_ht)}</td>
                  <td className="right">{formatMontant(f.total_tva)}</td>
                  <td className="right"><b>{formatMontant(f.total_ttc)}</b></td>
                  <td onClick={(e) => e.stopPropagation()}>
                    {f.date_paiement
                      ? <span className="row-gap"><Badge tone="ok">{f.mode_paiement_label} · {formatDate(f.date_paiement)}</Badge>
                          {can('tva.saisir') && <button className="icon-btn" title="Annuler le règlement" onClick={() => annulerReglement(f)}>↺</button>}</span>
                      : can('tva.saisir') ? <button className="btn btn-sm" onClick={() => setRegler(f)}>{vente ? 'Encaisser' : 'Payer'}</button> : <Badge tone="warn">en attente</Badge>}
                  </td>
                  <td onClick={(e) => e.stopPropagation()}>
                    {f.ecriture && <button className="link-btn" onClick={() => navigate(`/saisie?id=${f.ecriture}`)}>
                      <Badge tone={f.ecriture_statut === 'validee' ? 'ok' : 'warn'}>{f.journal_code} · {f.ecriture_statut === 'validee' ? 'validée' : 'brouillard'}</Badge></button>}
                  </td>
                  <td onClick={(e) => e.stopPropagation()}>
                    {can('tva.saisir') && f.ecriture_statut !== 'validee' && <button className="icon-btn" title="Supprimer" onClick={() => supprimer(f)}>×</button>}
                  </td>
                </tr>
              ))}
              {!rows.length && <tr><td colSpan={10} className="empty">Aucune facture sur la période. Cliquez sur « + Nouvelle facture ».</td></tr>}
            </tbody>
          </table>
        )}
      </section>
      {edit && <FactureDialog type={type} facture={edit === 'new' ? null : edit} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); load() }} />}
      {regler && <ReglementDialog facture={regler} onClose={() => setRegler(null)} onDone={() => { setRegler(null); load() }} />}
    </div>
  )
}

interface LigneForm { key: number; compte: string; libelle: string; ht: string; taux: string }
let seq = 1
const emptyLine = (): LigneForm => ({ key: seq++, compte: '', libelle: '', ht: '', taux: '20' })

function FactureDialog({ type, facture, onClose, onSaved }: { type: TypeFacture; facture: Facture | null; onClose: () => void; onSaved: () => void }) {
  const { can } = useApp()
  const toast = useToast()
  const vente = type === 'vente'
  const ro = !can('tva.saisir') || facture?.ecriture_statut === 'validee'
  const [comptes, setComptes] = useState<CompteSaisie[]>([])
  const [journals, setJournals] = useState<Journal[]>([])
  const [numero, setNumero] = useState(facture?.numero ?? '')
  const [date, setDate] = useState(facture?.date ?? today())
  const [echeance, setEcheance] = useState(facture?.echeance ?? '')
  const [tiers, setTiers] = useState(facture?.tiers_numero ?? '')
  const [libelle, setLibelle] = useState(facture?.libelle ?? '')
  const [journal, setJournal] = useState<number | ''>(facture?.journal ?? '')
  const [lignes, setLignes] = useState<LigneForm[]>(() => facture?.lignes.length
    ? facture.lignes.map((l) => ({ key: seq++, compte: l.compte_numero, libelle: l.libelle, ht: formatMontant(l.montant_ht), taux: String(Number(l.taux_tva)) }))
    : [emptyLine()])
  const [valider, setValider] = useState(false)
  const [datePaie, setDatePaie] = useState('')
  const [mode, setMode] = useState('4')
  const [errors, setErrors] = useState<Record<string, string[] | string>>({})
  const [busy, setBusy] = useState(false)

  const loadComptes = useCallback(() => api<CompteSaisie[]>('/ecritures/comptes/').then(setComptes), [])
  useEffect(() => {
    loadComptes()
    api<Journal[] | { results: Journal[] }>('/journals/').then((r) => {
      const js = (Array.isArray(r) ? r : r.results).filter((j) => j.est_actif && j.type_journal === type)
      setJournals(js)
      if (!facture && js.length) setJournal(js[0].id)
    })
  }, []) // eslint-disable-line

  const racine = vente ? '342' : '441'
  const tiersList = useMemo(() => comptes.filter((c) => {
    if (c.type === 'auxiliaire') { const coll = comptes.find((x) => x.id === c.compte_collectif); return !!coll && coll.numero.startsWith(racine) }
    return c.numero.startsWith(racine)
  }), [comptes, racine])
  const ligneComptes = useMemo(() => comptes.filter((c) => c.type === 'general' && (vente ? c.numero.startsWith('7') : /^[623]/.test(c.numero))), [comptes, vente])
  const resolveIn = (list: CompteSaisie[]) => (txt: string) => {
    const t = txt.trim().replace(/\s/g, '').toUpperCase()
    if (!t) return undefined
    return list.find((c) => c.numero === t) ?? (/^\d+$/.test(t) ? list.find((c) => c.numero === t.padEnd(8, '0')) : undefined)
  }
  // tiers + collectifs (pour « + Nouveau client / fournisseur »), sans doublon
  const tiersOptions = useMemo(() => {
    const seen = new Set<number>()
    return tiersList.concat(comptes.filter((c) => c.collectif && c.numero.startsWith(racine))).filter((c) => !seen.has(c.id) && !!seen.add(c.id))
  }, [tiersList, comptes, racine])
  const resolveTiers = resolveIn(tiersOptions)
  const resolveLigne = resolveIn(ligneComptes)
  const tiersAcc = resolveTiers(tiers)

  const calc = lignes.map((l) => {
    const ht = parseMontant(l.ht) ?? 0
    const tva = round2(ht * Number(l.taux) / 100)
    return { ht, tva, ttc: round2(ht + tva) }
  })
  const tot = calc.reduce((a, c) => ({ ht: a.ht + c.ht, tva: a.tva + c.tva, ttc: a.ttc + c.ttc }), { ht: 0, tva: 0, ttc: 0 })
  const parTaux = TAUX.map((t) => ({ t, base: lignes.reduce((a, l, i) => a + (l.taux === t ? calc[i].ht : 0), 0), tva: lignes.reduce((a, l, i) => a + (l.taux === t ? calc[i].tva : 0), 0) })).filter((x) => x.base)

  const setLine = (key: number, patch: Partial<LigneForm>) => setLignes((ls) => ls.map((l) => (l.key === key ? { ...l, ...patch } : l)))

  const save = async () => {
    setBusy(true)
    setErrors({})
    try {
      const body = {
        type_facture: type, numero, date, echeance: echeance || null, tiers: tiersAcc?.id, libelle, journal: journal || null, valider,
        lignes: lignes.filter((l) => l.compte || l.ht).map((l) => ({ compte: resolveLigne(l.compte)?.id, libelle: l.libelle, montant_ht: parseMontant(l.ht) ?? l.ht, taux_tva: l.taux })),
      }
      const f = await api<Facture & { avertissements?: string[] }>(facture ? `/factures/${facture.id}/` : '/factures/', { method: facture ? 'PUT' : 'POST', body })
      if (datePaie && !facture?.date_paiement) {
        await api(`/factures/${f.id}/regler/`, { method: 'POST', body: { date: datePaie, mode } })
      }
      toast.ok(`Facture ${f.numero} enregistrée — TVA ${formatMontant(f.total_tva)}, TTC ${formatMontant(f.total_ttc)}.`)
      if (f.avertissements?.length) toast.info(f.avertissements.join(' '))
      onSaved()
    } catch (e) {
      const fe = e instanceof ApiError ? e.fields : {}
      setErrors(Object.keys(fe).length ? fe : { detail: [e instanceof Error ? e.message : String(e)] })
    } finally {
      setBusy(false)
    }
  }
  const err = (k: string) => { const v = errors[k]; return v ? (Array.isArray(v) ? v.join(' ') : v) : '' }

  return (
    <Modal title={facture ? `Facture ${vente ? 'de vente' : "d'achat"} ${facture.numero}` : `Nouvelle facture ${vente ? 'de vente' : "d'achat"}`} onClose={onClose} width={980}
      footer={<>
        {!ro && can('ecriture.valider') && <label className="check" style={{ marginRight: 'auto' }}><input type="checkbox" checked={valider} onChange={(e) => setValider(e.target.checked)} /> Valider l'écriture comptable</label>}
        <button className="btn" onClick={onClose}>{ro ? 'Fermer' : 'Annuler'}</button>
        {!ro && <button className="btn btn-primary" disabled={busy} onClick={save}>{busy ? 'Enregistrement…' : 'Enregistrer la facture'}</button>}
      </>}>
      {ro && facture?.ecriture_statut === 'validee' && <div className="alert alert-info">Écriture validée : la facture n'est plus modifiable (passez un avoir).</div>}
      <div className="fact-grid">
        <label className={`field${err('tiers') ? ' has-error' : ''}`}><span>{vente ? 'Client' : 'Fournisseur'}</span>
          <AccountPicker value={tiers} onChange={setTiers} comptes={tiersOptions}
            resolve={resolveTiers} disabled={ro} onCreated={async () => { await loadComptes() }} />
          {tiersAcc && <small className="muted">{tiersAcc.libelle}</small>}
          {err('tiers') && <small className="error">{err('tiers')}</small>}
        </label>
        <label className={`field${err('numero') ? ' has-error' : ''}`}><span>N° de facture</span>
          <input className="mono" value={numero} disabled={ro} onChange={(e) => setNumero(e.target.value)} placeholder={vente ? 'FV-2026-001' : 'n° du fournisseur'} />
          {err('numero') && <small className="error">{err('numero')}</small>}
        </label>
        <label className={`field${err('date') ? ' has-error' : ''}`}><span>Date de facture</span>
          <input type="date" value={date} disabled={ro} onChange={(e) => setDate(e.target.value)} />
          {err('date') && <small className="error">{err('date')}</small>}
        </label>
        <label className="field"><span>Échéance</span><input type="date" value={echeance} disabled={ro} onChange={(e) => setEcheance(e.target.value)} /></label>
        <label className="field"><span>Journal</span>
          <select value={journal} disabled={ro} onChange={(e) => setJournal(Number(e.target.value) || '')}>
            {journals.map((j) => <option key={j.id} value={j.id}>{j.code} — {j.libelle}</option>)}
          </select>
        </label>
        <label className="field wide"><span>Désignation</span><input value={libelle} disabled={ro} onChange={(e) => setLibelle(e.target.value)} placeholder={vente ? 'Prestation de services mars' : 'Achat fournitures'} /></label>
      </div>

      <table className="table fact-lines">
        <thead><tr><th style={{ width: 200 }}>Compte {vente ? '(produit, classe 7)' : '(charge 6 / immobilisation 2)'}</th><th>Libellé</th><th className="right" style={{ width: 130 }}>Montant HT</th><th style={{ width: 90 }}>Taux TVA</th><th className="right" style={{ width: 120 }}>TVA</th><th className="right" style={{ width: 130 }}>TTC</th><th style={{ width: 30 }} /></tr></thead>
        <tbody>
          {lignes.map((l, i) => {
            const c = resolveLigne(l.compte)
            return (
              <tr key={l.key}>
                <td>
                  <AccountPicker value={l.compte} onChange={(v) => setLine(l.key, { compte: v })} comptes={ligneComptes} resolve={resolveLigne} disabled={ro} onCreated={async () => { await loadComptes() }} />
                  <small className="acc-hint name">{c?.libelle ?? ''}{c?.numero.startsWith('2') ? ' · TVA sur immobilisation' : ''}</small>
                </td>
                <td><input value={l.libelle} disabled={ro} placeholder={c?.libelle} onChange={(e) => setLine(l.key, { libelle: e.target.value })} /></td>
                <td><input className="num" inputMode="decimal" value={l.ht} disabled={ro} onChange={(e) => setLine(l.key, { ht: e.target.value })}
                  onBlur={(e) => { const v = parseMontant(e.target.value); if (v !== null) setLine(l.key, { ht: formatMontant(v) }) }}
                  onKeyDown={(e) => { if (e.key === 'Enter' && i === lignes.length - 1) setLignes((ls) => [...ls, emptyLine()]) }} /></td>
                <td><select value={l.taux} disabled={ro} onChange={(e) => setLine(l.key, { taux: e.target.value })}>{TAUX.map((t) => <option key={t} value={t}>{t} %</option>)}</select></td>
                <td className="right mono">{formatMontant(calc[i].tva)}</td>
                <td className="right mono">{formatMontant(calc[i].ttc)}</td>
                <td>{!ro && lignes.length > 1 && <button className="icon-btn" onClick={() => setLignes((ls) => ls.filter((x) => x.key !== l.key))}>×</button>}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
      {err('lignes') && <div className="alert alert-error">{err('lignes')}</div>}
      <div className="fact-foot">
        {!ro ? <button className="btn btn-sm" onClick={() => setLignes((ls) => [...ls, emptyLine()])}>+ Ajouter une ligne</button> : <span />}
        <div className="fact-totals">
          {parTaux.length > 1 && parTaux.map((x) => <div key={x.t} className="muted small">TVA {x.t} % sur {formatMontant(x.base)} = {formatMontant(x.tva)}</div>)}
          <div><span>Total HT</span><b>{formatMontant(tot.ht)}</b></div>
          <div><span>TVA</span><b>{formatMontant(tot.tva)}</b></div>
          <div className="ttc"><span>Total TTC</span><b>{formatMontant(tot.ttc)}</b></div>
        </div>
      </div>
      {!ro && !facture?.date_paiement && (
        <div className="fact-pay">
          <label className="field-inline"><span>Date de paiement</span>
            <input type="date" className="compact" value={datePaie} onChange={(e) => setDatePaie(e.target.value)} /></label>
          <label className="field-inline"><span>Mode</span>
            <select className="compact" style={{ width: 'auto' }} value={mode} onChange={(e) => setMode(e.target.value)}>{MODES.map((m) => <option key={m.code} value={m.code}>{m.label}</option>)}</select></label>
          <small className="muted">{datePaie ? `L'écriture de règlement sera passée en ${mode === '1' ? 'caisse' : 'banque'}.` : `Laissez vide si la facture n'est pas encore ${vente ? 'encaissée' : 'payée'}.`}</small>
        </div>
      )}
      {facture?.date_paiement && <p className="muted small">{vente ? 'Encaissée' : 'Payée'} le {formatDate(facture.date_paiement)} ({facture.mode_paiement_label}).</p>}
      {err('detail') && <div className="alert alert-error">{err('detail')}</div>}
    </Modal>
  )
}

function ReglementDialog({ facture, onClose, onDone }: { facture: Facture; onClose: () => void; onDone: () => void }) {
  const toast = useToast()
  const [date, setDate] = useState(today())
  const [mode, setMode] = useState('4')
  const [compta, setCompta] = useState(true)
  const [busy, setBusy] = useState(false)
  const vente = facture.type_facture === 'vente'
  const go = async () => {
    setBusy(true)
    try {
      await api(`/factures/${facture.id}/regler/`, { method: 'POST', body: { date, mode, comptabiliser: compta } })
      toast.ok(`Facture ${facture.numero} ${vente ? 'encaissée' : 'payée'} le ${formatDate(date)}.`)
      onDone()
    } catch (e) { toast.error(e) } finally { setBusy(false) }
  }
  return (
    <Modal title={`${vente ? 'Encaissement' : 'Paiement'} — facture ${facture.numero}`} onClose={onClose} width={460}
      footer={<><button className="btn" onClick={onClose}>Annuler</button><button className="btn btn-primary" disabled={busy} onClick={go}>Enregistrer</button></>}>
      <p>{facture.tiers_libelle} — <b>{formatMontant(facture.total_ttc)}</b> TTC (TVA {formatMontant(facture.total_tva)})</p>
      <div className="form-grid">
        <label className="field"><span>Date de {vente ? "l'encaissement" : 'paiement'}</span><input type="date" value={date} onChange={(e) => setDate(e.target.value)} /></label>
        <label className="field"><span>Mode</span><select value={mode} onChange={(e) => setMode(e.target.value)}>{MODES.map((m) => <option key={m.code} value={m.code}>{m.label}</option>)}</select></label>
      </div>
      <label className="check"><input type="checkbox" checked={compta} onChange={(e) => setCompta(e.target.checked)} /> Passer l'écriture de règlement ({mode === '1' ? 'journal de caisse' : 'journal de banque'})</label>
      <p className="muted small">Au régime des encaissements, la TVA de cette facture est {vente ? 'due' : 'déductible'} dans la déclaration du mois de cette date.</p>
    </Modal>
  )
}

// =========================================================================== Déclaration

interface Periode {
  debut: string; fin: string; label: string; collectee: string; deductible: string; credit_anterieur: string
  tva_due: string; credit_reporter: string; declaration: number | null; statut: string | null; mode: string; ecriture: number | null
}
interface Calcul {
  debut: string; fin: string; mode: string
  collectee: { par_taux: { taux: string; base_ht: string; tva: string }[]; total_ht: string; total: string
    operations: { ecriture_id: number; date: string; journal: string; piece: string; tiers: string; ice: string; libelle: string; base_ht: string; taux: string; tva: string; taux_estime: boolean; date_paiement: string | null; brouillard: boolean }[] }
  deductible: { charges: { base_ht: string; tva: string }; immobilisations: { base_ht: string; tva: string }; total: string
    releve: { cle: string; compte: string; piece: string; mois: string; regime: string; prorata: string; mode_code: string; fournisseur_compte: string; ecriture_id: number; nature: string; numero_facture: string; date_facture: string; fournisseur: string; if: string; ice: string; designation: string; base_ht: string; taux: string; tva: string; ttc: string; date_paiement: string | null; mode_paiement: string; taux_estime: boolean; brouillard: boolean }[] }
  credit_anterieur: string; credit_anterieur_source: string; tva_due: string; credit_reporter: string; avertissements: string[]; brouillards: number
  periodicite: string; regime: string
}
interface Declaration { id: number; statut: string; mode: string; periodicite: string; debut: string; fin: string; donnees: Calcul; ecriture: number | null; ecriture_statut: string | null; ecriture_piece: string | null; date_depot: string | null; reference_depot: string }

const STATUT: Record<string, { label: string; tone: 'ok' | 'warn' | 'info' | 'neutral' }> = {
  brouillon: { label: 'Brouillon', tone: 'warn' }, validee: { label: 'Validée', tone: 'info' }, deposee: { label: 'Déposée', tone: 'ok' },
}

export function DeclarationTva() {
  const { fiscalYear, company, can } = useApp()
  const toast = useToast()
  const navigate = useNavigate()
  const [periodicite, setPeriodicite] = useState<string>(() => (company?.regime_tva === 'trimestrielle' ? 'trimestrielle' : 'mensuelle'))
  const [mode, setMode] = useState<string>(() => { try { return localStorage.getItem('compta.tva.mode') ?? 'encaissements' } catch { return 'encaissements' } })
  const [periodes, setPeriodes] = useState<Periode[] | null>(null)
  const [sel, setSel] = useState<Periode | null>(null)
  const [calc, setCalc] = useState<Calcul | null>(null)
  const [decl, setDecl] = useState<Declaration | null>(null)
  const [tab, setTab] = useState<'releve' | 'ventes'>('releve')
  const [busy, setBusy] = useState(false)
  const [depot, setDepot] = useState<{ date: string; ref: string } | null>(null)
  const [tous3455, setTous3455] = useState(true)
  const [edits, setEdits] = useState<Record<string, { designation?: string; prorata?: string }>>({})
  const [regimeEdit, setRegimeEdit] = useState<string | null>(null)
  const [edi, setEdi] = useState<{ erreurs: string[]; avertissements: string[]; lignes: number } | null>(null)

  const loadPeriodes = useCallback(async (keep?: Periode | null) => {
    if (!fiscalYear) return
    const r = await api<{ periodes: Periode[] }>('/tva/periodes/', { params: { fiscal_year: fiscalYear.id, periodicite, mode } })
    setPeriodes(r.periodes)
    const now = today()
    const target = keep ? r.periodes.find((x) => x.debut === keep.debut) : (r.periodes.slice().reverse().find((x) => x.debut <= now) ?? r.periodes[0])
    if (target) open(target)
  }, [fiscalYear, periodicite, mode]) // eslint-disable-line
  useEffect(() => { setPeriodes(null); loadPeriodes().catch((e) => toast.error(e)) }, [loadPeriodes]) // eslint-disable-line

  const open = async (pr: Periode) => {
    setSel(pr)
    setCalc(null)
    setDecl(null)
    setEdits({})
    setRegimeEdit(null)
    try {
      if (pr.declaration) {
        const d = await api<Declaration>(`/tva/declarations/${pr.declaration}/`)
        setDecl(d)
        if (d.statut !== 'brouillon') { setCalc(d.donnees); return }
      }
      setCalc(await api<Calcul>('/tva/calcul/', { params: { debut: pr.debut, fin: pr.fin, mode: pr.declaration ? pr.mode : mode, periodicite } }))
    } catch (e) { toast.error(e) }
  }

  const act = async (fn: () => Promise<unknown>, msg: string) => {
    setBusy(true)
    try { await fn(); toast.ok(msg); await loadPeriodes(sel) } catch (e) { toast.error(e) } finally { setBusy(false) }
  }
  const enregistrer = () => act(() => api('/tva/declarations/', { method: 'POST', body: { debut: sel!.debut, fin: sel!.fin, mode, periodicite } }), 'Déclaration enregistrée en brouillon.')
  const valider = () => act(async () => {
    let id = decl?.id
    if (!id) id = (await api<Declaration>('/tva/declarations/', { method: 'POST', body: { debut: sel!.debut, fin: sel!.fin, mode, periodicite } })).id
    await api(`/tva/declarations/${id}/valider/`, { method: 'POST', body: {} })
  }, "Déclaration validée — écriture de liquidation passée au journal OD.")
  const rouvrir = () => act(() => api(`/tva/declarations/${decl!.id}/rouvrir/`, { method: 'POST' }), 'Déclaration rouverte.')
  const deposer = () => act(() => api(`/tva/declarations/${decl!.id}/deposer/`, { method: 'POST', body: { date_depot: depot!.date, reference_depot: depot!.ref } }).then(() => setDepot(null)), 'Déclaration marquée déposée.')
  const exporter = async (fmt: 'pdf' | 'xlsx' | 'edi', forcer = false) => {
    try {
      if (decl) await download(`/tva/declarations/${decl.id}/exporter/`, { export: fmt, forcer: forcer ? 1 : undefined })
      else await download('/tva/calcul/', { debut: sel!.debut, fin: sel!.fin, mode, periodicite, export: fmt, forcer: forcer ? 1 : undefined })
      if (fmt === 'edi') { setEdi(null); toast.ok('Fichier ZIP du relevé téléchargé : à importer dans SIMPL-TVA (Envoi EDI).') }
    } catch (e) { toast.error(e) }
  }
  const controlerEdi = async () => {
    try {
      const params = decl ? { export: 'edi', controle: 1 } : { debut: sel!.debut, fin: sel!.fin, mode, periodicite, export: 'edi', controle: 1 }
      setEdi(await api(decl ? `/tva/declarations/${decl.id}/exporter/` : '/tva/calcul/', { params }))
    } catch (e) { toast.error(e) }
  }
  const dirty = Object.keys(edits).length > 0 || regimeEdit !== null
  const enregistrerReleve = () => act(async () => {
    const r = await api<Calcul & { declaration: number }>('/tva/releve/', { method: 'POST', body: { debut: sel!.debut, fin: sel!.fin, mode, periodicite, regime: regimeEdit ?? undefined, lignes: edits } })
    setEdits({}); setRegimeEdit(null); setCalc(r)
  }, 'Relevé des déductions enregistré.')
  const releveOk = decl?.statut === 'brouillon' || !decl
  const releveVisible = calc ? calc.deductible.releve.filter((r) => tous3455 || r.compte.startsWith('34552')) : []

  if (!fiscalYear) return <p className="empty">Choisissez un exercice.</p>
  const st = decl ? STATUT[decl.statut] : null
  const due = calc ? Number(calc.tva_due) : 0
  const credit = calc ? Number(calc.credit_reporter) : 0

  return (
    <div>
      <PageHeader title={`Déclaration de TVA ${fiscalYear.code}`}
        subtitle={<>Calcul automatique à partir des factures et des écritures : TVA facturée − TVA récupérable − crédit antérieur. Montants en {company?.devise === 'MAD' ? 'dirhams' : company?.devise}.</>}
        actions={<div className="row-gap">
          <div className="seg">
            <button className={periodicite === 'mensuelle' ? 'on' : ''} onClick={() => setPeriodicite('mensuelle')}>Mensuelle</button>
            <button className={periodicite === 'trimestrielle' ? 'on' : ''} onClick={() => setPeriodicite('trimestrielle')}>Trimestrielle</button>
          </div>
          <select className="compact" style={{ width: 'auto' }} value={mode} onChange={(e) => { setMode(e.target.value); try { localStorage.setItem('compta.tva.mode', e.target.value) } catch { /* */ } }}
            title="Régime de droit commun : encaissements">
            <option value="encaissements">Régime des encaissements</option>
            <option value="debits">Régime des débits (date de facture)</option>
          </select>
        </div>} />

      {!periodes ? <Loading /> : (
        <div className={`tva-periods ${periodicite}`}>
          {periodes.map((pr) => {
            const d = Number(pr.tva_due), c = Number(pr.credit_reporter)
            return (
              <button key={pr.debut} className={`tva-period${sel?.debut === pr.debut ? ' on' : ''}${pr.statut ? ' ' + pr.statut : ''}`} onClick={() => open(pr)}>
                <span className="tp-label">{pr.label}</span>
                <span className={`tp-amount ${d ? 'due' : c ? 'credit' : ''}`}>{d ? formatMontant(d) : c ? `Crédit ${formatMontant(c)}` : '—'}</span>
                <span className="tp-status">{pr.statut ? STATUT[pr.statut].label : d ? 'À déclarer' : 'Néant'}</span>
              </button>
            )
          })}
        </div>
      )}

      {sel && (
        <section className="card tva-detail">
          <div className="tva-detail-head">
            <div>
              <h2>{sel.label} <small className="muted">du {formatDate(sel.debut)} au {formatDate(sel.fin)}</small></h2>
              <div className="row-gap">
                {st ? <Badge tone={st.tone}>{st.label}</Badge> : <Badge>Non enregistrée</Badge>}
                <Badge tone="info">{(decl?.mode ?? mode) === 'encaissements' ? 'Encaissements' : 'Débits'}</Badge>
                {decl?.ecriture && <button className="link-btn" onClick={() => navigate(`/saisie?id=${decl.ecriture}`)}><Badge tone={decl.ecriture_statut === 'validee' ? 'ok' : 'warn'}>Écriture OD {decl.ecriture_piece}</Badge></button>}
                {decl?.date_depot && <small className="muted">déposée le {formatDate(decl.date_depot)} {decl.reference_depot && `· réf. ${decl.reference_depot}`}</small>}
              </div>
            </div>
            <div className="row-gap">
              <button className="btn btn-sm" onClick={() => exporter('xlsx')}>⬇ Excel</button>
              <button className="btn btn-sm" onClick={() => exporter('pdf')}>⬇ PDF</button>
              {(!decl || decl.statut === 'brouillon') && can('tva.saisir') && <button className="btn btn-sm" disabled={busy} onClick={enregistrer}>Enregistrer</button>}
              {(!decl || decl.statut === 'brouillon') && can('tva.declarer') && <button className="btn btn-sm btn-primary" disabled={busy || !calc} onClick={valider}>Valider + écriture de liquidation</button>}
              {decl?.statut === 'validee' && can('tva.declarer') && <button className="btn btn-sm btn-primary" disabled={busy} onClick={() => setDepot({ date: today(), ref: '' })}>Marquer déposée</button>}
              {decl && decl.statut !== 'brouillon' && can('tva.declarer') && <button className="btn btn-sm" disabled={busy} onClick={rouvrir}>Rouvrir</button>}
            </div>
          </div>

          {!calc ? <Loading /> : (
            <>
              <div className="tva-result">
                <div className="tr-box coll"><small>A · TVA facturée</small><b>{formatMontant(calc.collectee.total)}</b><span>sur {formatMontant(calc.collectee.total_ht)} HT</span></div>
                <div className="tr-op">−</div>
                <div className="tr-box ded"><small>B · TVA récupérable</small><b>{formatMontant(calc.deductible.total)}</b><span>charges {formatMontant(calc.deductible.charges.tva)} · immob. {formatMontant(calc.deductible.immobilisations.tva)}</span></div>
                <div className="tr-op">−</div>
                <div className="tr-box ant"><small>Crédit antérieur</small><b>{formatMontant(calc.credit_anterieur)}</b><span>{calc.credit_anterieur_source}</span></div>
                <div className="tr-op">=</div>
                <div className={`tr-box total ${due ? 'due' : 'credit'}`}><small>{due ? 'C · TVA due à payer' : 'D · Crédit à reporter'}</small><b>{formatMontant(due || credit)}</b><span>{due ? 'à verser au Trésor' : 'imputable sur la période suivante'}</span></div>
              </div>

              {calc.avertissements.length > 0 && <div className="alert alert-warn">{calc.avertissements.map((a, i) => <div key={i}>• {a}</div>)}</div>}

              <div className="tva-cols">
                <table className="table dense">
                  <thead><tr><th>TVA facturée par taux</th><th className="right">Base HT</th><th className="right">TVA</th></tr></thead>
                  <tbody>
                    {calc.collectee.par_taux.map((t) => <tr key={t.taux}><td>Opérations au taux de {Number(t.taux)} %</td><td className="right">{formatMontant(t.base_ht)}</td><td className="right">{formatMontant(t.tva)}</td></tr>)}
                    {!calc.collectee.par_taux.length && <tr><td colSpan={3} className="muted">Aucune opération imposable.</td></tr>}
                  </tbody>
                  <tfoot><tr><td><b>Total</b></td><td className="right"><b>{formatMontant(calc.collectee.total_ht)}</b></td><td className="right"><b>{formatMontant(calc.collectee.total)}</b></td></tr></tfoot>
                </table>
                <table className="table dense">
                  <thead><tr><th>TVA récupérable</th><th className="right">Base HT</th><th className="right">TVA</th></tr></thead>
                  <tbody>
                    <tr><td>Sur achats et charges</td><td className="right">{formatMontant(calc.deductible.charges.base_ht)}</td><td className="right">{formatMontant(calc.deductible.charges.tva)}</td></tr>
                    <tr><td>Sur immobilisations</td><td className="right">{formatMontant(calc.deductible.immobilisations.base_ht)}</td><td className="right">{formatMontant(calc.deductible.immobilisations.tva)}</td></tr>
                  </tbody>
                  <tfoot><tr><td><b>Total</b></td><td /><td className="right"><b>{formatMontant(calc.deductible.total)}</b></td></tr></tfoot>
                </table>
              </div>

              <div className="seg" style={{ margin: '14px 0 8px' }}>
                <button className={tab === 'releve' ? 'on' : ''} onClick={() => setTab('releve')}>Relevé des déductions ({calc.deductible.releve.length})</button>
                <button className={tab === 'ventes' ? 'on' : ''} onClick={() => setTab('ventes')}>TVA facturée — détail ({calc.collectee.operations.length})</button>
              </div>
              {tab === 'releve' ? (
                <>
                  <div className="releve-bar">
                    <div className="seg">
                      <button className={!tous3455 ? 'on' : ''} onClick={() => setTous3455(false)}>34552 (charges) seulement</button>
                      <button className={tous3455 ? 'on' : ''} onClick={() => setTous3455(true)}>Tous les comptes 3455 (34551, 34552…)</button>
                    </div>
                    <span className="muted small">{releveVisible.length} ligne(s) · TVA {formatMontant(releveVisible.reduce((a, r) => a + Number(r.tva), 0))}</span>
                    <span style={{ flex: 1 }} />
                    {dirty && can('tva.saisir') && <button className="btn btn-sm btn-primary" disabled={busy} onClick={enregistrerReleve}>Enregistrer le relevé</button>}
                    <button className="btn btn-sm" onClick={controlerEdi} title="Fichier XML zippé au format DGI, à importer dans SIMPL-TVA">⬇ ZIP SIMPL-TVA</button>
                  </div>
                  <div className="table-scroll">
                    <table className="table dense table-hover releve-dgi">
                      <thead><tr><th>N° pièce</th><th>N° facture</th><th>Fournisseur</th><th>ICE</th><th>IF</th><th style={{ minWidth: 200 }}>Désignation</th><th className="right">Montant HT</th><th>Taux</th><th className="right">Montant TVA</th><th className="right">Montant TTC</th><th>Mois</th><th>Régime</th><th>Prorata</th><th>Paiement</th></tr></thead>
                      <tbody>
                        {releveVisible.map((r, i) => {
                          const e = edits[r.cle] ?? {}
                          const regime = regimeEdit ?? r.regime
                          return (
                            <tr key={r.cle}>
                              <td className="mono"><button className="link-btn" onClick={() => navigate(`/saisie?id=${r.ecriture_id}`)}>{r.piece}</button></td>
                              <td className="mono">{r.numero_facture}</td><td>{r.fournisseur}</td>
                              <td className={`mono small${r.ice?.length === 15 ? '' : ' cell-warn'}`}>{r.ice || '—'}</td>
                              <td className={`mono small${r.if ? '' : ' cell-warn'}`}>{r.if || '—'}</td>
                              <td>{releveOk && can('tva.saisir')
                                ? <input className="cell-input" value={e.designation ?? r.designation} onChange={(ev) => setEdits({ ...edits, [r.cle]: { ...e, designation: ev.target.value } })} />
                                : r.designation}</td>
                              <td className="right">{formatMontant(r.base_ht)}</td>
                              <td>{Number(r.taux)} %{r.taux_estime && <span className="muted" title="Taux déduit du HT de l'écriture"> *</span>}</td>
                              <td className="right">{formatMontant(r.tva)}</td>
                              <td className="right">{formatMontant(r.ttc)}</td>
                              <td>{r.mois}</td>
                              <td>{i === 0 && releveOk && can('tva.saisir')
                                ? <select className="cell-input" value={regime} onChange={(ev) => setRegimeEdit(ev.target.value)} title="1 = mensuel, 2 = trimestriel — s'applique à toutes les lignes"><option value="1">1</option><option value="2">2</option></select>
                                : regime}</td>
                              <td>{releveOk && can('tva.saisir')
                                ? <input className="cell-input num" style={{ width: 56 }} value={e.prorata ?? r.prorata} onChange={(ev) => setEdits({ ...edits, [r.cle]: { ...e, prorata: ev.target.value } })} />
                                : r.prorata}</td>
                              <td className="small">{r.date_paiement ? `${r.mode_paiement} · ${formatDate(r.date_paiement)}` : <span className="cell-warn">non rapprochée</span>}{r.brouillard && <> <Badge tone="warn">brouillard</Badge></>}</td>
                            </tr>
                          )
                        })}
                        {!releveVisible.length && <tr><td colSpan={14} className="empty">Aucune TVA déductible sur la période.</td></tr>}
                      </tbody>
                      {releveVisible.length > 0 && <tfoot><tr><td colSpan={6}><b>Total</b></td>
                        <td className="right"><b>{formatMontant(releveVisible.reduce((a, r) => a + Number(r.base_ht), 0))}</b></td><td />
                        <td className="right"><b>{formatMontant(releveVisible.reduce((a, r) => a + Number(r.tva), 0))}</b></td>
                        <td className="right"><b>{formatMontant(releveVisible.reduce((a, r) => a + Number(r.ttc), 0))}</b></td><td colSpan={4} /></tr></tfoot>}
                    </table>
                  </div>
                  <p className="muted small">Régime : 1 = mensuel, 2 = trimestriel (choisi sur la première ligne, appliqué à toutes). Cases orange : IF / ICE du fournisseur à compléter (fiche du tiers) ou facture non rapprochée de son paiement.</p>
                </>
) : (
                <div className="table-scroll">
                  <table className="table dense table-hover">
                    <thead><tr><th>Date</th><th>Jnl</th><th>Pièce</th><th>Client</th><th>Libellé</th><th className="right">Base HT</th><th>Taux</th><th className="right">TVA</th><th>Encaissement</th></tr></thead>
                    <tbody>
                      {calc.collectee.operations.map((o, i) => (
                        <tr key={i} className="clickable" onClick={() => navigate(`/saisie?id=${o.ecriture_id}`)}>
                          <td>{formatDate(o.date)}</td><td><Badge>{o.journal}</Badge></td><td className="mono">{o.piece}</td><td>{o.tiers}</td><td className="muted">{o.libelle}</td>
                          <td className="right">{formatMontant(o.base_ht)}</td><td>{Number(o.taux)} %{o.taux_estime && <span className="muted"> *</span>}</td>
                          <td className="right">{formatMontant(o.tva)}</td><td>{o.date_paiement ? formatDate(o.date_paiement) : <span className="muted">—</span>}{o.brouillard && <> <Badge tone="warn">brouillard</Badge></>}</td>
                        </tr>
                      ))}
                      {!calc.collectee.operations.length && <tr><td colSpan={9} className="empty">Aucune TVA facturée sur la période.</td></tr>}
                    </tbody>
                  </table>
                </div>
              )}
              <p className="muted small">* taux déduit du montant HT de l'écriture (écriture saisie hors module Factures). Document de travail : à vérifier avant dépôt sur SIMPL-TVA ; prorata de déduction, retenues à la source et régimes particuliers non traités.</p>
            </>
          )}
        </section>
      )}
      {edi && (
        <Modal title="Fichier ZIP pour SIMPL-TVA" onClose={() => setEdi(null)} width={620}
          footer={<><button className="btn" onClick={() => setEdi(null)}>Fermer</button>
            <button className="btn btn-primary" disabled={edi.erreurs.length > 0} onClick={() => exporter('edi', true)}>{edi.avertissements.length ? 'Télécharger quand même' : 'Télécharger le ZIP'}</button></>}>
          <p>Relevé des déductions : <b>{edi.lignes}</b> ligne(s), XML <code>DeclarationReleveDeduction</code> compressé en ZIP (à importer dans SIMPL-TVA → Envoi EDI, avec une déclaration de la même période à l'état brouillon).</p>
          {edi.erreurs.length > 0 && <div className="alert alert-error">{edi.erreurs.map((x, i) => <div key={i}>• {x}</div>)}</div>}
          {edi.avertissements.length > 0 && <div className="alert alert-warn" style={{ maxHeight: 260, overflow: 'auto' }}>{edi.avertissements.map((x, i) => <div key={i}>• {x}</div>)}</div>}
          {!edi.erreurs.length && !edi.avertissements.length && <div className="alert alert-info">Contrôles OK ✓</div>}
        </Modal>
      )}
      {depot && (
        <Modal title="Déclaration déposée" onClose={() => setDepot(null)} width={440}
          footer={<><button className="btn" onClick={() => setDepot(null)}>Annuler</button><button className="btn btn-primary" disabled={busy} onClick={deposer}>Enregistrer</button></>}>
          <div className="form-grid">
            <label className="field"><span>Date de dépôt</span><input type="date" value={depot.date} onChange={(e) => setDepot({ ...depot, date: e.target.value })} /></label>
            <label className="field"><span>Référence (accusé SIMPL)</span><input value={depot.ref} onChange={(e) => setDepot({ ...depot, ref: e.target.value })} /></label>
          </div>
        </Modal>
      )}
    </div>
  )
}
