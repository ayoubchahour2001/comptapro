import { useCallback, useEffect, useState } from 'react'
import { api, type Paginated } from '../api'
import { Badge, Field, Modal, PageHeader, fieldErrors, useToast } from '../components/ui'
import { formatDateTime } from '../format'
import type { User } from '../types'

function UserForm({ initial, onClose, onSaved }: { initial?: User; onClose: () => void; onSaved: () => void }) {
  const toast = useToast()
  const [form, setForm] = useState({
    username: initial?.username ?? '', first_name: initial?.first_name ?? '', last_name: initial?.last_name ?? '',
    email: initial?.email ?? '', telephone: initial?.telephone ?? '', is_superuser: initial?.is_superuser ?? false,
    is_active: initial?.is_active ?? true, password: '', must_change_password: initial ? initial.must_change_password : true,
  })
  const [errors, setErrors] = useState<Record<string, string[]>>({})
  const save = async () => {
    setErrors({})
    const body: Record<string, unknown> = { ...form }
    if (!form.password) delete body.password
    try {
      if (initial) await api(`/users/${initial.id}/`, { method: 'PATCH', body })
      else await api('/users/', { method: 'POST', body })
      toast.ok('Utilisateur enregistré.')
      onSaved()
    } catch (e) {
      setErrors(fieldErrors(e))
      toast.error(e)
    }
  }
  const t = (k: keyof typeof form) => ({
    value: form[k] as string,
    onChange: (e: { target: { value: string } }) => setForm({ ...form, [k]: e.target.value }),
  })
  const c = (k: keyof typeof form) => ({
    checked: form[k] as boolean,
    onChange: (e: { target: { checked: boolean } }) => setForm({ ...form, [k]: e.target.checked }),
  })
  return (
    <Modal title={initial ? `Utilisateur ${initial.username}` : 'Nouvel utilisateur'} onClose={onClose}
      footer={<><button className="btn" onClick={onClose}>Annuler</button><button className="btn btn-primary" onClick={save}>Enregistrer</button></>}>
      <div className="form-grid">
        <Field label="Identifiant" error={errors.username}><input {...t('username')} /></Field>
        <Field label="E-mail" error={errors.email}><input type="email" {...t('email')} /></Field>
        <Field label="Prénom" error={errors.first_name}><input {...t('first_name')} /></Field>
        <Field label="Nom" error={errors.last_name}><input {...t('last_name')} /></Field>
        <Field label="Téléphone" error={errors.telephone}><input {...t('telephone')} /></Field>
        <Field label={initial ? 'Nouveau mot de passe' : 'Mot de passe'} error={errors.password} hint={initial ? 'Laisser vide pour ne pas changer' : '10 caractères minimum'}>
          <input type="password" autoComplete="new-password" {...t('password')} />
        </Field>
        <label className="check"><input type="checkbox" {...c('is_active')} /> Compte actif</label>
        <label className="check"><input type="checkbox" {...c('must_change_password')} /> Doit changer son mot de passe</label>
        <label className="check wide"><input type="checkbox" {...c('is_superuser')} /> Administrateur général (accès à toutes les sociétés)</label>
      </div>
    </Modal>
  )
}

export default function Users() {
  const toast = useToast()
  const [list, setList] = useState<User[]>([])
  const [q, setQ] = useState('')
  const [editing, setEditing] = useState<User | 'new' | null>(null)
  const load = useCallback(async () => {
    const r = await api<Paginated<User>>('/users/', { params: { q, page_size: 500 } })
    setList(r.results)
  }, [q])
  useEffect(() => { load().catch((e) => toast.error(e)) }, [load]) // eslint-disable-line

  return (
    <div>
      <PageHeader title="Comptes utilisateurs" subtitle="Tous les comptes de l'application. Les accès par société se gèrent dans « Utilisateurs et droits »."
        actions={<button className="btn btn-primary" onClick={() => setEditing('new')}>+ Nouvel utilisateur</button>} />
      <div className="toolbar"><input className="search" placeholder="Rechercher…" value={q} onChange={(e) => setQ(e.target.value)} /></div>
      <section className="card flush">
        <table className="table table-hover">
          <thead><tr><th>Nom</th><th>Identifiant</th><th>E-mail</th><th>Rôle</th><th>Dernière connexion</th><th>Statut</th><th /></tr></thead>
          <tbody>
            {list.map((u) => (
              <tr key={u.id} className={u.is_active ? '' : 'row-muted'} onDoubleClick={() => setEditing(u)}>
                <td><b>{u.full_name}</b></td>
                <td className="mono">{u.username}</td>
                <td>{u.email}</td>
                <td>{u.is_superuser ? <Badge tone="info">Administrateur général</Badge> : 'Utilisateur'}</td>
                <td className="small muted">{u.last_login ? formatDateTime(u.last_login) : 'Jamais'}</td>
                <td>{u.is_active ? <Badge tone="ok">Actif</Badge> : <Badge>Désactivé</Badge>}</td>
                <td className="right"><button className="btn btn-sm" onClick={() => setEditing(u)}>Modifier</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
      {editing && <UserForm initial={editing === 'new' ? undefined : editing} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); load() }} />}
    </div>
  )
}
