import { useCallback, useEffect, useState } from 'react'
import { api, type Paginated } from '../api'
import { Badge, Confirm, Field, Modal, PageHeader, fieldErrors, useToast } from '../components/ui'
import { useApp } from '../context/AppContext'
import type { Catalog, Membership } from '../types'

function PermissionsEditor({ catalog, member, onClose, onSaved }: { catalog: Catalog; member: Membership; onClose: () => void; onSaved: () => void }) {
  const toast = useToast()
  const [role, setRole] = useState(member.role)
  const [extra, setExtra] = useState<string[]>(member.extra_permissions)
  const [revoked, setRevoked] = useState<string[]>(member.revoked_permissions)
  const defaults = catalog.roles.find((r) => r.code === role)?.permissions ?? []

  const effective = (code: string) => (defaults.includes(code) || extra.includes(code)) && !revoked.includes(code)
  const toggle = (code: string, on: boolean) => {
    if (defaults.includes(code)) {
      setRevoked(on ? revoked.filter((c) => c !== code) : [...revoked, code])
      setExtra(extra.filter((c) => c !== code))
    } else {
      setExtra(on ? [...extra, code] : extra.filter((c) => c !== code))
      setRevoked(revoked.filter((c) => c !== code))
    }
  }
  const changeRole = (r: string) => {
    setRole(r)
    setExtra([])
    setRevoked([])
  }
  const save = async () => {
    try {
      await api(`/members/${member.id}/`, { method: 'PATCH', body: { role, extra_permissions: extra, revoked_permissions: revoked } })
      toast.ok('Droits mis à jour.')
      onSaved()
    } catch (e) {
      toast.error(e)
    }
  }
  const groups = new Map<string, { code: string; label: string }[]>()
  for (const p of catalog.permissions) {
    const g = p.code.split('.')[0]
    groups.set(g, [...(groups.get(g) ?? []), p])
  }
  const GROUP_LABELS: Record<string, string> = { societe: 'Société', exercice: 'Exercices', plan: 'Plan comptable', utilisateurs: 'Utilisateurs', historique: 'Historique' }

  return (
    <Modal title={`Droits de ${member.full_name}`} onClose={onClose} width={680}
      footer={<><button className="btn" onClick={onClose}>Annuler</button><button className="btn btn-primary" onClick={save}>Enregistrer</button></>}>
      <Field label="Profil">
        <select value={role} onChange={(e) => changeRole(e.target.value)}>
          {catalog.roles.map((r) => <option key={r.code} value={r.code}>{r.label}</option>)}
        </select>
      </Field>
      <p className="muted small">Les cases reflètent le profil ; vous pouvez ajouter ou retirer une permission individuellement (marquée ●).</p>
      <div className="perm-grid">
        {[...groups.entries()].map(([g, perms]) => (
          <div key={g} className="perm-group">
            <h4>{GROUP_LABELS[g] ?? g}</h4>
            {perms.map((p) => {
              const custom = extra.includes(p.code) || revoked.includes(p.code)
              return (
                <label key={p.code} className="check">
                  <input type="checkbox" checked={effective(p.code)} onChange={(e) => toggle(p.code, e.target.checked)} />
                  {p.label} {custom && <span className="custom-dot" title="Ajusté individuellement">●</span>}
                </label>
              )
            })}
          </div>
        ))}
      </div>
    </Modal>
  )
}

function AddMember({ catalog, onClose, onSaved }: { catalog: Catalog; onClose: () => void; onSaved: () => void }) {
  const toast = useToast()
  const [tab, setTab] = useState<'existant' | 'nouveau'>('existant')
  const [candidats, setCandidats] = useState<{ id: number; username: string; full_name: string }[]>([])
  const [userId, setUserId] = useState<number | ''>('')
  const [role, setRole] = useState('comptable')
  const [nu, setNu] = useState({ username: '', first_name: '', last_name: '', email: '', password: '' })
  const [errors, setErrors] = useState<Record<string, string[]>>({})

  useEffect(() => {
    api<typeof candidats>('/members/candidats/').then(setCandidats).catch(() => undefined)
  }, [])

  const save = async () => {
    setErrors({})
    try {
      if (tab === 'existant') await api('/members/', { method: 'POST', body: { user_id: userId, role } })
      else await api('/members/creer-utilisateur/', { method: 'POST', body: { ...nu, role } })
      toast.ok('Utilisateur ajouté à la société.')
      onSaved()
    } catch (e) {
      setErrors(fieldErrors(e))
      toast.error(e)
    }
  }

  return (
    <Modal title="Ajouter un utilisateur à la société" onClose={onClose}
      footer={<><button className="btn" onClick={onClose}>Annuler</button><button className="btn btn-primary" onClick={save}>Ajouter</button></>}>
      <div className="seg" style={{ marginBottom: 16 }}>
        <button className={tab === 'existant' ? 'on' : ''} onClick={() => setTab('existant')}>Utilisateur existant</button>
        <button className={tab === 'nouveau' ? 'on' : ''} onClick={() => setTab('nouveau')}>Créer un compte</button>
      </div>
      {tab === 'existant' ? (
        <Field label="Utilisateur" error={errors.user_id}>
          <select value={userId} onChange={(e) => setUserId(Number(e.target.value) || '')}>
            <option value="">— Choisir —</option>
            {candidats.map((c) => <option key={c.id} value={c.id}>{c.full_name} ({c.username})</option>)}
          </select>
        </Field>
      ) : (
        <div className="form-grid">
          <Field label="Identifiant" error={errors.username}><input value={nu.username} onChange={(e) => setNu({ ...nu, username: e.target.value })} /></Field>
          <Field label="E-mail" error={errors.email}><input type="email" value={nu.email} onChange={(e) => setNu({ ...nu, email: e.target.value })} /></Field>
          <Field label="Prénom" error={errors.first_name}><input value={nu.first_name} onChange={(e) => setNu({ ...nu, first_name: e.target.value })} /></Field>
          <Field label="Nom" error={errors.last_name}><input value={nu.last_name} onChange={(e) => setNu({ ...nu, last_name: e.target.value })} /></Field>
          <Field label="Mot de passe provisoire" error={errors.password} hint="10 caractères minimum — à changer à la 1re connexion" wide>
            <input type="password" autoComplete="new-password" value={nu.password} onChange={(e) => setNu({ ...nu, password: e.target.value })} />
          </Field>
        </div>
      )}
      <Field label="Profil" error={errors.role}>
        <select value={role} onChange={(e) => setRole(e.target.value)}>
          {catalog.roles.map((r) => <option key={r.code} value={r.code}>{r.label}</option>)}
        </select>
      </Field>
    </Modal>
  )
}

