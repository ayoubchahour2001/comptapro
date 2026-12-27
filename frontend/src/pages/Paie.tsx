/**
 * Paie : tableau mensuel des salariés rempli par la comptable (le mois précédent par défaut).
 * Les jours d'absence donnent les jours travaillés (base 26 j) et le salaire brut du mois ;
 * le net est saisi ; les congés restants sont suivis (1,5 jour acquis par mois).
 */
import { useCallback, useEffect, useMemo, useState } from 'react'
import { api, download } from '../api'
import { Badge, Loading, Modal, PageHeader, useToast } from '../components/ui'
import { useApp } from '../context/AppContext'
import { formatDate, formatMontant, parseMontant } from '../format'

interface Ligne {
  salarie: number; cin: string; cnss: string; nom: string; prenom: string; poste: string; date_entree: string
  salaire_base: string; jours_ouvrables: string; jours_absence: string; jours_conges: string; jours_travailles: string
  primes: string; salaire_brut: string; brut_calcule: string; brut_manuel: boolean; salaire_net: string; notes: string
  conges_restants: string; enregistre: boolean
}
interface Etat { mois: string; lignes: Ligne[]; totaux: Record<string, string>; enregistre: boolean }
interface Salarie { id: number; matricule: string; cin: string; cnss: string; nom: string; prenom: string; poste: string; date_entree: string; date_sortie: string | null; salaire_base: string; conges_initial: string; notes: string }
type Edit = { jours_absence: string; jours_conges: string; primes: string; salaire_brut: string; brut_manuel: boolean; salaire_net: string }

