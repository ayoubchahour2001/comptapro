import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import { Badge, Confirm, Field, Modal, PageHeader, fieldErrors, useToast } from '../components/ui'
import { useApp } from '../context/AppContext'
import type { Journal } from '../types'

const TYPES: [string, string][] = [
  ['vente', 'Ventes'], ['achat', 'Achats'], ['banque', 'Banque'], ['caisse', 'Caisse'], ['od', 'Opérations diverses'],
  ['paie', 'Paie'], ['import', 'Importations'], ['anouveaux', 'À-nouveaux'],
]

interface Tresor { id: number; numero: string; libelle: string }

function JournalForm({ initial, onClose, onSaved }: { initial?: Journal; onClose: () => void; onSaved: () => void }) {
  const toast = useToast()
  const [form, setForm] = useState({
    code: initial?.code ?? '', libelle: initial?.libelle ?? '', type_journal: initial?.type_journal ?? 'od',
    compte_contrepartie: initial?.compte_contrepartie ?? ('' as number | ''),
  })
  const [errors, setErrors] = useState<Record<string, string[]>>({})
  const [tresor, setTresor] = useState<Tresor[]>([])
  useEffect(() => {
    api<{ results: Tresor[] }>('/accounts/', { params: { classe: 5, type_compte: 'general', actif: 1, page_size: 200 } })
      .then((r) => setTresor(r.results)).catch(() => undefined)
  }, [])
  const save = async () => {
    setErrors({})
    const body = { ...form, compte_contrepartie: form.compte_contrepartie || null }
    try {
      if (initial) await api(`/journals/${initial.id}/`, { method: 'PATCH', body })
      else await api('/journals/', { method: 'POST', body })
      toast.ok('Journal enregistré.')
      onSaved()
    } catch (e) {
      setErrors(fieldErrors(e))
      toast.error(e)
    }
  }
  return (
    <Modal title={initial ? `Journal ${initial.code}` : 'Nouveau journal'} onClose={onClose}
      footer={<><button className="btn" onClick={onClose}>Annuler</button><button className="btn btn-primary" onClick={save}>Enregistrer</button></>}>
      <div className="form-grid">
        <Field label="Code" error={errors.code} hint="2 à 6 lettres ou chiffres, ex. BQ2"><input className="mono" maxLength={6} value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value.toUpperCase() })} /></Field>
        <Field label="Nom" error={errors.libelle}><input value={form.libelle} onChange={(e) => setForm({ ...form, libelle: e.target.value })} /></Field>
        <Field label="Type" error={errors.type_journal}>
          <select value={form.type_journal} onChange={(e) => setForm({ ...form, type_journal: e.target.value })}>
            {TYPES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </Field>
        <Field label="Compte de trésorerie" error={errors.compte_contrepartie} hint="Pour un journal de banque ou de caisse">
          <select value={form.compte_contrepartie} onChange={(e) => setForm({ ...form, compte_contrepartie: Number(e.target.value) || '' })}>
            <option value="">— Aucun —</option>
            {tresor.map((t) => <option key={t.id} value={t.id}>{t.numero} — {t.libelle}</option>)}
          </select>
        </Field>
      </div>
      {initial && initial.nb_ecritures > 0 && <p className="muted small">Ce journal contient {initial.nb_ecritures} écriture(s) : changer son code ne modifie pas les écritures, qui restent rattachées au journal.</p>}
    </Modal>
  )
}

export default function Journals() {
  const { can, company } = useApp()
  const toast = useToast()
  const [list, setList] = useState<Journal[]>([])
  const [editing, setEditing] = useState<Journal | 'new' | null>(null)
  const [toggling, setToggling] = useState<Journal | null>(null)
  const load = useCallback(async () => setList(await api<Journal[]>('/journals/')), [])
  useEffect(() => { load().catch((e) => toast.error(e)) }, [load, company?.id]) // eslint-disable-line

  return (
    <div>
      <PageHeader title="Gestion des journaux" subtitle="Journaux de la société : codes et noms personnalisables. Un journal utilisé n'est pas supprimé, il est désactivé."
        actions={can('journal.gerer') && <button className="btn btn-primary" onClick={() => setEditing('new')}>+ Nouveau journal</button>} />
      <section className="card flush">
        <table className="table table-hover">
          <thead><tr><th>Code</th><th>Nom</th><th>Type</th><th>Compte de trésorerie</th><th className="right">Écritures</th><th>Statut</th><th className="right">Actions</th></tr></thead>
          <tbody>
            {list.map((j) => (
              <tr key={j.id} className={j.est_actif ? '' : 'row-muted'} onDoubleClick={() => can('journal.gerer') && setEditing(j)}>
                <td className="mono"><b>{j.code}</b></td>
                <td>{j.libelle}</td>
                <td>{j.type_label}</td>
                <td className="mono small">{j.compte_contrepartie_numero}</td>
                <td className="right">{j.nb_ecritures}</td>
                <td>{j.est_actif ? <Badge tone="ok">Actif</Badge> : <Badge>Inactif</Badge>}</td>
                <td className="right actions">
                  {can('journal.gerer') && <>
                    <button className="btn btn-sm" onClick={() => setEditing(j)}>Modifier</button>
                    <button className="btn btn-sm" onClick={() => setToggling(j)}>{j.est_actif ? 'Désactiver' : 'Réactiver'}</button>
                  </>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
      {editing && <JournalForm initial={editing === 'new' ? undefined : editing} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); load() }} />}
      {toggling && (
        <Confirm title={`${toggling.est_actif ? 'Désactiver' : 'Réactiver'} le journal ${toggling.code}`}
          message={toggling.est_actif ? 'Le journal ne sera plus proposé en saisie ni en import. Ses écritures sont conservées.' : 'Le journal sera de nouveau disponible.'}
          onConfirm={async () => { await api(`/journals/${toggling.id}/`, { method: 'PATCH', body: { est_actif: !toggling.est_actif } }); load() }}
          onClose={() => setToggling(null)} />
      )}
    </div>
  )
}
