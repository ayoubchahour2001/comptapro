/**
 * Cellule « compte » de la saisie : recherche des comptes et sous-comptes
 * (numéro avec ou sans espaces, ou libellé), création / modification /
 * suppression d'un compte sans quitter la saisie.
 */
import { useEffect, useMemo, useRef, useState, type KeyboardEvent, type Ref } from 'react'
import { ApiError, api } from '../api'
import { useApp } from '../context/AppContext'
import type { CompteSaisie } from '../types'
import { Modal, useToast } from './ui'

const norm = (s: string) => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase()
const digits = (s: string) => s.replace(/[\s.\-]/g, '')

export function searchComptes(comptes: CompteSaisie[], q: string, max = 40): CompteSaisie[] {
  const t = q.trim()
  if (!t) return comptes.slice(0, max)
  const d = digits(t).toUpperCase()
  const words = norm(t).split(/\s+/).filter(Boolean)
  const byNum: CompteSaisie[] = []
  const byLib: CompteSaisie[] = []
  for (const c of comptes) {
    if (c.numero.toUpperCase().startsWith(d)) byNum.push(c)
    else {
      const lib = norm(c.libelle)
      if (words.every((w) => lib.includes(w))) byLib.push(c)
    }
    if (byNum.length >= max) break
  }
  return [...byNum, ...byLib].slice(0, max)
}

