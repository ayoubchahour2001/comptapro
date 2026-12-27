import { Fragment, useEffect, useState, type ChangeEvent } from 'react'
import { api } from '../api'
import { Badge, Confirm, Field, Modal, PageHeader, fieldErrors, useToast } from '../components/ui'
import { useApp } from '../context/AppContext'
import { formatDate, formatDateTime } from '../format'
import type { FiscalYear, SavedPeriod } from '../types'

function FiscalYearForm({ initial, anterieur, onClose, onSaved }: { initial?: FiscalYear; anterieur?: boolean; onClose: () => void; onSaved: (fy: FiscalYear) => void }) {
  const [form, setForm] = useState({
    code: initial?.code ?? '',
    libelle: initial?.libelle ?? '',
    date_debut: initial?.date_debut ?? '',
    date_fin: initial?.date_fin ?? '',
  })
  const [errors, setErrors] = useState<Record<string, string[]>>({})
  const [busy, setBusy] = useState(false)
  const toast = useToast()
  const set = (k: keyof typeof form) => (e: ChangeEvent<HTMLInputElement>) => setForm({ ...form, [k]: e.target.value })

  useEffect(() => {
    if (!initial)
      api<{ code: string; date_debut: string; date_fin: string }>('/fiscal-years/suggestion/', { params: { sens: anterieur ? 'anterieur' : undefined } })
        .then((s) => setForm((f) => ({ ...f, code: s.code, date_debut: s.date_debut, date_fin: s.date_fin, libelle: `Exercice ${s.code}` })))
        .catch(() => undefined)
  }, [initial, anterieur])

  const save = async () => {
    setBusy(true)
    setErrors({})
    try {
      const fy = initial
        ? await api<FiscalYear>(`/fiscal-years/${initial.id}/`, { method: 'PATCH', body: form })
        : await api<FiscalYear>('/fiscal-years/', { method: 'POST', body: form })
      toast.ok(initial ? 'Exercice modifié.' : `Exercice ${fy.code} créé avec ${fy.nb_mois} périodes.`)
      onSaved(fy)
    } catch (e) {
      setErrors(fieldErrors(e))
      toast.error(e)
    } finally {
      setBusy(false)
    }
  }

  return (
    <Modal
      title={initial ? `Modifier l'exercice ${initial.code}` : anterieur ? 'Exercice antérieur (reprise d\'historique)' : 'Nouvel exercice'}
      onClose={onClose}
      footer={<><button className="btn" onClick={onClose}>Annuler</button><button className="btn btn-primary" onClick={save} disabled={busy}>Enregistrer</button></>}
    >
      <div className="form-grid">
        <Field label="Code" error={errors.code}><input value={form.code} onChange={set('code')} maxLength={20} /></Field>
        <Field label="Libellé" error={errors.libelle}><input value={form.libelle} onChange={set('libelle')} /></Field>
        <Field label="Date de début" error={errors.date_debut}><input type="date" value={form.date_debut} onChange={set('date_debut')} /></Field>
        <Field label="Date de fin" error={errors.date_fin}><input type="date" value={form.date_fin} onChange={set('date_fin')} /></Field>
      </div>
      <p className="muted small">Les périodes mensuelles sont générées automatiquement. Durée maximale : 24 mois.</p>
    </Modal>
  )
}

