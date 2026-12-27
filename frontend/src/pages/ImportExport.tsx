import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ApiError, api, download, upload } from '../api'
import { PeriodFilter, usePeriod } from '../components/PeriodFilter'
import { Badge, PageHeader, useToast } from '../components/ui'
import { useApp } from '../context/AppContext'
import { formatDate, formatEntier, formatMontant } from '../format'
import type { Journal } from '../types'

interface PLine {
  ligne: number
  date: string
  piece: string
  compte: string
  compte_resolu: string | null
  auxiliaire: string
  libelle: string
  debit: string
  credit: string
  erreurs: string[]
  avertissements: string[]
  exclue: boolean
  journal?: string
}
interface Modele { id: number; nom: string; journal: number | null; journal_code: string | null; mapping: Record<string, number>; en_tetes: boolean }
interface Preview {
  entetes: string[]
  apercu: string[][]
  mapping: Record<string, number>
  champs: { code: string; label: string; obligatoire: boolean }[]
  colonnes_detectees: string[]
  colonnes_manquantes: string[]
  erreur_globale?: string
  infos: string[]
  lignes: PLine[]
  pieces: { piece: string; lignes: number; equilibree: boolean }[]
  nb_lignes: number
  nb_exclues: number
  nb_erreurs: number
  nb_avertissements: number
  total_debit: string
  total_credit: string
}