export default function AccountPicker({
  value, onChange, comptes, resolve, disabled, inputRef, dataRow, onCreated, onKeyDown,
}: {
  value: string
  onChange: (v: string) => void
  comptes: CompteSaisie[]
  resolve: (txt: string) => CompteSaisie | undefined
  disabled?: boolean
  inputRef?: Ref<HTMLInputElement>
  dataRow?: number
  onCreated: (c: CompteSaisie | null) => Promise<void> | void
  onKeyDown?: (e: KeyboardEvent<HTMLInputElement>) => void
}) {
  const { can, company } = useApp()
  const [open, setOpen] = useState(false)
  const [hi, setHi] = useState(0)
  const [dialog, setDialog] = useState<null | { mode: 'create'; text: string; collectif?: CompteSaisie } | { mode: 'edit'; compte: CompteSaisie }>(null)
  const listRef = useRef<HTMLDivElement>(null)
  const results = useMemo(() => (open ? searchComptes(comptes, value) : []), [open, comptes, value])
  const current = resolve(value)
  const canCreate = can('plan.creer') && value.trim() !== '' && !current
  const L = company?.longueur_comptes || 8
  const dv = digits(value)
  const subPrefix = can('plan.creer') && /^\d{4,}$/.test(dv)
    ? (current ? current.numero.replace(/0+$/, '').padEnd(4, '0') : dv)
    : ''
  // Sous-compte d'un collectif (3421 Clients, 4411 Fournisseurs…) = compte de tiers rattaché au collectif
  const collParent = current?.collectif ? current : (!current && /^\d{4,}$/.test(dv) ? comptes.find((c) => c.collectif && dv.startsWith(c.numero.replace(/0+$/, ''))) : undefined)
  const canSub = !!subPrefix && (subPrefix.length < L || !!collParent) && current?.type !== 'auxiliaire'
  const openSub = () => setDialog(collParent ? { mode: 'create', text: subPrefix, collectif: collParent } : { mode: 'create', text: subPrefix })
  const extra = (canCreate ? 1 : 0) + (canSub ? 1 : 0)
  const options = results.length + extra

  useEffect(() => setHi(0), [value])
  useEffect(() => {
    listRef.current?.querySelector('.on')?.scrollIntoView({ block: 'nearest' })
  }, [hi])

  const choose = (c: CompteSaisie) => {
    onChange(c.numero)
    setOpen(false)
  }

  const key = (e: KeyboardEvent<HTMLInputElement>) => {
    if (open && options) {
      if (e.key === 'ArrowDown') { e.preventDefault(); setHi((h) => (h + 1) % options); return }
      if (e.key === 'ArrowUp') { e.preventDefault(); setHi((h) => (h - 1 + options) % options); return }
      if (e.key === 'Enter' || (e.key === 'Tab' && value.trim() && !current)) {
        if (hi < results.length) { e.preventDefault(); choose(results[hi]); return }
        const k = hi - results.length
        if (canCreate && k === 0) { e.preventDefault(); setOpen(false); setDialog({ mode: 'create', text: value }); return }
        if (canSub && k === (canCreate ? 1 : 0)) { e.preventDefault(); setOpen(false); openSub(); return }
      }
      if (e.key === 'Escape') { setOpen(false); return }
    }
    if (e.key === 'F2' && current && can('plan.modifier')) { e.preventDefault(); setDialog({ mode: 'edit', compte: current }) }
    if (e.key === 'ArrowDown' && !open) setOpen(true)
    onKeyDown?.(e)
  }

  return (
    <div className="acc-picker">
      <div className="acc-input">
        <input ref={inputRef} data-row={dataRow} className={`mono${value && !current ? ' invalid' : ''}`} value={value} disabled={disabled}
          placeholder="n° ou nom…" autoComplete="off" role="combobox" aria-expanded={open}
          onChange={(e) => { onChange(e.target.value); setOpen(true) }}
          onFocus={() => value === '' || setOpen(false)}
          onBlur={() => setTimeout(() => {
            setOpen(false)
            const c = resolve(value)
            if (c && c.numero !== value) onChange(c.numero)
          }, 150)}
          onKeyDown={key} />
        {!disabled && current && can('plan.modifier') && (
          <button type="button" className="acc-edit" title="Modifier ce compte (F2)" tabIndex={-1}
            onClick={() => setDialog({ mode: 'edit', compte: current })}>✎</button>
        )}
      </div>
      {open && !disabled && options > 0 && (
        <div className="acc-list" ref={listRef} onMouseDown={(e) => e.preventDefault()}>
          {results.map((c, i) => (
            <div key={c.id} className={`acc-opt${i === hi ? ' on' : ''}`} onMouseEnter={() => setHi(i)} onClick={() => choose(c)}>
              <span className="mono">{c.numero}</span>
              <span className="acc-lib">{c.libelle}</span>
              {c.type === 'auxiliaire' && <span className="acc-tag">tiers</span>}
              {c.collectif && <span className="acc-tag">collectif</span>}
            </div>
          ))}
          {canCreate && (
            <div className={`acc-opt acc-new${hi === results.length ? ' on' : ''}`} onMouseEnter={() => setHi(results.length)}
              onClick={() => { setOpen(false); setDialog({ mode: 'create', text: value }) }}>
              + Créer le compte « {value.trim()} »
            </div>
          )}
          {canSub && (
            <div className={`acc-opt acc-new${hi === results.length + (canCreate ? 1 : 0) ? ' on' : ''}`} onMouseEnter={() => setHi(results.length + (canCreate ? 1 : 0))}
              onClick={() => { setOpen(false); openSub() }}>
              {collParent
                ? <>+ Nouveau {collParent.collectif === 'fournisseur' ? 'fournisseur' : collParent.collectif === 'client' ? 'client' : 'tiers'} (sous-compte de {collParent.numero} {collParent.libelle})</>
                : <>+ Nouveau sous-compte {subPrefix}… <small className="muted">(numéro suivant proposé)</small></>}
            </div>
          )}
        </div>
      )}
      {dialog && (
        <CompteDialog init={dialog} comptes={comptes} onClose={() => setDialog(null)}
          onSaved={async (c) => { setDialog(null); await onCreated(c); onChange(c ? c.numero : '') }} />
      )}
    </div>
  )
}

