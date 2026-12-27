import { useCallback, useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api'
import { useApp } from '../context/AppContext'
import { Badge, Modal, useToast } from '../components/ui'
import { DEVISES, formatDate, formatEntier, formatMontant } from '../format'
import { CreateCompany } from './Companies'

interface Exo { id: number; code: string; date_debut: string; date_fin: string; statut: string }
interface Dossier {
  id: number; raison_sociale: string; forme_juridique: string; ville: string; devise: string; is_active: boolean
  regime_tva: string; identifiant_fiscal: string; ice: string; exercices: Exo[]; exercice_courant: number | null
  chiffre_affaires: string; resultat: string; nb_ecritures: number; brouillards: number; derniere_saisie: string | null
}

/** Mes dossiers (§3.2) : toutes les sociétés, mini tableau de bord, choix de l'exercice. */
export default function SelectCompany() {
  const { user, selectCompany, logout, refreshUser } = useApp()
  const navigate = useNavigate()
  const toast = useToast()
  const [q, setQ] = useState('')
  const [busy, setBusy] = useState<number | null>(null)
  const [dossiers, setDossiers] = useState<Dossier[] | null>(null)
  const [fyChoice, setFyChoice] = useState<Record<number, number>>({})
  const [creating, setCreating] = useState(false)
  const [copying, setCopying] = useState(false)

  const load = useCallback(async (choice: Record<number, number> = fyChoice) => {
    const params: Record<string, number> = {}
    for (const [k, v] of Object.entries(choice)) params[`fy_${k}`] = v
    setDossiers(await api<Dossier[]>('/companies/tableau-de-bord/', { params }))
  }, [fyChoice])
  useEffect(() => { load().catch((e) => toast.error(e)) }, []) // eslint-disable-line

  const role = (id: number) => user?.companies?.find((c) => c.id === id)?.role_label ?? (user?.is_superuser ? 'Administrateur général' : '')
  const list = (dossiers ?? []).filter((c) => c.raison_sociale.toLowerCase().includes(q.toLowerCase()))

  const open = async (d: Dossier) => {
    setBusy(d.id)
    try {
      await selectCompany(d.id, fyChoice[d.id] ?? d.exercice_courant ?? undefined)
      navigate('/accueil')
    } catch (e) {
      toast.error(e)
    } finally {
      setBusy(null)
    }
  }
  const changeFy = (d: Dossier, fy: number) => {
    const next = { ...fyChoice, [d.id]: fy }
    setFyChoice(next)
    load(next).catch((e) => toast.error(e))
  }
  const changeDevise = async (d: Dossier, devise: string) => {
    try {
      await api(`/companies/${d.id}/`, { method: 'PATCH', body: { devise } })
      setDossiers((ds) => ds?.map((x) => (x.id === d.id ? { ...x, devise } : x)) ?? ds)
      toast.ok(`Devise de ${d.raison_sociale} : ${devise}.`)
    } catch (e) {
      toast.error(e)
    }
  }

  return (
    <div className="dossiers-screen">
      <header className="dossiers-head">
        <div>
          <h1>Bonjour {user?.first_name || user?.username}</h1>
          <p className="muted">Vos dossiers comptables. Choisissez l'exercice puis ouvrez la société.</p>
        </div>
        <div className="row-gap">
          {(dossiers?.length ?? 0) > 1 && <button className="btn" onClick={() => setCopying(true)}>Copier un plan comptable…</button>}
          {user?.is_superuser && <button className="btn btn-primary" onClick={() => setCreating(true)}>+ Nouvelle société</button>}
          <button className="btn btn-ghost" onClick={async () => { await logout(); navigate('/login') }}>Se déconnecter</button>
        </div>
      </header>
      {(dossiers?.length ?? 0) > 6 && (
        <input className="search dossiers-search" placeholder="Rechercher une société…" value={q} onChange={(e) => setQ(e.target.value)} autoFocus />
      )}
      {!dossiers ? <p className="loading">Chargement des dossiers…</p> : (
        <div className="dossiers-grid">
          {list.map((d) => {
            const fyId = fyChoice[d.id] ?? d.exercice_courant
            const fy = d.exercices.find((e) => e.id === fyId)
            const res = Number(d.resultat)
            return (
              <article key={d.id} className={`dossier${!d.is_active ? ' inactive' : ''}`}>
                <div className="dossier-top">
                  <span className="company-initial">{d.raison_sociale.replace(/^Soci[ée]t[ée]\s+/i, '')[0]?.toUpperCase()}</span>
                  <div className="dossier-id">
                    <strong>{d.raison_sociale}</strong>
                    <small>{[d.forme_juridique, d.ville].filter(Boolean).join(' · ')}{role(d.id) ? ` — ${role(d.id)}` : ''}</small>
                  </div>
                  <span className={`dossier-if${d.identifiant_fiscal ? '' : ' manquant'}`} title="Identifiant fiscal">IF {d.identifiant_fiscal || 'manquant'}</span>
                  {!d.is_active && <Badge>inactive</Badge>}
                </div>
                <div className="dossier-kpi">
                  <div>
                    <small>Chiffre d'affaires {fy ? fy.code : ''}</small>
                    <div className="kpi-line">
                      <b>{formatMontant(d.chiffre_affaires)}</b>
                      <select className="devise-select" value={d.devise} title="Devise du dossier" onChange={(e) => changeDevise(d, e.target.value)}>
                        {DEVISES.map((x) => <option key={x.code} value={x.code}>{x.code}</option>)}
                        {!DEVISES.some((x) => x.code === d.devise) && <option value={d.devise}>{d.devise}</option>}
                      </select>
                    </div>
                  </div>
                  <div>
                    <small>Résultat</small>
                    <b className={res < 0 ? 'neg' : 'pos'}>{formatMontant(d.resultat)}</b>
                  </div>
                </div>
                {fy && <div className="dossier-exo">Exercice {fy.code} : du <b>{formatDate(fy.date_debut)}</b> au <b>{formatDate(fy.date_fin)}</b> {fy.statut === 'cloture' && <Badge>clôturé</Badge>}</div>}
                <div className="dossier-meta">
                  <span>{formatEntier(d.nb_ecritures)} écriture(s)</span>
                  {d.brouillards > 0 && <Badge tone="warn">{d.brouillards} brouillard(s)</Badge>}
                  {d.derniere_saisie && <span className="muted">dernière saisie {formatDate(d.derniere_saisie)}</span>}
                </div>
                <div className="dossier-actions">
                  <label className="inline">
                    Exercice
                    <select value={fyId ?? ''} onChange={(e) => changeFy(d, Number(e.target.value))} disabled={!d.exercices.length}>
                      {!d.exercices.length && <option value="">aucun</option>}
                      {d.exercices.map((e) => <option key={e.id} value={e.id}>{e.code}{e.statut === 'cloture' ? ' 🔒' : ''}</option>)}
                    </select>
                  </label>
                  <button className="btn btn-primary" disabled={busy !== null} onClick={() => open(d)}>{busy === d.id ? 'Ouverture…' : 'Ouvrir →'}</button>
                </div>
              </article>
            )
          })}
          {user?.is_superuser && (
            <button className="dossier dossier-add" onClick={() => setCreating(true)}>
              <span>+</span>
              Ajouter une société
              <small>période d'exercice, régime de TVA, devise, plan comptable…</small>
            </button>
          )}
          {!dossiers.length && !user?.is_superuser && <div className="empty">Aucune société ne vous est encore affectée. Contactez votre administrateur.</div>}
        </div>
      )}
      {creating && (
        <CreateCompany sources={dossiers ?? []} onClose={() => setCreating(false)}
          onCreated={async () => { setCreating(false); await refreshUser(); await load() }} />
      )}
      {copying && dossiers && <CopierPlan dossiers={dossiers} onClose={() => setCopying(false)} />}
    </div>
  )
}

function CopierPlan({ dossiers, onClose }: { dossiers: Dossier[]; onClose: () => void }) {
  const toast = useToast()
  const [source, setSource] = useState<number>(dossiers[0].id)
  const [cibles, setCibles] = useState<Set<number>>(new Set(dossiers.filter((d) => d.id !== dossiers[0].id).map((d) => d.id)))
  const [aux, setAux] = useState(true)
  const [busy, setBusy] = useState(false)
  const [res, setRes] = useState<{ raison_sociale: string; crees: number; existants: number; ignores: string[]; erreur?: string }[] | null>(null)
  const go = async () => {
    setBusy(true)
    try {
      const r = await api<{ resultats: NonNullable<typeof res> }>(`/companies/${source}/copier-plan/`, { method: 'POST', body: { cibles: [...cibles], auxiliaires: aux } })
      setRes(r.resultats)
      toast.ok('Copie du plan comptable terminée.')
    } catch (e) {
      toast.error(e)
    } finally {
      setBusy(false)
    }
  }
  return (
    <Modal title="Copier un plan comptable" onClose={onClose} width={560}
      footer={res ? <button className="btn btn-primary" onClick={onClose}>Fermer</button> : <>
        <button className="btn" onClick={onClose}>Annuler</button>
        <button className="btn btn-primary" disabled={busy || !cibles.size} onClick={go}>{busy ? 'Copie…' : `Copier vers ${cibles.size} société(s)`}</button>
      </>}>
      {res ? (
        <table className="table dense">
          <thead><tr><th>Société</th><th className="right">Créés</th><th className="right">Déjà présents</th><th>Remarques</th></tr></thead>
          <tbody>{res.map((r) => (
            <tr key={r.raison_sociale}><td>{r.raison_sociale}</td><td className="right">{r.crees}</td><td className="right">{r.existants}</td>
              <td className="small">{r.erreur ?? (r.ignores.length ? `${r.ignores.length} ignoré(s) : ${r.ignores.slice(0, 3).join(' ; ')}` : '—')}</td></tr>
          ))}</tbody>
        </table>
      ) : (
        <>
          <p className="muted small">Les comptes et sous-comptes (ex. 4411 0003 Fournisseur X) absents des sociétés de destination y sont créés. Les comptes existants et les écritures ne sont pas modifiés.</p>
          <label className="field"><span>Société source</span>
            <select value={source} onChange={(e) => { const s = Number(e.target.value); setSource(s); setCibles(new Set(dossiers.filter((d) => d.id !== s).map((d) => d.id))) }}>
              {dossiers.map((d) => <option key={d.id} value={d.id}>{d.raison_sociale}</option>)}
            </select>
          </label>
          <div className="field"><span>Vers</span>
            <div className="check-list">
              {dossiers.filter((d) => d.id !== source).map((d) => (
                <label key={d.id} className="check"><input type="checkbox" checked={cibles.has(d.id)} onChange={(e) => {
                  const s = new Set(cibles)
                  if (e.target.checked) s.add(d.id)
                  else s.delete(d.id)
                  setCibles(s)
                }} /> {d.raison_sociale}</label>
              ))}
            </div>
          </div>
          <label className="check"><input type="checkbox" checked={aux} onChange={(e) => setAux(e.target.checked)} /> Copier aussi les comptes de tiers (clients, fournisseurs)</label>
        </>
      )}
    </Modal>
  )
}
