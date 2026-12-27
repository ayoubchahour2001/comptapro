import { useCallback, useEffect, useRef, useState, type ChangeEvent } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api, type Paginated } from '../api'
import { Badge, Confirm, Field, Modal, PageHeader, fieldErrors, useToast } from '../components/ui'
import { useApp } from '../context/AppContext'
import { formatEntier } from '../format'
import type { Account } from '../types'

const CLASSES: [string, string][] = [
  ['1', 'Financement permanent'], ['2', 'Actif immobilisé'], ['3', 'Actif circulant'], ['4', 'Passif circulant'],
  ['5', 'Trésorerie'], ['6', 'Charges'], ['7', 'Produits'], ['8', 'Résultats'],
]
const COLLECTIFS: [string, string][] = [
  ['', '— Aucun —'], ['client', 'Clients'], ['fournisseur', 'Fournisseurs'], ['personnel', 'Personnel'], ['associe', 'Associés'], ['autre', 'Autres tiers'],
]

interface Collectif { id: number; numero: string; libelle: string; type_collectif: string }

type Form = Pick<Account, 'numero' | 'libelle' | 'type_compte' | 'type_collectif' | 'lettrable' | 'ice' | 'identifiant_fiscal' | 'adresse' | 'telephone' | 'email' | 'notes'> & { compte_collectif: number | '' }

