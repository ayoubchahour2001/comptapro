/**
 * Suivi du dossier : où en est la comptabilité, mois par mois.
 * 1) déclarations fiscales et sociales, 2) écritures par journal, 3) lettrage des tiers.
 * Le mois où le travail s'est arrêté est marqué en rouge.
 */
import { useCallback, useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api'
import { Badge, Loading, PageHeader, useToast } from '../components/ui'
import { useApp } from '../context/AppContext'

interface Cell { mois: string; statut: string; nb?: number; brouillards?: number; lettrees?: number }
interface Row { code?: string; id?: number; numero?: string; libelle: string; type?: string; cellules: Cell[]; dernier: string | null; a_jour: boolean; manuel?: boolean; lien?: string }
interface Data { exercice: string; mois: string[]; mois_labels: string[]; declarations: Row[]; journaux: Row[]; lettrage: Row[] }

const ICON: Record<string, string> = { fait: '✓', brouillon: '◐', a_faire: '✗', en_cours: '…', partiel: '◐', futur: '', na: '', vide: '' }

export default function Suivi() {
  const { fiscalYear, can, company } = useApp()
  const toast = useToast()
  const navigate = useNavigate()
  const [data, setData] = useState<Data | null>(null)
  const [tiers, setTiers] = useState<'tous' | 'client' | 'fournisseur' | 'retard'>('retard')

  const load = useCallback(() => {
    if (!fiscalYear) return
    api<Data>('/suivi/', { params: { fiscal_year: fiscalYear.id } }).then(setData).catch((e) => toast.error(e))
  }, [fiscalYear]) // eslint-disable-line
  useEffect(() => { setData(null); load() }, [load, company?.id])

  const toggle = async (r: Row, c: Cell) => {
    if (!r.manuel || !can('suivi.gerer') || c.statut === 'na' || c.statut === 'futur') return
    try { await api('/suivi/', { method: 'POST', body: { code: r.code, mois: c.mois, fait: c.statut !== 'fait' } }); load() } catch (e) { toast.error(e) }
  }

  const grid = (rows: Row[], kind: 'decl' | 'jnl' | 'let') => (
    <div className="table-scroll">
      <table className="table suivi-table">
        <thead><tr><th className="suivi-lib">{kind === 'decl' ? 'Déclaration' : kind === 'jnl' ? 'Journal' : 'Compte'}</th>
          {data!.mois_labels.map((m, i) => <th key={i} className="center">{m}</th>)}<th>Arrêté à</th></tr></thead>
        <tbody>
          {rows.map((r, ri) => (
            <tr key={ri}>
              <td className="suivi-lib">
                {kind === 'let' ? <button className="link-btn" onClick={() => navigate(`/rapprochement?compte=${encodeURIComponent(r.numero!)}`)}><span className="mono">{r.numero}</span> {r.libelle}</button>
                  : kind === 'jnl' ? <><Badge>{r.code}</Badge> {r.libelle}</>
                    : r.lien ? <button className="link-btn" onClick={() => navigate(r.lien!)}>{r.libelle}</button> : <>{r.libelle}{r.manuel && <small className="muted"> (cliquer pour cocher)</small>}</>}
              </td>
              {r.cellules.map((c, i) => {
                const stop = r.dernier === c.mois
                return (
                  <td key={i} className={`center suivi-cell s-${c.statut}${stop ? (r.a_jour ? ' stop ok' : ' stop') : ''}${r.manuel && c.statut !== 'na' && c.statut !== 'futur' ? ' clickable' : ''}`}
                    title={kind === 'jnl' ? `${c.nb ?? 0} écriture(s)${c.brouillards ? ` dont ${c.brouillards} en brouillard` : ''}` : kind === 'let' ? `${c.lettrees ?? 0} / ${c.nb ?? 0} ligne(s) lettrée(s)` : c.statut}
                    onClick={() => toggle(r, c)}>
                    {kind === 'jnl' ? (c.nb ? c.nb : '') : ICON[c.statut]}
                  </td>
                )
              })}
              <td className="nowrap">{r.dernier ? <span className={r.a_jour ? 'suivi-ok' : 'suivi-late'}>{data!.mois_labels[data!.mois.indexOf(r.dernier)]}</span> : <span className="suivi-late">rien</span>}</td>
            </tr>
          ))}
          {!rows.length && <tr><td colSpan={data!.mois.length + 2} className="empty">Rien à suivre.</td></tr>}
        </tbody>
      </table>
    </div>
  )

  if (!fiscalYear) return <p className="empty">Choisissez un exercice.</p>
  const let_ = (data?.lettrage ?? []).filter((r) => tiers === 'tous' || (tiers === 'retard' ? !r.a_jour : r.type === tiers))
  return (
    <div>
      <PageHeader title={`Suivi du dossier — ${company?.raison_sociale ?? ''} ${fiscalYear.code}`}
        subtitle={<>Le mois où le travail s'est arrêté est marqué <span className="suivi-late">en rouge</span> (en vert s'il est à jour). ✓ fait · ✗ en retard · … période close, dépôt pas encore échu.</>} />
      {!data ? <Loading /> : (
        <>
          <section className="card"><h2 className="suivi-h">1. Déclarations fiscales et sociales</h2>{grid(data.declarations, 'decl')}</section>
          <section className="card"><h2 className="suivi-h">2. Écritures comptables par journal <small className="muted">(nombre d'écritures par mois)</small></h2>{grid(data.journaux, 'jnl')}</section>
          <section className="card">
            <div className="tva-detail-head" style={{ marginBottom: 8 }}>
              <h2 className="suivi-h" style={{ margin: 0 }}>3. Lettrage des clients, fournisseurs et sous-comptes</h2>
              <div className="seg">
                <button className={tiers === 'retard' ? 'on' : ''} onClick={() => setTiers('retard')}>À rapprocher ({data.lettrage.filter((r) => !r.a_jour).length})</button>
                <button className={tiers === 'client' ? 'on' : ''} onClick={() => setTiers('client')}>Clients</button>
                <button className={tiers === 'fournisseur' ? 'on' : ''} onClick={() => setTiers('fournisseur')}>Fournisseurs</button>
                <button className={tiers === 'tous' ? 'on' : ''} onClick={() => setTiers('tous')}>Tous ({data.lettrage.length})</button>
              </div>
            </div>
            {grid(let_, 'let')}
          </section>
        </>
      )}
    </div>
  )
}