export function ImportExcel() {
  const { company, fiscalYear, can } = useApp()
  const toast = useToast()
  const navigate = useNavigate()
  const p = usePeriod()
  const [journals, setJournals] = useState<Journal[]>([])
  const [journal, setJournal] = useState<number | '' | 'fichier'>('')
  const [mapping, setMapping] = useState<Record<string, number> | null>(null)
  const [enTetes, setEnTetes] = useState(true)
  const [modeles, setModeles] = useState<Modele[]>([])
  const [modeleNom, setModeleNom] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [valider, setValider] = useState(false)
  const [preview, setPreview] = useState<Preview | null>(null)
  const [exclude, setExclude] = useState<Set<number>>(new Set())
  const [onlyErrors, setOnlyErrors] = useState(false)
  const [busy, setBusy] = useState(false)
  const [done, setDone] = useState<{ ecritures_creees: number; lignes: number } | null>(null)

  useEffect(() => {
    api<Journal[]>('/journals/', { params: { actif: 1 } }).then((js) => {
      const usable = js.filter((j) => j.type_journal !== 'anouveaux')
      setJournals(usable)
    })
    api<Modele[]>('/import-modeles/').then(setModeles).catch(() => undefined)
  }, [company?.id])

  const j = journals.find((x) => x.id === journal)
  const form = (ex: Set<number>, map = mapping, et = enTetes) => {
    const fd = new FormData()
    fd.append('fichier', file!)
    fd.append('journal', String(journal))
    if (map) fd.append('mapping', JSON.stringify(map))
    fd.append('en_tetes', et ? '1' : '0')
    if (p.debut) fd.append('date_debut', p.debut)
    if (p.fin) fd.append('date_fin', p.fin)
    fd.append('exclure', [...ex].join(','))
    return fd
  }
  const analyse = async (ex = exclude, map = mapping, et = enTetes) => {
    if (!file || !journal) return
    setBusy(true)
    setDone(null)
    try {
      const r = await upload<Preview>('/imports/preview/', form(ex, map, et))
      setPreview(r)
      setMapping(r.mapping)
    } catch (e) {
      toast.error(e)
    } finally {
      setBusy(false)
    }
  }
  const toggle = (n: number) => {
    const s = new Set(exclude)
    if (s.has(n)) s.delete(n)
    else s.add(n)
    setExclude(s)
    analyse(s)
  }
  const excludeErrors = () => {
    const s = new Set(exclude)
    preview?.lignes.filter((l) => l.erreurs.length).forEach((l) => s.add(l.ligne))
    setExclude(s)
    analyse(s)
  }
  const commit = async () => {
    setBusy(true)
    try {
      const fd = form(exclude)
      if (valider) fd.append('valider', '1')
      const r = await upload<{ ecritures_creees: number; lignes: number }>('/imports/commit/', fd)
      setDone(r)
      setPreview(null)
      toast.ok(`${r.ecritures_creees} écriture(s) importée(s)${j ? ` dans ${j.code}` : ''}.`)
    } catch (e) {
      toast.error(e)
      const rapport = (e as ApiError & { data?: { rapport?: Preview } }).data?.rapport
      if (rapport) setPreview(rapport)
    } finally {
      setBusy(false)
    }
  }
  const lines = useMemo(() => (preview?.lignes ?? []).filter((l) => !onlyErrors || l.erreurs.length || l.avertissements.length), [preview, onlyErrors])
  const ready = preview && !preview.erreur_globale && preview.nb_erreurs === 0 && preview.pieces.length > 0

  return (
    <div>
      <PageHeader title="Importation Excel"
        subtitle="Importez des écritures préparées dans Excel (XLSX ou CSV) dans n'importe quel journal. Rien n'est enregistré avant votre confirmation."
        actions={<button className="btn" onClick={() => download('/imports/modele/').catch((e) => toast.error(e))}>⭳ Télécharger le modèle Excel</button>} />

      <section className="card">
        <div className="import-grid">
          <div>
            <label className="field"><span>Journal de destination</span>
              <select value={journal} onChange={(e) => { setJournal(e.target.value === 'fichier' ? 'fichier' : Number(e.target.value) || ''); setPreview(null) }}>
                <option value="">— Choisir le journal —</option>
                {journals.map((x) => <option key={x.id} value={x.id}>{x.code} — {x.libelle}</option>)}
                <option value="fichier">Plusieurs journaux : selon la colonne « Journal » du fichier</option>
              </select>
            </label>
            <div className="field"><span>Période autorisée</span><PeriodFilter p={p} /></div>
            <label className="field"><span>Fichier Excel ou CSV</span>
              <input type="file" accept=".xlsx,.csv,.txt" onChange={(e) => { setFile(e.target.files?.[0] ?? null); setPreview(null); setExclude(new Set()); setDone(null); setMapping(null) }} />
            </label>
            <label className="check"><input type="checkbox" checked={enTetes} onChange={(e) => { setEnTetes(e.target.checked); if (preview) analyse(exclude, mapping, e.target.checked) }} /> La première ligne du fichier contient les titres des colonnes</label>
            {modeles.length > 0 && (
              <label className="field"><span>Modèle de correspondance enregistré</span>
                <select value="" onChange={(e) => {
                  const m = modeles.find((x) => x.id === Number(e.target.value))
                  if (!m) return
                  setMapping(m.mapping)
                  setEnTetes(m.en_tetes)
                  if (m.journal && !journal) setJournal(m.journal)
                  toast.info(`Modèle « ${m.nom} » appliqué.`)
                  if (file && (journal || m.journal)) setTimeout(() => analyse(exclude, m.mapping, m.en_tetes), 0)
                }}>
                  <option value="">— Appliquer un modèle —</option>
                  {modeles.map((m) => <option key={m.id} value={m.id}>{m.nom}{m.journal_code ? ` (${m.journal_code})` : ''}</option>)}
                </select>
              </label>
            )}
            {can('ecriture.valider') && <label className="check"><input type="checkbox" checked={valider} onChange={(e) => setValider(e.target.checked)} /> Valider directement les écritures importées (sinon : brouillard)</label>}
          </div>
          <div className="recap">
            <h3>Récapitulatif avant import</h3>
            <dl className="kv">
              <dt>Société</dt><dd>{company?.raison_sociale}</dd>
              <dt>Exercice</dt><dd>{fiscalYear?.code}</dd>
              <dt>Code journal</dt><dd className="mono">{journal === 'fichier' ? 'selon le fichier' : j?.code}</dd>
              <dt>Nom du journal</dt><dd>{journal === 'fichier' ? 'Colonne « Journal »' : j?.libelle}</dd>
              <dt>Date de début</dt><dd>{formatDate(p.debut)}</dd>
              <dt>Date de fin</dt><dd>{formatDate(p.fin)}</dd>
              <dt>Fichier</dt><dd>{file?.name ?? '—'}</dd>
              <dt>Colonnes</dt><dd>{mapping ? `${Object.keys(mapping).length} associée(s)` : 'détection automatique'}</dd>
            </dl>
            <button className="btn btn-primary btn-block" disabled={!file || !journal || busy} onClick={() => { setExclude(new Set()); analyse(new Set()) }}>
              {busy ? 'Analyse…' : '1. Analyser le fichier'}
            </button>
          </div>
        </div>
        <p className="muted small">Après l'analyse, associez chaque colonne de votre fichier au bon champ (Date, Journal, Pièce, Compte, Libellé, Débit, Crédit…). Les lignes de même journal et même numéro de pièce forment une écriture ; chaque écriture est rangée dans le mois de sa date.</p>
      </section>

      {preview && preview.entetes && (
        <section className="card flush">
          <div className="card-head pad">
            <div>
              <h2>Correspondance des colonnes</h2>
              <small className="muted">Choisissez, pour chaque colonne du fichier, le champ correspondant. L'aperçu se met à jour.</small>
            </div>
            <div className="row-gap">
              <input className="compact" style={{ width: 200 }} placeholder="Nom du modèle (ex. Relevé BMCE)" value={modeleNom} onChange={(e) => setModeleNom(e.target.value)} />
              <button className="btn btn-sm" disabled={!modeleNom.trim() || !mapping} onClick={async () => {
                try {
                  const m = await api<Modele>('/import-modeles/', { method: 'POST', body: { nom: modeleNom.trim(), mapping, en_tetes: enTetes, journal: typeof journal === 'number' ? journal : null } })
                  setModeles([...modeles, m])
                  setModeleNom('')
                  toast.ok(`Modèle « ${m.nom} » enregistré.`)
                } catch (e) { toast.error(e) }
              }}>Enregistrer ce modèle</button>
            </div>
          </div>
          <div className="map-scroll">
            <table className="table dense map-table">
              <thead>
                <tr>
                  {preview.entetes.map((h, i) => {
                    const field = Object.entries(mapping ?? {}).find(([, v]) => v === i)?.[0] ?? ''
                    return (
                      <th key={i}>
                        <small className="muted">{h}</small>
                        <select className={`compact${field ? ' mapped' : ''}`} value={field} onChange={(e) => {
                          const next: Record<string, number> = {}
                          for (const [k, v] of Object.entries(mapping ?? {})) if (v !== i && k !== e.target.value) next[k] = v
                          if (e.target.value) next[e.target.value] = i
                          setMapping(next)
                          setExclude(new Set())
                          analyse(new Set(), next)
                        }}>
                          <option value="">— ignorer —</option>
                          {preview.champs.map((c) => <option key={c.code} value={c.code}>{c.label}{c.obligatoire ? ' *' : ''}</option>)}
                        </select>
                      </th>
                    )
                  })}
                </tr>
              </thead>
              <tbody>
                {preview.apercu.map((r, i) => <tr key={i}>{r.map((v, j) => <td key={j} className="small">{v}</td>)}</tr>)}
              </tbody>
            </table>
          </div>
          {preview.colonnes_manquantes.length > 0 && <div className="alert alert-warn" style={{ margin: 12 }}>À associer : {preview.colonnes_manquantes.join(', ')}.</div>}
        </section>
      )}

      {done && (
        <div className="alert alert-ok">
          ✓ {done.ecritures_creees} écriture(s) ({done.lignes} lignes) importée(s){j ? ` dans le journal ${j.code}` : ''} — chaque écriture est rangée dans le mois de sa date.{' '}
          <button className="link-btn link" onClick={() => navigate('/journaux')}>Voir le journal →</button>
        </div>
      )}

      {preview && (
        <section className="card flush">
          <div className="preview-head">
            <div className="chips-row">
              <Badge>{formatEntier(preview.nb_lignes)} lignes</Badge>
              <Badge>{preview.pieces.length} écriture(s)</Badge>
              {preview.nb_exclues > 0 && <Badge>{preview.nb_exclues} exclue(s)</Badge>}
              <Badge tone={preview.nb_erreurs ? 'danger' : 'ok'}>{preview.nb_erreurs} ligne(s) en erreur</Badge>
              {preview.nb_avertissements > 0 && <Badge tone="warn">{preview.nb_avertissements} avertissement(s)</Badge>}
              <span className="muted small">Débit {formatMontant(preview.total_debit)} · Crédit {formatMontant(preview.total_credit)}</span>
            </div>
            <div className="chips-row">
              <label className="check"><input type="checkbox" checked={onlyErrors} onChange={(e) => setOnlyErrors(e.target.checked)} /> Lignes à problème uniquement</label>
              {preview.nb_erreurs > 0 && <button className="btn btn-sm" onClick={excludeErrors}>Exclure toutes les lignes en erreur</button>}
              <button className="btn btn-primary" disabled={!ready || busy} onClick={commit}>
                2. Importer {preview.pieces.length} écriture(s){valider ? ' validées' : ' en brouillard'}
              </button>
            </div>
          </div>
          {preview.erreur_globale && <div className="alert alert-error" style={{ margin: 12 }}>{preview.erreur_globale} Colonnes détectées : {preview.colonnes_detectees.join(', ') || 'aucune'}.</div>}
          {preview.infos.map((i) => <div key={i} className="muted small" style={{ padding: '4px 14px' }}>ℹ {i}</div>)}
          {!preview.erreur_globale && (
            <table className="table dense">
              <thead><tr><th style={{ width: 60 }}>Exclure</th><th>Ligne</th><th>Date</th>{journal === 'fichier' && <th>Jnl</th>}<th>Pièce</th><th>Compte</th><th>Tiers</th><th>Libellé</th><th className="right">Débit</th><th className="right">Crédit</th><th>Contrôles</th></tr></thead>
              <tbody>
                {lines.map((l) => (
                  <tr key={l.ligne} className={l.exclue ? 'row-muted' : l.erreurs.length ? 'row-error' : l.avertissements.length ? 'row-warn' : ''}>
                    <td className="center"><input type="checkbox" checked={l.exclue} onChange={() => toggle(l.ligne)} /></td>
                    <td className="mono">{l.ligne}</td>
                    <td>{l.date.length === 10 && l.date[4] === '-' ? formatDate(l.date) : l.date}</td>
                    {journal === 'fichier' && <td className="mono">{l.journal}</td>}
                    <td className="mono">{l.piece}</td>
                    <td className="mono">{l.compte_resolu ?? l.compte}{l.compte_resolu && l.compte_resolu !== l.compte && <span className="muted small"> ({l.compte})</span>}</td>
                    <td className="mono">{l.auxiliaire}</td>
                    <td>{l.libelle}</td>
                    <td className="right">{Number(l.debit) ? formatMontant(l.debit) : ''}</td>
                    <td className="right">{Number(l.credit) ? formatMontant(l.credit) : ''}</td>
                    <td className="small">
                      {l.exclue ? <span className="muted">Exclue</span> : <>
                        {l.erreurs.map((e) => <div key={e} className="err">✗ {e}</div>)}
                        {l.avertissements.map((e) => <div key={e} className="warn">⚠ {e}</div>)}
                        {!l.erreurs.length && !l.avertissements.length && <span className="ok-txt">✓</span>}
                      </>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
      )}
    </div>
  )
}

export function ExportExcel() {
  const { company, fiscalYear } = useApp()
  const toast = useToast()
  const p = usePeriod()
  const [journals, setJournals] = useState<Journal[]>([])
  const [journal, setJournal] = useState('')
  const [statut, setStatut] = useState('')
  useEffect(() => { api<Journal[]>('/journals/').then(setJournals).catch(() => undefined) }, [company?.id])
  const go = (params: Record<string, string | number | undefined>) =>
    download('/exports/ecritures/', { fiscal_year: fiscalYear?.id, ...params }).then(() => toast.ok('Export téléchargé.')).catch((e) => toast.error(e))
  return (
    <div className="narrow-wide">
      <PageHeader title="Exportation Excel" subtitle="Le fichier exporté a les mêmes colonnes que le modèle d'import : il peut être réimporté sans perte." />
      <section className="card">
        <div className="form-grid">
          <label className="field"><span>Journal</span>
            <select value={journal} onChange={(e) => setJournal(e.target.value)}>
              <option value="">Tous les journaux</option>
              {journals.map((j) => <option key={j.id} value={j.id}>{j.code} — {j.libelle}</option>)}
            </select>
          </label>
          <label className="field"><span>Statut</span>
            <select value={statut} onChange={(e) => setStatut(e.target.value)}>
              <option value="">Toutes les écritures</option>
              <option value="validee">Validées uniquement</option>
              <option value="brouillard">Brouillard uniquement</option>
            </select>
          </label>
        </div>
        <div className="field"><span>Période</span><PeriodFilter p={p} /></div>
        <button className="btn btn-primary" onClick={() => go({ journal, date_debut: p.debut, date_fin: p.fin, statut })}>⭳ Exporter en Excel</button>
      </section>
      <section className="card">
        <div className="card-head"><h2>Exports rapides — exercice {fiscalYear?.code}</h2></div>
        <div className="quick-grid">
          {journals.filter((j) => j.nb_ecritures > 0).map((j) => (
            <button key={j.id} className="quick" onClick={() => go({ journal: j.id, date_debut: fiscalYear?.date_debut, date_fin: fiscalYear?.date_fin })}>
              <b>{j.code}</b><span>{j.libelle} — année complète</span>
            </button>
          ))}
          <button className="quick" onClick={() => go({ date_debut: fiscalYear?.date_debut, date_fin: fiscalYear?.date_fin })}>
            <b>Tout</b><span>Toutes les écritures de l'exercice</span>
          </button>
        </div>
      </section>
    </div>
  )
}