const MOIS = ['janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre']
const moisPrec = () => { const d = new Date(); d.setDate(1); d.setMonth(d.getMonth() - 1); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}` }
const n = (v: string | number) => { const x = typeof v === 'number' ? v : parseMontant(String(v)); return x ?? 0 }
const r2 = (x: number) => Math.round(x * 100) / 100

export default function Paie() {
  const { can, company } = useApp()
  const toast = useToast()
  const [mois, setMois] = useState(moisPrec())
  const [etat, setEtat] = useState<Etat | null>(null)
  const [edits, setEdits] = useState<Record<number, Edit>>({})
  const [busy, setBusy] = useState(false)
  const [salarieForm, setSalarieForm] = useState<Salarie | 'new' | null>(null)
  const [fiche, setFiche] = useState<number | null>(null)
  const ro = !can('paie.gerer')

  const load = useCallback(() => {
    setEtat(null)
    api<Etat>('/paie/etat/', { params: { mois } }).then((e) => {
      setEtat(e)
      setEdits(Object.fromEntries(e.lignes.map((l) => [l.salarie, {
        jours_absence: String(Number(l.jours_absence)), jours_conges: String(Number(l.jours_conges)), primes: Number(l.primes) ? formatMontant(l.primes) : '',
        salaire_brut: formatMontant(l.salaire_brut), brut_manuel: l.brut_manuel, salaire_net: Number(l.salaire_net) ? formatMontant(l.salaire_net) : '',
      }])))
    }).catch((e) => toast.error(e))
  }, [mois]) // eslint-disable-line
  useEffect(load, [load, company?.id])

  // calcul instantané à l'écran (même règle que le serveur)
  const calc = useMemo(() => Object.fromEntries((etat?.lignes ?? []).map((l) => {
    const e = edits[l.salarie]
    if (!e) return [l.salarie, { trav: n(l.jours_travailles), brut: n(l.salaire_brut), conges: n(l.conges_restants) }]
    const trav = Math.max(0, n(l.jours_ouvrables) - n(e.jours_absence))
    const brutAuto = r2(n(l.salaire_base) * trav / 26 + n(e.primes))
    const deltaConges = n(e.jours_conges) - n(l.jours_conges)
    return [l.salarie, { trav, brut: e.brut_manuel ? n(e.salaire_brut) : brutAuto, brutAuto, conges: n(l.conges_restants) - deltaConges }]
  })) as Record<number, { trav: number; brut: number; brutAuto?: number; conges: number }>, [etat, edits])
  const tot = useMemo(() => (etat?.lignes ?? []).reduce((a, l) => ({ brut: a.brut + (calc[l.salarie]?.brut ?? 0), net: a.net + n(edits[l.salarie]?.salaire_net ?? 0) }), { brut: 0, net: 0 }), [etat, calc, edits])

  const set = (id: number, patch: Partial<Edit>) => setEdits((e) => ({ ...e, [id]: { ...e[id], ...patch } }))
  const save = async () => {
    setBusy(true)
    try {
      const lignes = (etat?.lignes ?? []).map((l) => {
        const e = edits[l.salarie]
        return { salarie: l.salarie, jours_absence: n(e.jours_absence), jours_conges: n(e.jours_conges), primes: n(e.primes),
          salaire_brut: e.brut_manuel ? n(e.salaire_brut) : undefined, brut_manuel: e.brut_manuel, salaire_net: n(e.salaire_net) }
      })
      await api('/paie/etat/', { method: 'PUT', body: { mois, lignes } })
      toast.ok(`État des salaires de ${libMois} enregistré.`)
      load()
    } catch (e) { toast.error(e) } finally { setBusy(false) }
  }
  const [y, m] = mois.split('-').map(Number)
  const libMois = `${MOIS[m - 1]} ${y}`
  const decal = (k: number) => { const d = new Date(y, m - 1 + k, 1); setMois(`${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`) }

  return (
    <div>
      <PageHeader title="Paie" subtitle={<>Tableau mensuel des salariés à remplir (par défaut le mois précédent : en novembre, l'état d'octobre). Les absences calculent les jours travaillés (base 26 jours) et le salaire brut.</>}
        actions={<div className="row-gap">
          {!ro && <button className="btn" onClick={() => setSalarieForm('new')}>+ Salarié</button>}
          <button className="btn" onClick={() => download('/paie/etat/', { mois, export: 'xlsx' }).catch((e) => toast.error(e))}>⬇ Excel</button>
        </div>} />
      <div className="paie-month">
        <button className="btn btn-sm" onClick={() => decal(-1)}>◀</button>
        <input type="month" className="compact" value={mois} onChange={(e) => e.target.value && setMois(e.target.value)} />
        <button className="btn btn-sm" onClick={() => decal(1)}>▶</button>
        <h2>État des salaires — {libMois}</h2>
        {etat && (etat.enregistre ? <Badge tone="ok">Enregistré</Badge> : <Badge tone="warn">À remplir</Badge>)}
      </div>
      {!etat ? <Loading /> : (
        <>
          <section className="card flush">
            <div className="table-scroll">
              <table className="table paie-table">
                <thead><tr>
                  <th>N° CIN</th><th>N° CNSS</th><th>Nom</th><th>Prénom</th><th>Date d'entrée</th>
                  <th className="right">Jours<br />d'absence</th><th className="right">Jours<br />travaillés</th><th className="right">Congés<br />pris</th>
                  <th className="right">Salaire<br />de base</th><th className="right">Primes</th><th className="right">Salaire brut</th><th className="right">Salaire net</th><th className="right">Congés<br />restants</th>
                </tr></thead>
                <tbody>
                  {etat.lignes.map((l) => {
                    const e = edits[l.salarie]
                    const c = calc[l.salarie]
                    return (
                      <tr key={l.salarie}>
                        <td className="mono">{l.cin}</td><td className="mono">{l.cnss || '—'}</td>
                        <td><button className="link-btn strong" onClick={() => setFiche(l.salarie)}>{l.nom}</button></td><td>{l.prenom}</td>
                        <td>{formatDate(l.date_entree)}</td>
                        <td><input className="cell-input num" disabled={ro} value={e?.jours_absence ?? ''} onChange={(ev) => set(l.salarie, { jours_absence: ev.target.value })} /></td>
                        <td className="right"><b>{c.trav}</b><small className="muted"> / {Number(l.jours_ouvrables)}</small></td>
                        <td><input className="cell-input num" disabled={ro} value={e?.jours_conges ?? ''} onChange={(ev) => set(l.salarie, { jours_conges: ev.target.value })} /></td>
                        <td className="right muted">{formatMontant(l.salaire_base)}</td>
                        <td><input className="cell-input num" disabled={ro} value={e?.primes ?? ''} placeholder="0,00" onChange={(ev) => set(l.salarie, { primes: ev.target.value })} /></td>
                        <td>{e?.brut_manuel
                          ? <input className="cell-input num manual" disabled={ro} value={e.salaire_brut} onChange={(ev) => set(l.salarie, { salaire_brut: ev.target.value })} onDoubleClick={() => set(l.salarie, { brut_manuel: false })} title="Saisi à la main — double-clic pour revenir au calcul" />
                          : <div className="right" title="Calculé : base × jours travaillés / 26 + primes — double-clic pour saisir" onDoubleClick={() => !ro && set(l.salarie, { brut_manuel: true, salaire_brut: formatMontant(c.brut) })}><b>{formatMontant(c.brut)}</b></div>}</td>
                        <td><input className="cell-input num" disabled={ro} value={e?.salaire_net ?? ''} placeholder="à saisir" onChange={(ev) => set(l.salarie, { salaire_net: ev.target.value })} /></td>
                        <td className="right"><Badge tone={c.conges < 0 ? 'danger' : 'info'}>{c.conges.toLocaleString('fr-FR')} j</Badge></td>
                      </tr>
                    )
                  })}
                  {!etat.lignes.length && <tr><td colSpan={13} className="empty">Aucun salarié présent ce mois-ci. Ajoutez-en avec « + Salarié ».</td></tr>}
                </tbody>
                {etat.lignes.length > 0 && <tfoot><tr><td colSpan={10}><b>Total ({etat.lignes.length} salarié(s))</b></td><td className="right"><b>{formatMontant(tot.brut)}</b></td><td className="right"><b>{formatMontant(tot.net)}</b></td><td /></tr></tfoot>}
              </table>
            </div>
          </section>
          {!ro && etat.lignes.length > 0 && <div className="lx-save"><span className="muted small">Brut : double-clic pour le saisir à la main.</span><button className="btn btn-primary" disabled={busy} onClick={save}>{busy ? 'Enregistrement…' : `Enregistrer l'état de ${libMois}`}</button></div>}
        </>
      )}
      {salarieForm && <SalarieDialog s={salarieForm === 'new' ? null : salarieForm} onClose={() => setSalarieForm(null)} onSaved={() => { setSalarieForm(null); load() }} />}
      {fiche && <FicheSalarie id={fiche} onClose={() => setFiche(null)} onEdit={(s) => { setFiche(null); setSalarieForm(s) }} />}
    </div>
  )
}