function SavedPeriods() {
  const { savedPeriods, reloadSavedPeriods } = useApp()
  const toast = useToast()
  const [form, setForm] = useState({ nom: '', date_debut: '', date_fin: '' })
  const [errors, setErrors] = useState<Record<string, string[]>>({})
  const add = async () => {
    try {
      setErrors({})
      await api<SavedPeriod>('/saved-periods/', { method: 'POST', body: form })
      setForm({ nom: '', date_debut: '', date_fin: '' })
      await reloadSavedPeriods()
      toast.ok('Période mémorisée : elle apparaît dans le sélecteur de période.')
    } catch (e) {
      setErrors(fieldErrors(e))
      toast.error(e)
    }
  }
  const remove = async (id: number) => {
    await api(`/saved-periods/${id}/`, { method: 'DELETE' })
    await reloadSavedPeriods()
  }
  return (
    <section className="card">
      <div className="card-head"><h2>Mes périodes mémorisées</h2></div>
      <p className="muted small">Périodes personnalisées proposées dans la barre supérieure, en plus des mois, trimestres et de l'exercice complet.</p>
      <div className="inline-form">
        <Field label="Nom" error={errors.nom}><input value={form.nom} onChange={(e) => setForm({ ...form, nom: e.target.value })} placeholder="ex. Saison été" /></Field>
        <Field label="Du" error={errors.date_debut}><input type="date" value={form.date_debut} onChange={(e) => setForm({ ...form, date_debut: e.target.value })} /></Field>
        <Field label="Au" error={errors.date_fin}><input type="date" value={form.date_fin} onChange={(e) => setForm({ ...form, date_fin: e.target.value })} /></Field>
        <button className="btn" onClick={add} disabled={!form.nom || !form.date_debut || !form.date_fin}>Mémoriser</button>
      </div>
      {savedPeriods.length > 0 && (
        <ul className="chips">
          {savedPeriods.map((s) => (
            <li key={s.id}>
              <b>{s.nom}</b> {formatDate(s.date_debut)} → {formatDate(s.date_fin)}
              <button className="icon-btn" onClick={() => remove(s.id)} aria-label="Supprimer">×</button>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

export default function FiscalYears() {
  const { fiscalYears, fiscalYear, selectFiscalYear, reloadFiscalYears, can } = useApp()
  const toast = useToast()
  const [editing, setEditing] = useState<FiscalYear | 'new' | 'anterieur' | null>(null)
  const [closing, setClosing] = useState<FiscalYear | null>(null)
  const [reopening, setReopening] = useState<FiscalYear | null>(null)
  const [expanded, setExpanded] = useState<number | null>(fiscalYear?.id ?? null)

  return (
    <div>
      <PageHeader
        title="Exercices et périodes"
        subtitle="Création, consultation, clôture et réouverture exceptionnelle des exercices comptables."
        actions={can('exercice.creer') && <><button className="btn" onClick={() => setEditing('anterieur')} title="Ajouter l'exercice précédant le plus ancien (ex. 2025, 2024… jusqu'à la première année)">+ Exercice antérieur</button><button className="btn btn-primary" onClick={() => setEditing('new')}>+ Nouvel exercice</button></>}
      />
      <section className="card flush">
        <table className="table">
          <thead>
            <tr>
              <th>Code</th><th>Libellé</th><th>Début</th><th>Fin</th><th>Périodes</th><th>Statut</th><th>Clôture</th><th className="right">Actions</th>
            </tr>
          </thead>
          <tbody>
            {fiscalYears.map((fy) => (
              <Fragment key={fy.id}>
                <tr className={fy.id === fiscalYear?.id ? 'row-active' : ''}>
                  <td><button className="link-btn" onClick={() => setExpanded(expanded === fy.id ? null : fy.id)}>{expanded === fy.id ? '▾' : '▸'} <b>{fy.code}</b></button></td>
                  <td>{fy.libelle}</td>
                  <td>{formatDate(fy.date_debut)}</td>
                  <td>{formatDate(fy.date_fin)}</td>
                  <td>{fy.nb_mois}</td>
                  <td><Badge tone={fy.statut === 'ouvert' ? 'ok' : 'neutral'}>{fy.statut === 'cloture' ? '🔒 ' : ''}{fy.statut_label}</Badge></td>
                  <td className="muted small">{fy.cloture_le ? `${formatDateTime(fy.cloture_le)} · ${fy.cloture_par_nom ?? ''}` : ''}</td>
                  <td className="right actions">
                    {fy.id !== fiscalYear?.id && <button className="btn btn-sm" onClick={() => selectFiscalYear(fy.id)}>Activer</button>}
                    {fy.statut === 'ouvert' && can('exercice.modifier') && <button className="btn btn-sm" onClick={() => setEditing(fy)}>Modifier</button>}
                    {fy.statut === 'ouvert' && can('exercice.cloturer') && <button className="btn btn-sm" onClick={() => setClosing(fy)}>Clôturer</button>}
                    {fy.statut === 'cloture' && can('exercice.rouvrir') && <button className="btn btn-sm btn-danger-ghost" onClick={() => setReopening(fy)}>Rouvrir…</button>}
                  </td>
                </tr>
                {expanded === fy.id && (
                  <tr className="row-detail">
                    <td colSpan={8}>
                      <div className="period-grid">
                        {fy.periods.map((p) => (
                          <div key={p.id} className={`period-cell${p.est_verrouillee ? ' locked' : ''}`}>
                            <b>{String(p.numero).padStart(2, '0')}</b> {p.libelle}
                            <small>{formatDate(p.date_debut)} – {formatDate(p.date_fin)}</small>
                          </div>
                        ))}
                      </div>
                    </td>
                  </tr>
                )}
              </Fragment>
            ))}
            {!fiscalYears.length && (
              <tr><td colSpan={8} className="empty">Aucun exercice pour cette société.</td></tr>
            )}
          </tbody>
        </table>
      </section>

      <div className="note">
        <b>Règles appliquées :</b> pas de chevauchement entre exercices · clôture dans l'ordre chronologique ·
        un exercice clôturé n'est plus modifiable · réouverture réservée à l'administrateur, avec motif enregistré dans l'historique.
        La clôture génère automatiquement les à-nouveaux (report des soldes) dans l'exercice suivant ; une réouverture les supprime, ils sont recréés à la clôture suivante.
      </div>

      <SavedPeriods />

      {editing && (
        <FiscalYearForm
          initial={editing === 'new' || editing === 'anterieur' ? undefined : editing}
          anterieur={editing === 'anterieur'}
          onClose={() => setEditing(null)}
          onSaved={async (fy) => {
            setEditing(null)
            await reloadFiscalYears()
            if (!fiscalYear) selectFiscalYear(fy.id)
          }}
        />
      )}
      {closing && (
        <Confirm
          title={`Clôturer l'exercice ${closing.code}`}
          message={<>
            <p>Avant clôture, l'application vérifie qu'il ne reste <b>aucune écriture en brouillard</b> et que l'exercice est équilibré.</p>
            <p>Elle génère ensuite les <b>à-nouveaux</b> dans l'exercice suivant (créé si besoin) : soldes des comptes de bilan (classes 1 à 5, détaillés par tiers) et résultat de l'exercice en 1181 (bénéfice) ou 1189 (perte).</p>
            <p>Après clôture, les écritures de <b>{closing.code}</b> ne sont plus modifiables. Seul un administrateur pourra rouvrir l'exercice, avec justification.</p>
          </>}
          confirmLabel="Clôturer l'exercice"
          danger
          onConfirm={async () => {
            const r = await api<FiscalYear & { anouveaux: { exercice: string; piece: string; lignes: number } | null }>(`/fiscal-years/${closing.id}/cloturer/`, { method: 'POST' })
            toast.ok(r.anouveaux
              ? `Exercice ${closing.code} clôturé. À-nouveaux générés dans l'exercice ${r.anouveaux.exercice} (pièce ${r.anouveaux.piece}, ${r.anouveaux.lignes} lignes).`
              : `Exercice ${closing.code} clôturé.`)
            await reloadFiscalYears()
          }}
          onClose={() => setClosing(null)}
        />
      )}
      {reopening && (
        <Confirm
          title={`Réouverture exceptionnelle — ${reopening.code}`}
          message={<>La réouverture d'un exercice clôturé est une opération exceptionnelle. Elle sera enregistrée dans l'historique avec votre nom et le motif.</>}
          confirmLabel="Rouvrir l'exercice"
          danger
          requireReason={{ label: 'Motif de la réouverture', min: 10 }}
          onConfirm={async (motif) => {
            await api(`/fiscal-years/${reopening.id}/rouvrir/`, { method: 'POST', body: { motif } })
            toast.ok(`Exercice ${reopening.code} rouvert.`)
            await reloadFiscalYears()
          }}
          onClose={() => setReopening(null)}
        />
      )}
    </div>
  )
}