function CompteDialog({
  init, comptes, onClose, onSaved,
}: {
  init: { mode: 'create'; text: string; collectif?: CompteSaisie } | { mode: 'edit'; compte: CompteSaisie }
  comptes: CompteSaisie[]
  onClose: () => void
  onSaved: (c: CompteSaisie | null) => void
}) {
  const { company, can } = useApp()
  const toast = useToast()
  const editing = init.mode === 'edit' ? init.compte : null
  const txt = init.mode === 'create' ? init.text.trim() : ''
  const parent = init.mode === 'create' ? init.collectif : undefined
  const isNum = /^[\d\s.]+$/.test(txt)
  const [type, setType] = useState<'general' | 'auxiliaire'>(editing?.type ?? (parent ? 'auxiliaire' : txt && !isNum && /^[A-Za-z]/.test(txt) && txt.length <= 10 && !/\s/.test(txt) ? 'auxiliaire' : 'general'))
  const [numero, setNumero] = useState(editing?.numero ?? (parent ? '' : isNum ? digits(txt) : ''))
  const [libelle, setLibelle] = useState(editing?.libelle ?? (isNum ? '' : txt))
  const [collectif, setCollectif] = useState<number | ''>(editing?.compte_collectif ?? parent?.id ?? '')
  const lockNumero = !!editing?.collectif
  const [errors, setErrors] = useState<Record<string, string[]>>({})
  const [busy, setBusy] = useState(false)
  const [confirmDel, setConfirmDel] = useState(false)
  const collectifs = comptes.filter((c) => c.type === 'general' && c.collectif)

  // Numéro proposé : « 4411 » → prochain sous-compte libre (ex. 44110003)
  useEffect(() => {
    if (parent) {
      api<{ numero: string }>('/accounts/prochain-sous-compte/', { params: { collectif: parent.id } })
        .then((r) => r.numero && setNumero(r.numero)).catch(() => undefined)
      return
    }
    if (editing || type !== 'general') return
    const d = digits(numero)
    const L = company?.longueur_comptes || 8
    if (/^\d{4,}$/.test(d) && (d.length < L || comptes.some((c) => c.numero === d))) {
      api<{ numero: string }>('/accounts/prochain-sous-compte/', { params: { prefixe: d } })
        .then((r) => r.numero && setNumero(r.numero)).catch(() => undefined)
    }
  }, []) // eslint-disable-line

  const doublons = useMemo(() => {
    const l = norm(libelle.trim())
    if (!l) return []
    return comptes.filter((c) => c.id !== editing?.id && norm(c.libelle.trim()) === l)
  }, [libelle, comptes, editing])
  const exists = !editing && comptes.find((c) => c.numero === digits(numero).toUpperCase())

  const save = async () => {
    setBusy(true)
    setErrors({})
    try {
      let r: { id: number; numero: string; libelle: string; avertissements?: string[] }
      if (editing) {
        r = await api(`/accounts/${editing.id}/`, { method: 'PATCH', body: lockNumero ? { libelle: libelle.trim() } : { numero: editing.type === 'general' ? digits(numero) : numero.trim().toUpperCase(), libelle: libelle.trim() } })
        toast.ok(`Compte ${r.numero} modifié.`)
      } else {
        r = await api('/accounts/', {
          method: 'POST',
          body: { numero: type === 'general' ? digits(numero) : numero.replace(/\s/g, '').toUpperCase(), libelle: libelle.trim(), type_compte: type, compte_collectif: type === 'auxiliaire' ? collectif || null : null },
        })
        toast.ok(`Compte ${r.numero} — ${r.libelle} créé.`)
      }
      if (r.avertissements?.length) toast.info(r.avertissements.join(' '))
      onSaved({ id: r.id, numero: r.numero, libelle: r.libelle, type, collectif: '', compte_collectif: type === 'auxiliaire' ? Number(collectif) || null : null, mouvemente: editing?.mouvemente ?? false })
    } catch (e) {
      setErrors(e instanceof ApiError ? { ...e.fields, ...(Object.keys(e.fields).length ? {} : { detail: [e.message] }) } : { detail: [String(e)] })
    } finally {
      setBusy(false)
    }
  }

  const del = async () => {
    if (!editing) return
    setBusy(true)
    try {
      await api(`/accounts/${editing.id}/`, { method: 'DELETE' })
      toast.ok(`Compte ${editing.numero} supprimé.`)
      onSaved(null)
    } catch (e) {
      setErrors({ detail: [e instanceof Error ? e.message : String(e)] })
      setConfirmDel(false)
    } finally {
      setBusy(false)
    }
  }

  return (
    <Modal title={editing ? `Modifier le compte ${editing.numero}` : 'Nouveau compte'} onClose={onClose} width={520}
      footer={<>
        {editing && can('plan.supprimer') && (
          confirmDel
            ? <button className="btn btn-danger" disabled={busy} onClick={del}>Confirmer la suppression</button>
            : <button className="btn btn-danger-ghost" disabled={busy || editing.mouvemente}
                title={editing.mouvemente ? 'Ce compte a des écritures : il ne peut pas être supprimé.' : ''}
                onClick={() => setConfirmDel(true)}>Supprimer</button>
        )}
        <span style={{ flex: 1 }} />
        <button className="btn" onClick={onClose}>Annuler</button>
        <button className="btn btn-primary" disabled={busy || !libelle.trim() || !numero.trim() || !!exists || (type === 'auxiliaire' && !collectif)} onClick={save}>
          {editing ? 'Enregistrer' : 'Créer le compte'}
        </button>
      </>}>
      {!editing && (
        <div className="seg" style={{ marginBottom: 12 }}>
          <button className={type === 'general' ? 'on' : ''} onClick={() => setType('general')}>Compte / sous-compte</button>
          <button className={type === 'auxiliaire' ? 'on' : ''} onClick={() => setType('auxiliaire')}>Tiers (auxiliaire)</button>
        </div>
      )}
      <div className="form-grid">
        <label className={`field${errors.numero ? ' has-error' : ''}`}>
          <span>{type === 'general' ? 'Numéro' : 'Code tiers'}</span>
          <input className="mono" value={numero} disabled={lockNumero} onChange={(e) => setNumero(e.target.value)} autoFocus={!numero && !parent} />
          {lockNumero && <small className="muted">Compte collectif : le numéro est fixe. Pour un nouveau client ou fournisseur, utilisez « + Nouveau client / fournisseur » dans la saisie.</small>}
          {type === 'general' && !editing && <small className="muted">Ex. 4411 → le prochain sous-compte libre est proposé (44110003).</small>}
          {exists && <small className="error">Le compte {exists.numero} existe déjà : {exists.libelle}.</small>}
          {errors.numero && <small className="error">{errors.numero.join(' ')}</small>}
        </label>
        <label className={`field${errors.libelle ? ' has-error' : ''}`}>
          <span>Libellé</span>
          <input value={libelle} onChange={(e) => setLibelle(e.target.value)} autoFocus={!!numero || !!parent} placeholder={parent?.collectif === 'client' ? 'Client X' : 'Fournisseur X'} />
          {errors.libelle && <small className="error">{errors.libelle.join(' ')}</small>}
        </label>
        {type === 'auxiliaire' && !editing && (
          <label className={`field wide${errors.compte_collectif ? ' has-error' : ''}`}>
            <span>Compte collectif</span>
            <select value={collectif} onChange={(e) => setCollectif(Number(e.target.value) || '')}>
              <option value="">— choisir —</option>
              {collectifs.map((c) => <option key={c.id} value={c.id}>{c.numero} — {c.libelle}</option>)}
            </select>
            {errors.compte_collectif && <small className="error">{errors.compte_collectif.join(' ')}</small>}
          </label>
        )}
      </div>
      {doublons.length > 0 && (
        <div className="alert alert-warn">
          Attention : ce libellé existe déjà — {doublons.slice(0, 3).map((c) => `${c.numero} ${c.libelle}`).join(', ')}.
          Vérifiez qu'il ne s'agit pas du même tiers.
        </div>
      )}
      {editing?.mouvemente && <p className="muted small">Ce compte a des écritures : il peut être renommé mais pas supprimé.</p>}
      {errors.detail && <div className="alert alert-error">{errors.detail.join(' ')}</div>}
    </Modal>
  )
}