function SalarieDialog({ s, onClose, onSaved }: { s: Salarie | null; onClose: () => void; onSaved: () => void }) {
  const toast = useToast()
  const [f, setF] = useState({
    cin: s?.cin ?? '', cnss: s?.cnss ?? '', nom: s?.nom ?? '', prenom: s?.prenom ?? '', poste: s?.poste ?? '', matricule: s?.matricule ?? '',
    date_entree: s?.date_entree ?? '', date_sortie: s?.date_sortie ?? '', salaire_base: s ? formatMontant(s.salaire_base) : '', conges_initial: s ? String(Number(s.conges_initial)) : '0', notes: s?.notes ?? '',
  })
  const [err, setErr] = useState<Record<string, string[]>>({})
  const save = async () => {
    try {
      await api(s ? `/paie/salaries/${s.id}/` : '/paie/salaries/', { method: s ? 'PATCH' : 'POST', body: { ...f, date_sortie: f.date_sortie || null, salaire_base: n(f.salaire_base), conges_initial: n(f.conges_initial) } })
      toast.ok(`Salarié ${f.nom} ${f.prenom} enregistré.`)
      onSaved()
    } catch (e) { setErr((e as { fields?: Record<string, string[]> }).fields ?? { detail: [String(e)] }) }
  }
  const fld = (k: keyof typeof f, label: string, type = 'text', cls = '') => (
    <label className={`field${err[k] ? ' has-error' : ''}`}><span>{label}</span>
      <input type={type} className={cls} value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} />
      {err[k] && <small className="error">{err[k].join(' ')}</small>}</label>
  )
  return (
    <Modal title={s ? `Salarié ${s.nom} ${s.prenom}` : 'Nouveau salarié'} onClose={onClose} width={640}
      footer={<><button className="btn" onClick={onClose}>Annuler</button><button className="btn btn-primary" onClick={save}>Enregistrer</button></>}>
      <div className="form-grid">
        {fld('nom', 'Nom')}{fld('prenom', 'Prénom')}{fld('cin', 'N° CIN', 'text', 'mono')}{fld('cnss', 'N° CNSS', 'text', 'mono')}
        {fld('date_entree', "Date d'entrée", 'date')}{fld('date_sortie', 'Date de sortie', 'date')}
        {fld('salaire_base', 'Salaire de base brut mensuel', 'text', 'num')}{fld('conges_initial', 'Solde de congés à la reprise (jours)', 'text', 'num')}
        {fld('poste', 'Poste')}{fld('matricule', 'Matricule')}
      </div>
      {err.detail && <div className="alert alert-error">{err.detail.join(' ')}</div>}
    </Modal>
  )
}