function AccountForm({ mode, initial, onClose, onSaved }: { mode: 'general' | 'auxiliaire'; initial?: Account; onClose: () => void; onSaved: () => void }) {
  const { company } = useApp()
  const toast = useToast()
  const [collectifs, setCollectifs] = useState<Collectif[]>([])
  const [errors, setErrors] = useState<Record<string, string[]>>({})
  const [busy, setBusy] = useState(false)
  const [form, setForm] = useState<Form>({
    numero: initial?.numero ?? '',
    libelle: initial?.libelle ?? '',
    type_compte: initial?.type_compte ?? mode,
    type_collectif: initial?.type_collectif ?? '',
    compte_collectif: initial?.compte_collectif ?? '',
    lettrable: initial?.lettrable ?? mode === 'auxiliaire',
    ice: initial?.ice ?? '', identifiant_fiscal: initial?.identifiant_fiscal ?? '',
    adresse: initial?.adresse ?? '', telephone: initial?.telephone ?? '', email: initial?.email ?? '', notes: initial?.notes ?? '',
  })
  const aux = form.type_compte === 'auxiliaire'
  const L = company?.longueur_comptes ?? 0

  useEffect(() => {
    if (aux) api<Collectif[]>('/accounts/collectifs/').then((c) => {
      setCollectifs(c)
      if (!initial && c.length) setForm((f) => ({ ...f, compte_collectif: f.compte_collectif || c[0].id }))
    })
  }, [aux, initial])

  const set = (k: keyof Form) => (e: ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => {
    const t = e.target as HTMLInputElement
    setForm({ ...form, [k]: t.type === 'checkbox' ? t.checked : t.value })
  }

  const save = async () => {
    setBusy(true)
    setErrors({})
    const body: Record<string, unknown> = { ...form, compte_collectif: aux ? form.compte_collectif || null : null }
    if (initial) delete body.type_compte
    try {
      if (initial) await api(`/accounts/${initial.id}/`, { method: 'PATCH', body })
      else await api('/accounts/', { method: 'POST', body })
      toast.ok(initial ? 'Compte modifié.' : `Compte ${form.numero.toUpperCase()} créé.`)
      onSaved()
    } catch (e) {
      setErrors(fieldErrors(e))
      toast.error(e)
    } finally {
      setBusy(false)
    }
  }

  return (
    <Modal
      title={initial ? `Compte ${initial.numero}` : aux ? 'Nouveau compte auxiliaire (tiers)' : 'Nouveau compte général'}
      onClose={onClose}
      width={640}
      footer={<><button className="btn" onClick={onClose}>Annuler</button><button className="btn btn-primary" onClick={save} disabled={busy}>Enregistrer</button></>}
    >
      <div className="form-grid">
        <Field label={aux ? 'Code tiers' : 'Numéro de compte'} error={errors.numero}
          hint={aux ? 'Lettres et chiffres, ex. C0001, F0012' : L ? `${L} chiffres imposés pour cette société` : 'Au moins 4 chiffres, classe 1 à 8'}>
          <input value={form.numero} onChange={set('numero')} inputMode={aux ? 'text' : 'numeric'} maxLength={aux ? 20 : L || 12} className="mono" />
        </Field>
        <Field label="Intitulé" error={errors.libelle}><input value={form.libelle} onChange={set('libelle')} /></Field>
        {aux ? (
          <Field label="Compte collectif" error={errors.compte_collectif} wide>
            <select value={form.compte_collectif} onChange={set('compte_collectif')}>
              {collectifs.map((c) => <option key={c.id} value={c.id}>{c.numero} — {c.libelle}</option>)}
            </select>
          </Field>
        ) : (
          <Field label="Collectif de tiers" error={errors.type_collectif} hint="Permet de rattacher des comptes auxiliaires à ce compte.">
            <select value={form.type_collectif} onChange={set('type_collectif')}>
              {COLLECTIFS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
          </Field>
        )}
        <label className="check">
          <input type="checkbox" checked={form.lettrable} onChange={set('lettrable')} /> Compte lettrable
        </label>
      </div>
      {aux && (
        <>
          <h3 className="form-section">Informations du tiers</h3>
          <div className="form-grid">
            <Field label="ICE" error={errors.ice}><input value={form.ice} onChange={set('ice')} maxLength={15} className="mono" /></Field>
            <Field label="Identifiant fiscal" error={errors.identifiant_fiscal}><input value={form.identifiant_fiscal} onChange={set('identifiant_fiscal')} /></Field>
            <Field label="Téléphone" error={errors.telephone}><input value={form.telephone} onChange={set('telephone')} /></Field>
            <Field label="E-mail" error={errors.email}><input type="email" value={form.email} onChange={set('email')} /></Field>
            <Field label="Adresse" error={errors.adresse} wide><textarea rows={2} value={form.adresse} onChange={set('adresse')} /></Field>
          </div>
        </>
      )}
      <Field label="Notes" error={errors.notes} wide><textarea rows={2} value={form.notes} onChange={set('notes')} /></Field>
    </Modal>
  )
}

function InitFromReference({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const [classes, setClasses] = useState<string[]>([])
  const toast = useToast()
  return (
    <Confirm
      title="Compléter le plan depuis le référentiel"
      message={
        <>
          <p>Les comptes du référentiel CGNC absents du plan de la société seront ajoutés. Les comptes existants ne sont pas modifiés.</p>
          <div className="class-pick">
            {CLASSES.map(([c, l]) => (
              <label key={c} className="check">
                <input type="checkbox" checked={classes.includes(c)} onChange={(e) => setClasses(e.target.checked ? [...classes, c] : classes.filter((x) => x !== c))} />
                {c} — {l}
              </label>
            ))}
          </div>
          <small className="muted">Aucune case cochée = toutes les classes.</small>
        </>
      }
      confirmLabel="Ajouter les comptes manquants"
      onConfirm={async () => {
        const r = await api<{ comptes_crees: number }>('/accounts/initialiser/', { method: 'POST', body: { classes } })
        toast.ok(r.comptes_crees ? `${r.comptes_crees} compte(s) ajouté(s).` : 'Le plan contient déjà tous ces comptes.')
        onDone()
      }}
      onClose={onClose}
    />
  )
}

export default function Accounts({ mode }: { mode: 'general' | 'auxiliaire' }) {
  const { company, can } = useApp()
  const toast = useToast()
  const [params, setParams] = useSearchParams()
  const [q, setQ] = useState(params.get('q') ?? '')
  const classe = params.get('classe') ?? ''
  const collectif = params.get('collectif') ?? ''
  const actif = params.get('actif') ?? '1'
  const [page, setPage] = useState(1)
  const [data, setData] = useState<Paginated<Account> | null>(null)
  const [editing, setEditing] = useState<Account | 'new' | null>(null)
  const [toggling, setToggling] = useState<Account | null>(null)
  const [initOpen, setInitOpen] = useState(false)
  const searchRef = useRef<HTMLInputElement>(null)
  const PAGE = 100

  const setParam = (k: string, v: string) => {
    const p = new URLSearchParams(params)
    if (v) p.set(k, v)
    else p.delete(k)
    setParams(p, { replace: true })
    setPage(1)
  }

  const load = useCallback(async () => {
    const r = await api<Paginated<Account>>('/accounts/', {
      params: {
        q, classe, actif: actif === 'tous' ? undefined : actif, page, page_size: PAGE,
        type_compte: mode, type_collectif: mode === 'auxiliaire' ? collectif : undefined,
      },
    })
    setData(r)
  }, [q, classe, actif, page, mode, collectif])

  useEffect(() => {
    const t = setTimeout(() => load().catch((e) => toast.error(e)), q ? 200 : 0)
    return () => clearTimeout(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [load, company?.id])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement).tagName
      if (e.key === '/' && !['INPUT', 'TEXTAREA', 'SELECT'].includes(tag)) {
        e.preventDefault()
        searchRef.current?.focus()
      }
      if (e.altKey && e.code === 'KeyN' && can('plan.creer')) {
        e.preventDefault()
        setEditing('new')
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [can])

  const pages = data ? Math.max(1, Math.ceil(data.count / PAGE)) : 1
  const title = mode === 'general' ? 'Plan comptable' : 'Clients et fournisseurs'

  return (
    <div>
      <PageHeader
        title={title}
        subtitle={mode === 'general'
          ? <>Plan comptable propre à <b>{company?.raison_sociale}</b>{company?.longueur_comptes ? ` · comptes sur ${company.longueur_comptes} chiffres` : ''}. Un compte n'est jamais supprimé : il est désactivé.</>
          : 'Comptes auxiliaires rattachés aux comptes collectifs (clients 3421, fournisseurs 4411…).'}
        actions={
          <>
            {mode === 'general' && can('plan.importer') && <button className="btn" onClick={() => setInitOpen(true)}>Compléter depuis le référentiel</button>}
            {can('plan.creer') && <button className="btn btn-primary" onClick={() => setEditing('new')}>+ {mode === 'general' ? 'Nouveau compte' : 'Nouveau tiers'} <kbd>Alt N</kbd></button>}
          </>
        }
      />

      <div className="toolbar">
        <div className="search-box">
          <input ref={searchRef} className="search" placeholder={mode === 'general' ? 'Rechercher un numéro ou un intitulé…  ( / )' : 'Rechercher un code ou un nom…  ( / )'}
            value={q} onChange={(e) => { setQ(e.target.value); setPage(1) }} />
        </div>
        {mode === 'general' ? (
          <div className="seg">
            <button className={!classe ? 'on' : ''} onClick={() => setParam('classe', '')}>Toutes</button>
            {CLASSES.map(([c, l]) => (
              <button key={c} className={classe === c ? 'on' : ''} title={l} onClick={() => setParam('classe', c)}>Classe {c}</button>
            ))}
          </div>
        ) : (
          <div className="seg">
            <button className={!collectif ? 'on' : ''} onClick={() => setParam('collectif', '')}>Tous</button>
            <button className={collectif === 'client' ? 'on' : ''} onClick={() => setParam('collectif', 'client')}>Clients</button>
            <button className={collectif === 'fournisseur' ? 'on' : ''} onClick={() => setParam('collectif', 'fournisseur')}>Fournisseurs</button>
            <button className={collectif === 'personnel' ? 'on' : ''} onClick={() => setParam('collectif', 'personnel')}>Personnel</button>
          </div>
        )}
        <select className="compact" value={actif} onChange={(e) => setParam('actif', e.target.value === '1' ? '' : e.target.value)}>
          <option value="1">Actifs</option>
          <option value="0">Inactifs</option>
          <option value="tous">Tous</option>
        </select>
      </div>

      <section className="card flush">
        <table className="table table-hover">
          <thead>
            <tr>
              <th style={{ width: 130 }}>{mode === 'general' ? 'Numéro' : 'Code'}</th>
              <th>Intitulé</th>
              {mode === 'general' ? <th>Classe</th> : <th>Compte collectif</th>}
              <th>{mode === 'general' ? 'Collectif' : 'ICE'}</th>
              <th className="center">Lettrable</th>
              <th>Statut</th>
              <th className="right">Actions</th>
            </tr>
          </thead>
          <tbody>
            {data?.results.map((a) => (
              <tr key={a.id} className={a.est_actif ? '' : 'row-muted'} onDoubleClick={() => can('plan.modifier') && setEditing(a)}>
                <td className="mono"><b>{a.numero}</b></td>
                <td>{a.libelle}</td>
                {mode === 'general'
                  ? <td className="muted">{a.classe} · {a.classe_label}</td>
                  : <td className="mono small">{a.compte_collectif_numero} <span className="muted">{a.compte_collectif_libelle}</span></td>}
                <td>
                  {mode === 'general'
                    ? a.type_collectif && <Badge tone="info">{a.type_collectif_label}{a.nb_auxiliaires ? ` · ${a.nb_auxiliaires}` : ''}</Badge>
                    : <span className="mono small">{a.ice}</span>}
                </td>
                <td className="center">{a.lettrable ? '✓' : ''}</td>
                <td>{a.est_actif ? <Badge tone="ok">Actif</Badge> : <Badge>Inactif</Badge>}</td>
                <td className="right actions">
                  {can('plan.modifier') && <button className="btn btn-sm" onClick={() => setEditing(a)}>Modifier</button>}
                  {can('plan.desactiver') && (
                    <button className="btn btn-sm" onClick={() => setToggling(a)}>{a.est_actif ? 'Désactiver' : 'Réactiver'}</button>
                  )}
                </td>
              </tr>
            ))}
            {data && !data.results.length && (
              <tr><td colSpan={7} className="empty">Aucun compte ne correspond à la recherche.</td></tr>
            )}
          </tbody>
        </table>
        {data && (
          <div className="table-foot">
            <span className="muted">{formatEntier(data.count)} compte(s)</span>
            {pages > 1 && (
              <div className="pager">
                <button className="btn btn-sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>‹</button>
                <span>Page {page} / {pages}</span>
                <button className="btn btn-sm" disabled={page >= pages} onClick={() => setPage(page + 1)}>›</button>
              </div>
            )}
          </div>
        )}
      </section>

      {editing && (
        <AccountForm mode={mode} initial={editing === 'new' ? undefined : editing} onClose={() => setEditing(null)}
          onSaved={() => { setEditing(null); load() }} />
      )}
      {toggling && (
        <Confirm
          title={toggling.est_actif ? `Désactiver le compte ${toggling.numero}` : `Réactiver le compte ${toggling.numero}`}
          message={toggling.est_actif
            ? <>Le compte <b>{toggling.numero} {toggling.libelle}</b> ne sera plus proposé à la saisie. Son historique est conservé et il pourra être réactivé.</>
            : <>Le compte <b>{toggling.numero} {toggling.libelle}</b> sera de nouveau disponible.</>}
          confirmLabel={toggling.est_actif ? 'Désactiver' : 'Réactiver'}
          onConfirm={async () => {
            await api(`/accounts/${toggling.id}/${toggling.est_actif ? 'desactiver' : 'reactiver'}/`, { method: 'POST' })
            toast.ok(toggling.est_actif ? 'Compte désactivé.' : 'Compte réactivé.')
            load()
          }}
          onClose={() => setToggling(null)}
        />
      )}
      {initOpen && <InitFromReference onClose={() => setInitOpen(false)} onDone={load} />}
    </div>
  )
}
