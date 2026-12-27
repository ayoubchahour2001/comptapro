import { Fragment, useCallback, useEffect, useState, type FormEvent } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { api, type Paginated } from '../api'
import { Badge, Field, PageHeader, fieldErrors, useToast } from '../components/ui'
import { useApp } from '../context/AppContext'
import { formatDateTime, formatEntier } from '../format'
import { NAV, PHASE_LABELS } from '../nav'
import type { AuditEntry, ReferenceAccount } from '../types'

/* -------------------------------------------------- Historique (§22.4) */

function Values({ v }: { v: Record<string, unknown> | null }) {
  const entries = Object.entries(v ?? {}).filter(([, val]) => val !== null && val !== '')
  if (!entries.length) return <span className="muted">—</span>
  return (
    <dl className="kv">
      {entries.map(([k, val]) => (
        <Fragment key={k}><dt>{k}</dt><dd>{val === null || val === '' ? '∅' : typeof val === 'object' ? JSON.stringify(val) : String(val)}</dd></Fragment>
      ))}
    </dl>
  )
}

export function AuditLog() {
  const { company } = useApp()
  const toast = useToast()
  const [f, setF] = useState({ action: '', user: '', date_debut: '', date_fin: '', q: '' })
  const [page, setPage] = useState(1)
  const [data, setData] = useState<Paginated<AuditEntry> | null>(null)
  const [open, setOpen] = useState<number | null>(null)
  const load = useCallback(async () => {
    setData(await api<Paginated<AuditEntry>>('/audit-logs/', { params: { ...f, page, page_size: 50 } }))
  }, [f, page])
  useEffect(() => {
    const t = setTimeout(() => load().catch((e) => toast.error(e)), 200)
    return () => clearTimeout(t)
  }, [load, company?.id]) // eslint-disable-line
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => { setF({ ...f, [k]: e.target.value }); setPage(1) }
  const pages = data ? Math.max(1, Math.ceil(data.count / 50)) : 1

  return (
    <div>
      <PageHeader title="Historique des opérations" subtitle="Journal non modifiable des opérations sensibles : qui, quand, quoi, avant / après, motif." />
      <div className="toolbar wrap">
        <select className="compact" value={f.action} onChange={set('action')}>
          <option value="">Toutes les actions</option>
          <option value="connexion">Connexions</option>
          <option value="societe">Société</option>
          <option value="membre">Droits des utilisateurs</option>
          <option value="exercice">Exercices</option>
          <option value="compte">Comptes</option>
          <option value="plan">Plan comptable</option>
        </select>
        <input className="compact" placeholder="Utilisateur" value={f.user} onChange={set('user')} />
        <input className="compact" placeholder="Objet" value={f.q} onChange={set('q')} />
        <label className="inline">Du <input type="date" value={f.date_debut} onChange={set('date_debut')} /></label>
        <label className="inline">au <input type="date" value={f.date_fin} onChange={set('date_fin')} /></label>
      </div>
      <section className="card flush">
        <table className="table">
          <thead><tr><th style={{ width: 150 }}>Date et heure</th><th>Utilisateur</th><th>Action</th><th>Objet</th><th>Motif</th><th /></tr></thead>
          <tbody>
            {data?.results.map((a) => (
              <Fragment key={a.id}>
                <tr className="clickable" onClick={() => setOpen(open === a.id ? null : a.id)}>
                  <td className="small">{formatDateTime(a.created_at)}</td>
                  <td className="mono">{a.username || '—'}</td>
                  <td><Badge tone={/reouverture|echec|retrait|desactivation/.test(a.action) ? 'warn' : 'neutral'}>{a.action_label}</Badge></td>
                  <td>{a.object_repr}</td>
                  <td className="small">{a.reason}</td>
                  <td className="right muted">{open === a.id ? '▾' : '▸'}</td>
                </tr>
                {open === a.id && (
                  <tr className="row-detail">
                    <td colSpan={6}>
                      <div className="diff">
                        <div><h4>Ancienne valeur</h4><Values v={a.old_values} /></div>
                        <div><h4>Nouvelle valeur</h4><Values v={a.new_values} /></div>
                        <div className="small muted">Adresse IP : {a.ip_address ?? '—'}</div>
                      </div>
                    </td>
                  </tr>
                )}
              </Fragment>
            ))}
            {data && !data.results.length && <tr><td colSpan={6} className="empty">Aucune opération.</td></tr>}
          </tbody>
        </table>
        {data && (
          <div className="table-foot">
            <span className="muted">{formatEntier(data.count)} opération(s)</span>
            <div className="pager">
              <button className="btn btn-sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>‹</button>
              <span>Page {page} / {pages}</span>
              <button className="btn btn-sm" disabled={page >= pages} onClick={() => setPage(page + 1)}>›</button>
            </div>
          </div>
        )}
      </section>
    </div>
  )
}