export default function Members() {
  const { company, user } = useApp()
  const toast = useToast()
  const [catalog, setCatalog] = useState<Catalog | null>(null)
  const [list, setList] = useState<Membership[]>([])
  const [editing, setEditing] = useState<Membership | null>(null)
  const [adding, setAdding] = useState(false)
  const [removing, setRemoving] = useState<Membership | null>(null)

  const load = useCallback(async () => {
    const r = await api<Paginated<Membership>>('/members/', { params: { page_size: 500 } })
    setList(r.results)
  }, [])
  useEffect(() => {
    api<Catalog>('/catalog/').then(setCatalog)
    load().catch((e) => toast.error(e))
  }, [load, company?.id]) // eslint-disable-line

  return (
    <div>
      <PageHeader title="Utilisateurs et droits" subtitle={<>Accès à la société <b>{company?.raison_sociale}</b>. Les droits sont vérifiés côté serveur à chaque opération.</>}
        actions={<button className="btn btn-primary" onClick={() => setAdding(true)}>+ Ajouter un utilisateur</button>} />
      <section className="card flush">
        <table className="table">
          <thead><tr><th>Utilisateur</th><th>Identifiant</th><th>Profil</th><th>Ajustements</th><th>Statut</th><th className="right">Actions</th></tr></thead>
          <tbody>
            {list.map((m) => (
              <tr key={m.id} className={m.is_active && m.user_is_active ? '' : 'row-muted'}>
                <td><b>{m.full_name}</b><div className="muted small">{m.email}</div></td>
                <td className="mono">{m.username}</td>
                <td>{m.role_label}</td>
                <td className="small">
                  {m.extra_permissions.length > 0 && <Badge tone="info">+{m.extra_permissions.length}</Badge>}{' '}
                  {m.revoked_permissions.length > 0 && <Badge tone="warn">−{m.revoked_permissions.length}</Badge>}
                </td>
                <td>{!m.user_is_active ? <Badge>Compte désactivé</Badge> : m.is_active ? <Badge tone="ok">Actif</Badge> : <Badge>Suspendu</Badge>}</td>
                <td className="right actions">
                  {(m.username !== user?.username || user?.is_superuser) && catalog && (
                    <>
                      <button className="btn btn-sm" onClick={() => setEditing(m)}>Droits</button>
                      <button className="btn btn-sm" onClick={async () => {
                        await api(`/members/${m.id}/`, { method: 'PATCH', body: { is_active: !m.is_active } }).catch((e) => toast.error(e))
                        load()
                      }}>{m.is_active ? 'Suspendre' : 'Rétablir'}</button>
                      <button className="btn btn-sm btn-danger-ghost" onClick={() => setRemoving(m)}>Retirer</button>
                    </>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
      {catalog && (
        <section className="card">
          <div className="card-head"><h2>Profils proposés</h2></div>
          <div className="roles-grid">
            {catalog.roles.map((r) => (
              <div key={r.code} className="role-card">
                <b>{r.label}</b>
                <small className="muted">{r.permissions.length} / {catalog.permissions.length} permissions</small>
              </div>
            ))}
          </div>
        </section>
      )}
      {editing && catalog && <PermissionsEditor catalog={catalog} member={editing} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); load() }} />}
      {adding && catalog && <AddMember catalog={catalog} onClose={() => setAdding(false)} onSaved={() => { setAdding(false); load() }} />}
      {removing && (
        <Confirm title="Retirer l'accès" danger confirmLabel="Retirer"
          message={<>{removing.full_name} n'aura plus accès à {company?.raison_sociale}. Son compte utilisateur est conservé.</>}
          onConfirm={async () => { await api(`/members/${removing.id}/`, { method: 'DELETE' }); load() }}
          onClose={() => setRemoving(null)} />
      )}
    </div>
  )
}
