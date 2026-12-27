import { useCallback, useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { api, type Paginated } from '../api'
import { Badge, Confirm, Modal, PageHeader, useToast } from '../components/ui'
import { useApp } from '../context/AppContext'
import { formatDateTime } from '../format'
import type { Company } from '../types'
import { CompanyFields, EMPTY_COMPANY, useCompanyForm } from './CompanyForm'

export function CreateCompany({ onClose, onCreated, sources = [] }: { onClose: () => void; onCreated: (c: Company) => void; sources?: { id: number; raison_sociale: string }[] }) {
  const toast = useToast()
  const { form, errors, setErrors, clearErrors, set } = useCompanyForm({
    ...EMPTY_COMPANY, initialiser_plan: true, premier_exercice: new Date().getFullYear(),
  })
  const [busy, setBusy] = useState(false)
  const [source, setSource] = useState<number | ''>('')
  const save = async () => {
    setBusy(true)
    clearErrors()
    try {
      const c = await api<Company>('/companies/', { method: 'POST', body: form })
      toast.ok(`Société « ${c.raison_sociale} » créée.`)
      if (source) {
        try {
          const r = await api<{ resultats: { crees: number }[] }>(`/companies/${source}/copier-plan/`, { method: 'POST', body: { cibles: [c.id] } })
          toast.ok(`${r.resultats[0]?.crees ?? 0} compte(s) et sous-compte(s) copiés depuis ${sources.find((x) => x.id === source)?.raison_sociale}.`)
        } catch (e) { toast.error(e) }
      }
      onCreated(c)
    } catch (e) {
      setErrors(e)
      toast.error(e)
    } finally {
      setBusy(false)
    }
  }
  return (
    <Modal title="Nouvelle société" onClose={onClose} width={820}
      footer={<><button className="btn" onClick={onClose}>Annuler</button><button className="btn btn-primary" onClick={save} disabled={busy || !form.raison_sociale}>Créer la société</button></>}>
      <CompanyFields form={form} errors={errors} set={set} creation />
      {sources.length > 0 && (
        <label className="field" style={{ maxWidth: 420 }}>
          <span>Reprendre en plus le plan comptable (avec sous-comptes et tiers) d'une société existante</span>
          <select value={source} onChange={(e) => setSource(Number(e.target.value) || '')}>
            <option value="">— Non —</option>
            {sources.map((x) => <option key={x.id} value={x.id}>{x.raison_sociale}</option>)}
          </select>
        </label>
      )}
    </Modal>
  )
}

/** Administration globale des dossiers (administrateur général). */
export default function Companies() {
  const { refreshUser, selectCompany, company: active } = useApp()
  const toast = useToast()
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const [list, setList] = useState<Company[]>([])
  const [creating, setCreating] = useState(params.get('nouvelle') === '1')
  const [toggling, setToggling] = useState<Company | null>(null)

  const load = useCallback(async () => {
    const r = await api<Paginated<Company>>('/companies/', { params: { page_size: 500 } })
    setList(r.results)
  }, [])
  useEffect(() => { load().catch((e) => toast.error(e)) }, [load]) // eslint-disable-line

  return (
    <div>
      <PageHeader title="Toutes les sociétés" subtitle="Chaque société est un dossier comptable indépendant."
        actions={<button className="btn btn-primary" onClick={() => setCreating(true)}>+ Nouvelle société</button>} />
      <section className="card flush">
        <table className="table">
          <thead><tr><th>Raison sociale</th><th>Forme</th><th>Ville</th><th>ICE</th><th>TVA</th><th>Créée le</th><th>Statut</th><th className="right">Actions</th></tr></thead>
          <tbody>
            {list.map((c) => (
              <tr key={c.id} className={c.is_active ? '' : 'row-muted'}>
                <td><b>{c.raison_sociale}</b></td>
                <td>{c.forme_juridique}</td>
                <td>{c.ville}</td>
                <td className="mono small">{c.ice}</td>
                <td>{c.regime_tva === 'mensuelle' ? 'Mensuelle' : 'Trimestrielle'}</td>
                <td className="small muted">{formatDateTime(c.created_at)}</td>
                <td>{c.is_active ? <Badge tone="ok">Active</Badge> : <Badge>Inactive</Badge>}</td>
                <td className="right actions">
                  {c.id !== active?.id && c.is_active && (
                    <button className="btn btn-sm" onClick={async () => { await selectCompany(c.id); navigate('/accueil') }}>Ouvrir</button>
                  )}
                  <button className="btn btn-sm" onClick={() => setToggling(c)}>{c.is_active ? 'Désactiver' : 'Activer'}</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
      {creating && (
        <CreateCompany sources={list}
          onClose={() => { setCreating(false); setParams({}, { replace: true }) }}
          onCreated={async (c) => {
            setCreating(false)
            setParams({}, { replace: true })
            await refreshUser()
            await load()
            if (!active) { await selectCompany(c.id); navigate('/accueil') }
          }}
        />
      )}
      {toggling && (
        <Confirm
          title={toggling.is_active ? 'Désactiver la société' : 'Réactiver la société'}
          message={toggling.is_active
            ? <>« {toggling.raison_sociale} » ne sera plus accessible aux utilisateurs. Aucune donnée n'est supprimée.</>
            : <>« {toggling.raison_sociale} » sera de nouveau accessible.</>}
          danger={toggling.is_active}
          onConfirm={async () => {
            await api(`/companies/${toggling.id}/`, { method: 'PATCH', body: { is_active: !toggling.is_active } })
            await load()
            await refreshUser()
          }}
          onClose={() => setToggling(null)}
        />
      )}
    </div>
  )
}
