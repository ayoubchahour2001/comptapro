import { Fragment, useCallback, useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { api, download } from '../api'
import { PeriodFilter, usePeriod } from '../components/PeriodFilter'
import { Badge, Loading, PageHeader, useToast } from '../components/ui'
import { useApp } from '../context/AppContext'
import { deviseSymbole, formatDate, formatMontant } from '../format'

type Num = string | number
const m = (v: Num | undefined | null) => (v === undefined || v === null || Number(v) === 0 ? '' : formatMontant(v))
const m0 = (v: Num | undefined | null) => (v === undefined || v === null ? '' : formatMontant(v))
const signed = (v: Num | undefined | null) => (v === undefined || v === null || v === '' ? '' : (Number(v) < 0 ? '−' : '') + formatMontant(Math.abs(Number(v))))

function ExportButtons({ path, params }: { path: string; params: Record<string, string | number | boolean | undefined> }) {
  const toast = useToast()
  const go = (exp: string) => download(path, { ...params, export: exp }).catch((e) => toast.error(e))
  return (
    <>
      <button className="btn" onClick={() => go('xlsx')}>⭳ Excel</button>
      <button className="btn" onClick={() => go('pdf')}>⭳ PDF</button>
      <button className="btn" onClick={() => window.print()}>Imprimer</button>
    </>
  )
}

/* ================================================================ Balance */

interface BalLine { compte_id: number; numero: string; libelle: string; classe: string; collectif: string | null; debit: string; credit: string; solde_debiteur: string; solde_crediteur: string }
interface BalData { lignes: BalLine[]; totaux: Record<string, string>; classes: (Record<string, string> & { classe: string; libelle: string })[]; equilibree: boolean }

export function Balance({ auxiliaire = false }: { auxiliaire?: boolean }) {
  const { fiscalYear, company } = useApp()
  const toast = useToast()
  const navigate = useNavigate()
  const p = usePeriod()
  const [sp] = useSearchParams()
  const [f, setF] = useState({ classe: sp.get('classe') ?? '', compte_debut: '', compte_fin: '', collectif: '', validees: false })
  const [sansMvt, setSansMvt] = useState<boolean>(() => { try { return localStorage.getItem(`compta.balance.sansmvt.${auxiliaire ? 'a' : 'g'}`) !== '0' } catch { return true } })
  const [data, setData] = useState<BalData | null>(null)
  const params = { fiscal_year: fiscalYear?.id, date_debut: p.debut, date_fin: p.fin, type: auxiliaire ? 'auxiliaire' : 'general', ...f, validees: f.validees ? 1 : undefined, sans_mouvement: sansMvt ? 1 : undefined } as Record<string, string | number | boolean | undefined>
  const load = useCallback(async () => {
    if (!fiscalYear) return
    setData(await api<BalData>('/etats/balance/', { params }))
  }, [JSON.stringify(params)]) // eslint-disable-line
  useEffect(() => {
    const t = setTimeout(() => load().catch((e) => toast.error(e)), 200)
    return () => clearTimeout(t)
  }, [load, company?.id]) // eslint-disable-line

  const rows: { kind: 'line' | 'sub'; l: BalLine | Record<string, string> }[] = []
  if (data) {
    let cur: string | null = null
    for (const l of data.lignes) {
      if (!auxiliaire && cur !== null && l.classe !== cur) rows.push({ kind: 'sub', l: data.classes.find((c) => c.classe === cur)! })
      cur = l.classe
      rows.push({ kind: 'line', l })
    }
    if (!auxiliaire && cur !== null) rows.push({ kind: 'sub', l: data.classes.find((c) => c.classe === cur)! })
  }
  const gl = (l: BalLine) => navigate(`/balance/grand-livre?compte=${encodeURIComponent(l.numero)}&type=${auxiliaire ? 'auxiliaire' : 'general'}`)

  return (
    <div>
      <PageHeader title={auxiliaire ? 'Balance auxiliaire' : 'Balance générale'}
        subtitle={<>{company?.raison_sociale} — exercice {fiscalYear?.code}. Cliquez sur un compte pour ouvrir son grand livre.</>}
        actions={<ExportButtons path="/etats/balance/" params={params} />} />
      <div className="toolbar wrap">
        <PeriodFilter p={p} />
        {auxiliaire ? (
          <div className="seg">
            {[['', 'Tous les tiers'], ['client', 'Clients'], ['fournisseur', 'Fournisseurs'], ['personnel', 'Personnel']].map(([v, l]) => (
              <button key={v} className={f.collectif === v ? 'on' : ''} onClick={() => setF({ ...f, collectif: v })}>{l}</button>
            ))}
          </div>
        ) : (
          <select className="compact" value={f.classe} onChange={(e) => setF({ ...f, classe: e.target.value })}>
            <option value="">Toutes les classes</option>
            {['1', '2', '3', '4', '5', '6', '7', '8'].map((c) => <option key={c} value={c}>Classe {c}</option>)}
          </select>
        )}
        <input className="compact mono" style={{ width: 130, minWidth: 0 }} placeholder="Du compte" value={f.compte_debut} onChange={(e) => setF({ ...f, compte_debut: e.target.value.toUpperCase() })} />
        <input className="compact mono" style={{ width: 130, minWidth: 0 }} placeholder="Au compte" value={f.compte_fin} onChange={(e) => setF({ ...f, compte_fin: e.target.value.toUpperCase() })} />
        <label className="check"><input type="checkbox" checked={f.validees} onChange={(e) => setF({ ...f, validees: e.target.checked })} /> Écritures validées uniquement</label>
        <label className="check"><input type="checkbox" checked={sansMvt} onChange={(e) => { setSansMvt(e.target.checked); try { localStorage.setItem(`compta.balance.sansmvt.${auxiliaire ? 'a' : 'g'}`, e.target.checked ? '1' : '0') } catch { /* */ } }} /> Afficher les comptes sans mouvement</label>
      </div>
      {!data ? <Loading /> : (
        <section className="card flush print-area">
          <table className="table dense etat">
            <thead>
              <tr><th style={{ width: 120 }}>Compte</th><th>Intitulé</th><th className="right">Total débit</th><th className="right">Total crédit</th><th className="right">Solde débiteur</th><th className="right">Solde créditeur</th></tr>
            </thead>
            <tbody>
              {rows.map((r, i) => r.kind === 'line' ? (
                <tr key={i} className={`clickable${!Number(r.l.debit) && !Number(r.l.credit) ? ' row-zero' : ''}`} onClick={() => gl(r.l as BalLine)}>
                  <td className="mono">{(r.l as BalLine).numero}</td>
                  <td>{(r.l as BalLine).libelle}{auxiliaire && <span className="muted small"> · {(r.l as BalLine).collectif}</span>}</td>
                  <td className="right">{m(r.l.debit)}</td><td className="right">{m(r.l.credit)}</td>
                  <td className="right">{m(r.l.solde_debiteur)}</td><td className="right">{m(r.l.solde_crediteur)}</td>
                </tr>
              ) : (
                <tr key={i} className="row-sub">
                  <td>Classe {r.l.classe}</td><td>{r.l.libelle}</td>
                  <td className="right">{m0(r.l.debit)}</td><td className="right">{m0(r.l.credit)}</td>
                  <td className="right">{m0(r.l.solde_debiteur)}</td><td className="right">{m0(r.l.solde_crediteur)}</td>
                </tr>
              ))}
              {!data.lignes.length && <tr><td colSpan={6} className="empty">Aucun mouvement sur la période.</td></tr>}
            </tbody>
            <tfoot>
              <tr className="row-total">
                <td colSpan={2}>TOTAL GÉNÉRAL {!auxiliaire && (data.equilibree ? <Badge tone="ok">✓ Balance équilibrée</Badge> : <Badge tone="danger">Déséquilibrée</Badge>)}</td>
                <td className="right">{m0(data.totaux.debit)}</td><td className="right">{m0(data.totaux.credit)}</td>
                <td className="right">{m0(data.totaux.solde_debiteur)}</td><td className="right">{m0(data.totaux.solde_crediteur)}</td>
              </tr>
            </tfoot>
          </table>
        </section>
      )}
    </div>
  )
}

/* ================================================================ Grand livre */

interface GLLine { ecriture_id: number; date: string; journal: string; piece: string; libelle: string; contrepartie: string; debit: string; credit: string; solde: string; lettrage: string; statut: string }
interface GLAccount { compte_id: number; numero: string; libelle: string; report_debit: string; report_credit: string; lignes: GLLine[]; total_debit: string; total_credit: string; solde_final: string }

export function GrandLivre() {
  const { fiscalYear, company } = useApp()
  const toast = useToast()
  const navigate = useNavigate()
  const [sp] = useSearchParams()
  const p = usePeriod()
  const initial = sp.get('compte') ?? ''
  const [f, setF] = useState({ compte_debut: initial, compte_fin: initial, type: sp.get('type') ?? 'general', classe: '', validees: false })
  const [data, setData] = useState<{ comptes: GLAccount[]; tronque: boolean } | null>(null)
  const params = { fiscal_year: fiscalYear?.id, date_debut: p.debut, date_fin: p.fin, ...f, validees: f.validees ? 1 : undefined } as Record<string, string | number | boolean | undefined>
  const load = useCallback(async () => {
    if (!fiscalYear) return
    setData(await api('/etats/grand-livre/', { params }))
  }, [JSON.stringify(params)]) // eslint-disable-line
  useEffect(() => {
    const t = setTimeout(() => load().catch((e) => toast.error(e)), 250)
    return () => clearTimeout(t)
  }, [load, company?.id]) // eslint-disable-line
  const solde = (v: Num) => (Number(v) >= 0 ? <>{m0(v)} <small className="muted">D</small></> : <>{m0(Math.abs(Number(v)))} <small className="muted">C</small></>)

  return (
    <div>
      <PageHeader title="Grand livre" subtitle={<>Mouvements détaillés par compte avec solde progressif. Cliquez sur une ligne pour ouvrir l'écriture.</>}
        actions={<ExportButtons path="/etats/grand-livre/" params={params} />} />
      <div className="toolbar wrap">
        <div className="seg">
          <button className={f.type === 'general' ? 'on' : ''} onClick={() => setF({ ...f, type: 'general' })}>Général</button>
          <button className={f.type === 'auxiliaire' ? 'on' : ''} onClick={() => setF({ ...f, type: 'auxiliaire' })}>Auxiliaire (tiers)</button>
        </div>
        <PeriodFilter p={p} />
        <input className="compact mono" style={{ width: 130, minWidth: 0 }} placeholder="Du compte" value={f.compte_debut} onChange={(e) => setF({ ...f, compte_debut: e.target.value.toUpperCase() })} />
        <input className="compact mono" style={{ width: 130, minWidth: 0 }} placeholder="Au compte" value={f.compte_fin} onChange={(e) => setF({ ...f, compte_fin: e.target.value.toUpperCase() })} />
        {f.type === 'general' && (
          <select className="compact" value={f.classe} onChange={(e) => setF({ ...f, classe: e.target.value })}>
            <option value="">Toutes les classes</option>
            {['1', '2', '3', '4', '5', '6', '7'].map((c) => <option key={c} value={c}>Classe {c}</option>)}
          </select>
        )}
        <label className="check"><input type="checkbox" checked={f.validees} onChange={(e) => setF({ ...f, validees: e.target.checked })} /> Validées uniquement</label>
      </div>
      {!data ? <Loading /> : (
        <section className="card flush print-area">
          {data.tronque && <div className="alert alert-info" style={{ margin: 12 }}>Affichage limité : affinez la plage de comptes ou exportez en Excel / PDF.</div>}
          <table className="table dense etat">
            <thead><tr><th>Date</th><th>Jnl</th><th>Pièce</th><th>Libellé</th><th>Contrep.</th><th className="right">Débit</th><th className="right">Crédit</th><th className="right">Solde</th><th>Let.</th></tr></thead>
            <tbody>
              {data.comptes.map((g) => (
                <Fragment key={g.compte_id}>
                  <tr className="row-band"><td colSpan={9}><span className="mono">{g.numero}</span> — {g.libelle}</td></tr>
                  {(Number(g.report_debit) !== 0 || Number(g.report_credit) !== 0) && (
                    <tr className="row-muted"><td colSpan={5}>Report au {formatDate(p.debut)}</td><td className="right">{m(g.report_debit)}</td><td className="right">{m(g.report_credit)}</td><td className="right">{solde(Number(g.report_debit) - Number(g.report_credit))}</td><td /></tr>
                  )}
                  {g.lignes.map((l, i) => (
                    <tr key={i} className="clickable" onClick={() => navigate(`/saisie?id=${l.ecriture_id}`)}>
                      <td>{formatDate(l.date)}</td><td className="mono">{l.journal}</td><td className="mono">{l.piece}</td>
                      <td>{l.libelle}{l.statut === 'brouillard' && <span className="badge badge-warn" style={{ marginLeft: 6 }}>B</span>}</td>
                      <td className="mono small">{l.contrepartie}</td>
                      <td className="right">{m(l.debit)}</td><td className="right">{m(l.credit)}</td><td className="right">{solde(l.solde)}</td><td className="mono">{l.lettrage}</td>
                    </tr>
                  ))}
                  <tr className="row-sub"><td colSpan={5}>Total {g.numero}</td><td className="right">{m0(g.total_debit)}</td><td className="right">{m0(g.total_credit)}</td><td className="right">{solde(g.solde_final)}</td><td /></tr>
                </Fragment>
              ))}
              {!data.comptes.length && <tr><td colSpan={9} className="empty">Aucun mouvement pour ces critères.</td></tr>}
            </tbody>
          </table>
        </section>
      )}
    </div>
  )
}

/* ================================================================ Bilan / CPC */

interface BilanActifLine { code: string; libelle: string; brut: string; amort: string; net: string; net_n1?: string }
interface BilanData {
  actif: { titre: string; lignes: BilanActifLine[]; total: { brut: string; amort: string; net: string; net_n1?: string } }[]
  passif: { titre: string; lignes: { code: string; libelle: string; montant: string; montant_n1?: string }[]; total: string; total_n1?: string }[]
  total_actif: { brut: string; amort: string; net: string; net_n1?: string }
  total_passif: string
  total_passif_n1?: string
  resultat_net: string
  equilibre: boolean
  ecart: string
  exercice_precedent: string | null
  non_affectes: { numero: string; solde: string }[]
}
interface CpcData {
  sections: { code: string; libelle: string; sens: string; lignes: { libelle: string; montant: string; montant_n1?: string }[]; total: string; total_n1?: string }[]
  resultats: { code: string; libelle: string; montant: string; montant_n1?: string; apres: string }[]
  resultat_net: string
  exercice_precedent: string | null
  non_affectes: { numero: string; solde: string }[]
}

export function BilanCpc() {
  const { fiscalYear, company, range } = useApp()
  const toast = useToast()
  const [tab, setTab] = useState<'bilan' | 'cpc'>('bilan')
  const [dateFin, setDateFin] = useState(range?.fin ?? fiscalYear?.date_fin ?? '')
  const [validees, setValidees] = useState(false)
  const [bilan, setBilan] = useState<BilanData | null>(null)
  const [cpc, setCpc] = useState<CpcData | null>(null)
  useEffect(() => setDateFin(fiscalYear?.date_fin ?? ''), [fiscalYear?.id])
  const params = { fiscal_year: fiscalYear?.id, date_fin: dateFin, validees: validees ? 1 : undefined }
  useEffect(() => {
    if (!fiscalYear) return
    Promise.all([api<BilanData>('/etats/bilan/', { params }), api<CpcData>('/etats/cpc/', { params })])
      .then(([b, c]) => { setBilan(b); setCpc(c) })
      .catch((e) => toast.error(e))
  }, [fiscalYear?.id, dateFin, validees, company?.id]) // eslint-disable-line
  const n1 = bilan?.exercice_precedent

  return (
    <div>
      <PageHeader title="États financiers — Bilan et CPC"
        subtitle={<>Modèle CGNC (présentation simplifiée) — {company?.raison_sociale}, exercice {fiscalYear?.code}. À faire valider par l'expert-comptable avant usage officiel.</>}
        actions={<ExportButtons path={tab === 'bilan' ? '/etats/bilan/' : '/etats/cpc/'} params={params} />} />
      <div className="toolbar wrap">
        <div className="seg">
          <button className={tab === 'bilan' ? 'on' : ''} onClick={() => setTab('bilan')}>Bilan</button>
          <button className={tab === 'cpc' ? 'on' : ''} onClick={() => setTab('cpc')}>Compte de produits et charges</button>
        </div>
        <label className="inline">Arrêté au <input type="date" value={dateFin} min={fiscalYear?.date_debut} max={fiscalYear?.date_fin} onChange={(e) => setDateFin(e.target.value)} /></label>
        <label className="check"><input type="checkbox" checked={validees} onChange={(e) => setValidees(e.target.checked)} /> Écritures validées uniquement</label>
        {bilan && (bilan.equilibre ? <Badge tone="ok">✓ Actif = Passif</Badge> : <Badge tone="danger">Écart {formatMontant(bilan.ecart)}</Badge>)}
        {cpc && <Badge tone={Number(cpc.resultat_net) >= 0 ? 'ok' : 'warn'}>Résultat net : {signed(cpc.resultat_net)} {deviseSymbole(company?.devise)}</Badge>}
      </div>
      {(bilan?.non_affectes.length || cpc?.non_affectes.length) ? (
        <div className="alert alert-error">Comptes non rattachés à un poste : {[...(bilan?.non_affectes ?? []), ...(cpc?.non_affectes ?? [])].map((x) => x.numero).join(', ')}. Complétez le modèle (apps/etats/cgnc_etats.py).</div>
      ) : null}

      {tab === 'bilan' && (!bilan ? <Loading /> : (
        <div className="bilan-grid print-area">
          <section className="card flush">
            <table className="table dense etat">
              <thead><tr><th colSpan={2}>ACTIF</th><th className="right">Brut</th><th className="right">Amort. / prov.</th><th className="right">Net {fiscalYear?.code}</th>{n1 && <th className="right">Net {n1}</th>}</tr></thead>
              <tbody>
                {bilan.actif.map((g) => (
                  <Fragment key={g.titre}>
                    <tr className="row-band"><td colSpan={n1 ? 6 : 5}>{g.titre}</td></tr>
                    {g.lignes.map((l) => (
                      <tr key={l.code}><td className="muted" style={{ width: 28 }}>{l.code}</td><td>{l.libelle}</td><td className="right">{m(l.brut)}</td><td className="right">{m(l.amort)}</td><td className="right">{m(l.net)}</td>{n1 && <td className="right muted">{m(l.net_n1)}</td>}</tr>
                    ))}
                    <tr className="row-sub"><td /><td>Total</td><td className="right">{m0(g.total.brut)}</td><td className="right">{m0(g.total.amort)}</td><td className="right">{m0(g.total.net)}</td>{n1 && <td className="right">{m0(g.total.net_n1)}</td>}</tr>
                  </Fragment>
                ))}
              </tbody>
              <tfoot><tr className="row-total"><td colSpan={2}>TOTAL ACTIF</td><td className="right">{m0(bilan.total_actif.brut)}</td><td className="right">{m0(bilan.total_actif.amort)}</td><td className="right">{m0(bilan.total_actif.net)}</td>{n1 && <td className="right">{m0(bilan.total_actif.net_n1)}</td>}</tr></tfoot>
            </table>
          </section>
          <section className="card flush">
            <table className="table dense etat">
              <thead><tr><th colSpan={2}>PASSIF</th><th className="right">Exercice {fiscalYear?.code}</th>{n1 && <th className="right">Exercice {n1}</th>}</tr></thead>
              <tbody>
                {bilan.passif.map((g) => (
                  <Fragment key={g.titre}>
                    <tr className="row-band"><td colSpan={n1 ? 4 : 3}>{g.titre}</td></tr>
                    {g.lignes.map((l) => (
                      <tr key={l.code} className={l.code === 'A8' ? 'row-highlight' : ''}><td className="muted" style={{ width: 28 }}>{l.code}</td><td>{l.libelle}</td><td className="right">{signed(Number(l.montant) || '')}</td>{n1 && <td className="right muted">{signed(Number(l.montant_n1) || '')}</td>}</tr>
                    ))}
                    <tr className="row-sub"><td /><td>Total</td><td className="right">{signed(g.total)}</td>{n1 && <td className="right">{signed(g.total_n1)}</td>}</tr>
                  </Fragment>
                ))}
              </tbody>
              <tfoot><tr className="row-total"><td colSpan={2}>TOTAL PASSIF</td><td className="right">{m0(bilan.total_passif)}</td>{n1 && <td className="right">{m0(bilan.total_passif_n1)}</td>}</tr></tfoot>
            </table>
          </section>
        </div>
      ))}

      {tab === 'cpc' && (!cpc ? <Loading /> : (
        <section className="card flush print-area cpc">
          <table className="table dense etat">
            <thead><tr><th style={{ width: 50 }}>Réf.</th><th>Désignation</th><th className="right">Exercice {fiscalYear?.code}</th>{cpc.exercice_precedent && <th className="right">Exercice {cpc.exercice_precedent}</th>}</tr></thead>
            <tbody>
              {cpc.sections.map((s) => (
                <Fragment key={s.code}>
                  <tr className="row-band"><td>{s.code}</td><td colSpan={cpc.exercice_precedent ? 3 : 2}>{s.libelle}</td></tr>
                  {s.lignes.map((l) => (
                    <tr key={l.libelle}><td /><td>{l.libelle}</td><td className="right">{signed(Number(l.montant) || '')}</td>{cpc.exercice_precedent && <td className="right muted">{signed(Number(l.montant_n1) || '')}</td>}</tr>
                  ))}
                  <tr className="row-sub"><td /><td>Total {s.code}</td><td className="right">{m0(s.total)}</td>{cpc.exercice_precedent && <td className="right">{m0(s.total_n1)}</td>}</tr>
                  {cpc.resultats.filter((r) => r.apres === s.code).map((r) => (
                    <tr key={r.code} className={r.code === 'XIII' ? 'row-total' : 'row-result'}><td>{r.code}</td><td>{r.libelle}</td><td className="right">{signed(r.montant)}</td>{cpc.exercice_precedent && <td className="right">{signed(r.montant_n1)}</td>}</tr>
                  ))}
                </Fragment>
              ))}
            </tbody>
          </table>
        </section>
      ))}
    </div>
  )
}