/* -------------------------------------------------- Référentiel CGNC */

export function Reference() {
  const [list, setList] = useState<ReferenceAccount[]>([])
  const [q, setQ] = useState('')
  useEffect(() => {
    const t = setTimeout(() => api<ReferenceAccount[]>('/reference-accounts/', { params: { q } }).then(setList), 150)
    return () => clearTimeout(t)
  }, [q])
  return (
    <div>
      <PageHeader title="Référentiel général — Plan comptable marocain (CGNC)"
        subtitle="Base commune à partir de laquelle chaque société construit son propre plan. À faire valider par un expert-comptable avant mise en production." />
      <div className="toolbar"><input className="search" placeholder="Rechercher un numéro ou un intitulé…" value={q} onChange={(e) => setQ(e.target.value)} autoFocus /></div>
      <section className="card flush">
        <table className="table">
          <tbody>
            {list.map((r) => (
              <tr key={r.id} className={r.numero.length === 1 ? 'ref-class' : r.numero.length === 2 ? 'ref-rubric' : ''}>
                <td className="mono" style={{ width: 110, paddingLeft: 12 + Math.min(r.numero.length - 1, 3) * 12 }}>{r.numero}</td>
                <td>{r.libelle}</td>
                <td className="right">
                  {r.type_collectif && <Badge tone="info">Collectif {r.type_collectif}</Badge>}{' '}
                  {r.lettrable && <Badge>Lettrable</Badge>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  )
}

/* -------------------------------------------------- Mot de passe */

export function ChangePassword() {
  const { user, refreshUser } = useApp()
  const toast = useToast()
  const navigate = useNavigate()
  const [f, setF] = useState({ old_password: '', new_password: '', confirm: '' })
  const [errors, setErrors] = useState<Record<string, string[]>>({})
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (f.new_password !== f.confirm) {
      setErrors({ confirm: ['Les deux mots de passe ne correspondent pas.'] })
      return
    }
    try {
      await api('/auth/change-password/', { method: 'POST', body: { old_password: f.old_password, new_password: f.new_password } })
      toast.ok('Mot de passe modifié.')
      await refreshUser()
      navigate(-1)
    } catch (err) {
      setErrors(fieldErrors(err))
      toast.error(err)
    }
  }
  return (
    <div className="narrow">
      <PageHeader title="Changer mon mot de passe" subtitle={user?.must_change_password ? 'Votre administrateur vous demande de définir un nouveau mot de passe.' : undefined} />
      <form className="card" onSubmit={submit}>
        <Field label="Mot de passe actuel" error={errors.old_password}><input type="password" autoComplete="current-password" value={f.old_password} onChange={(e) => setF({ ...f, old_password: e.target.value })} /></Field>
        <Field label="Nouveau mot de passe" error={errors.new_password} hint="10 caractères minimum, pas uniquement des chiffres"><input type="password" autoComplete="new-password" value={f.new_password} onChange={(e) => setF({ ...f, new_password: e.target.value })} /></Field>
        <Field label="Confirmer" error={errors.confirm}><input type="password" autoComplete="new-password" value={f.confirm} onChange={(e) => setF({ ...f, confirm: e.target.value })} /></Field>
        <button className="btn btn-primary">Enregistrer</button>
      </form>
    </div>
  )
}

/* -------------------------------------------------- Rubriques à venir */

const SOON_DETAILS: Record<string, string[]> = {
  '/journaux': ['Sélection société / exercice / journal / dates', 'Affichage date, pièce, compte, libellé, débit, crédit, lettrage', 'Colonnes configurables, recherche par montant et code de lettrage'],
  '/journaux/gestion': ['Journaux VE, AC, BQ, CA, OD, PA, IM fournis par défaut', 'Création, modification du code et du nom, désactivation', 'Comptes autorisés, colonnes et modèle d’import par journal'],
  '/saisie': ['Saisie multi-lignes avec contrôle débit = crédit en temps réel', 'Brouillard puis validation par un utilisateur autorisé', 'Détection de doublons, plusieurs onglets de saisie'],
}

export function ComingSoon() {
  const { pathname } = useLocation()
  const item = NAV.flatMap((s) => s.items ?? []).find((i) => i.to === pathname)
  return (
    <div className="narrow">
      <PageHeader title={item?.label ?? 'Rubrique à venir'} />
      <section className="card soon-card">
        <Badge tone="info">{item?.phase ? PHASE_LABELS[item.phase] : 'Prochaine phase'}</Badge>
        <p>Cette rubrique fait partie du découpage prévu au cahier des charges (§30). Les fondations (sociétés, exercices, plan comptable, droits, historique) sont en place pour l'accueillir.</p>
        {SOON_DETAILS[pathname] && <ul>{SOON_DETAILS[pathname].map((d) => <li key={d}>{d}</li>)}</ul>}
      </section>
    </div>
  )
}