interface Fiche extends Salarie {
  historique: { mois: string; jours_absence: string; jours_conges: string; jours_travailles: string; primes: string; salaire_brut: string; salaire_net: string }[]
  conges: { initial: string; acquis: string; pris: string; restants: string }; totaux: { primes: string; absences: string; brut: string; net: string }; anciennete_mois: number
}
function FicheSalarie({ id, onClose, onEdit }: { id: number; onClose: () => void; onEdit: (s: Salarie) => void }) {
  const { can } = useApp()
  const [f, setF] = useState<Fiche | null>(null)
  useEffect(() => { api<Fiche>(`/paie/salaries/${id}/fiche/`).then(setF) }, [id])
  return (
    <Modal title={f ? `${f.nom} ${f.prenom}` : 'Fiche salarié'} onClose={onClose} width={820}
      footer={<>{f && can('paie.gerer') && <button className="btn" onClick={() => onEdit(f)}>Modifier la fiche</button>}<button className="btn btn-primary" onClick={onClose}>Fermer</button></>}>
      {!f ? <Loading /> : (
        <>
          <div className="kpi-strip">
            <div className="kpi-mini"><small>Date d'entrée</small><b>{formatDate(f.date_entree)}</b><small>{Math.floor(f.anciennete_mois / 12)} an(s) {f.anciennete_mois % 12} mois</small></div>
            <div className="kpi-mini accent-cyan"><small>Congés restants</small><b>{Number(f.conges.restants).toLocaleString('fr-FR')} j</b><small>acquis {Number(f.conges.acquis)} · pris {Number(f.conges.pris)} · reprise {Number(f.conges.initial)}</small></div>
            <div className="kpi-mini accent-amber"><small>Primes (total)</small><b>{formatMontant(f.totaux.primes)}</b></div>
            <div className="kpi-mini accent-pink"><small>Jours d'absence (total)</small><b>{Number(f.totaux.absences)}</b></div>
          </div>
          <p className="muted small">CIN <b className="mono">{f.cin}</b> · CNSS <b className="mono">{f.cnss || '—'}</b> · {f.poste || 'poste non précisé'} · salaire de base {formatMontant(f.salaire_base)}{f.date_sortie && ` · sorti le ${formatDate(f.date_sortie)}`}</p>
          <table className="table dense">
            <thead><tr><th>Mois</th><th className="right">Absences</th><th className="right">Jours travaillés</th><th className="right">Congés pris</th><th className="right">Primes</th><th className="right">Brut</th><th className="right">Net</th></tr></thead>
            <tbody>
              {f.historique.map((h) => { const d = new Date(h.mois); return (
                <tr key={h.mois}><td>{MOIS[d.getMonth()]} {d.getFullYear()}</td><td className="right">{Number(h.jours_absence)}</td><td className="right">{Number(h.jours_travailles)}</td>
                  <td className="right">{Number(h.jours_conges)}</td><td className="right">{formatMontant(h.primes)}</td><td className="right">{formatMontant(h.salaire_brut)}</td><td className="right">{formatMontant(h.salaire_net)}</td></tr>) })}
              {!f.historique.length && <tr><td colSpan={7} className="empty">Aucun état de paie enregistré.</td></tr>}
            </tbody>
            {f.historique.length > 0 && <tfoot><tr><td colSpan={4}><b>Total</b></td><td className="right"><b>{formatMontant(f.totaux.primes)}</b></td><td className="right"><b>{formatMontant(f.totaux.brut)}</b></td><td className="right"><b>{formatMontant(f.totaux.net)}</b></td></tr></tfoot>}
          </table>
        </>
      )}
    </Modal>
  )
}
