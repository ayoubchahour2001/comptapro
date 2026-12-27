import { useState, type ChangeEvent } from 'react'
import { Field, fieldErrors } from '../components/ui'
import type { Company } from '../types'
import { DEVISES } from '../format'

export type CompanyDraft = Partial<Company> & { initialiser_plan?: boolean; premier_exercice?: number | null }

const MOIS = ['Janvier', 'Février', 'Mars', 'Avril', 'Mai', 'Juin', 'Juillet', 'Août', 'Septembre', 'Octobre', 'Novembre', 'Décembre']

export const EMPTY_COMPANY: CompanyDraft = {
  raison_sociale: '', nom_commercial: '', forme_juridique: 'SARL', activite: '', capital: null,
  ice: '', identifiant_fiscal: '', registre_commerce: '', taxe_professionnelle: '', cnss: '',
  adresse: '', ville: '', code_postal: '', pays: 'Maroc', telephone: '', email: '',
  devise: 'MAD', mois_debut_exercice: 1, longueur_comptes: 0, assujetti_tva: true, regime_tva: 'mensuelle',
}

/** Formulaire de paramètres société (§24), utilisé en création et en modification. */
export function useCompanyForm(initial: CompanyDraft) {
  const [form, setForm] = useState<CompanyDraft>(initial)
  const [errors, setErrors] = useState<Record<string, string[]>>({})
  const set = (k: keyof CompanyDraft) => (e: ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => {
    const t = e.target as HTMLInputElement
    let v: unknown = t.type === 'checkbox' ? t.checked : t.value
    if (['mois_debut_exercice', 'longueur_comptes', 'premier_exercice'].includes(k as string)) v = t.value === '' ? null : Number(t.value)
    if (k === 'capital') v = t.value === '' ? null : t.value.replace(/\s/g, '').replace(',', '.')
    setForm((f) => ({ ...f, [k]: v }))
  }
  return { form, setForm, errors, setErrors: (e: unknown) => setErrors(fieldErrors(e)), clearErrors: () => setErrors({}), set }
}

export function CompanyFields({
  form, errors, set, readOnly, creation,
}: {
  form: CompanyDraft
  errors: Record<string, string[]>
  set: (k: keyof CompanyDraft) => (e: ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => void
  readOnly?: boolean
  creation?: boolean
}) {
  const v = (k: keyof CompanyDraft) => (form[k] ?? '') as string | number
  return (
    <fieldset disabled={readOnly} className="plain">
      <h3 className="form-section">Identité</h3>
      <div className="form-grid">
        <Field label="Raison sociale *" error={errors.raison_sociale}><input value={v('raison_sociale')} onChange={set('raison_sociale')} /></Field>
        <Field label="Nom commercial" error={errors.nom_commercial}><input value={v('nom_commercial')} onChange={set('nom_commercial')} /></Field>
        <Field label="Forme juridique" error={errors.forme_juridique}>
          <input list="formes" value={v('forme_juridique')} onChange={set('forme_juridique')} />
          <datalist id="formes">{['SARL', 'SARL AU', 'SA', 'SAS', 'SNC', 'SCS', 'Personne physique', 'Coopérative', 'Association'].map((f) => <option key={f} value={f} />)}</datalist>
        </Field>
        <Field label="Capital social" error={errors.capital}><input inputMode="decimal" value={v('capital')} onChange={set('capital')} /></Field>
        <Field label="Activité" error={errors.activite} wide><input value={v('activite')} onChange={set('activite')} /></Field>
      </div>

      <h3 className="form-section">Identifiants légaux</h3>
      <div className="form-grid cols-3">
        <Field label="ICE" error={errors.ice} hint="15 chiffres"><input className="mono" maxLength={15} value={v('ice')} onChange={set('ice')} /></Field>
        <Field label="Identifiant fiscal (IF) *" error={errors.identifiant_fiscal}><input className="mono" value={v('identifiant_fiscal')} onChange={set('identifiant_fiscal')} /></Field>
        <Field label="Registre de commerce (RC)" error={errors.registre_commerce}><input className="mono" value={v('registre_commerce')} onChange={set('registre_commerce')} /></Field>
        <Field label="Taxe professionnelle" error={errors.taxe_professionnelle}><input className="mono" value={v('taxe_professionnelle')} onChange={set('taxe_professionnelle')} /></Field>
        <Field label="N° CNSS" error={errors.cnss}><input className="mono" value={v('cnss')} onChange={set('cnss')} /></Field>
      </div>

      <h3 className="form-section">Coordonnées</h3>
      <div className="form-grid cols-3">
        <Field label="Adresse" error={errors.adresse} wide><input value={v('adresse')} onChange={set('adresse')} /></Field>
        <Field label="Ville" error={errors.ville}><input value={v('ville')} onChange={set('ville')} /></Field>
        <Field label="Code postal" error={errors.code_postal}><input value={v('code_postal')} onChange={set('code_postal')} /></Field>
        <Field label="Pays" error={errors.pays}><input value={v('pays')} onChange={set('pays')} /></Field>
        <Field label="Téléphone" error={errors.telephone}><input value={v('telephone')} onChange={set('telephone')} /></Field>
        <Field label="E-mail" error={errors.email}><input type="email" value={v('email')} onChange={set('email')} /></Field>
      </div>

      <h3 className="form-section">Paramètres comptables et fiscaux</h3>
      <div className="form-grid cols-3">
        <Field label="Devise de tenue" error={errors.devise}>
          <select value={v('devise')} onChange={set('devise')}>
            {DEVISES.map((d) => <option key={d.code} value={d.code}>{d.label}</option>)}
            {!DEVISES.some((d) => d.code === form.devise) && form.devise && <option value={form.devise}>{form.devise}</option>}
          </select>
        </Field>
        <Field label="Mois de début d'exercice" error={errors.mois_debut_exercice}>
          <select value={v('mois_debut_exercice')} onChange={set('mois_debut_exercice')}>
            {MOIS.map((m, i) => <option key={m} value={i + 1}>{m}</option>)}
          </select>
        </Field>
        <Field label="Longueur des comptes" error={errors.longueur_comptes} hint="0 = libre ; ex. 8 → 34210000">
          <select value={v('longueur_comptes')} onChange={set('longueur_comptes')}>
            <option value={0}>Libre</option>
            {[4, 5, 6, 7, 8, 9, 10, 11, 12].map((n) => <option key={n} value={n}>{n} chiffres</option>)}
          </select>
        </Field>
        <Field label="Périodicité TVA" error={errors.regime_tva}>
          <select value={v('regime_tva')} onChange={set('regime_tva')}>
            <option value="mensuelle">Déclaration mensuelle</option>
            <option value="trimestrielle">Déclaration trimestrielle</option>
          </select>
        </Field>
        <label className="check">
          <input type="checkbox" checked={!!form.assujetti_tva} onChange={set('assujetti_tva')} /> Assujettie à la TVA
        </label>
      </div>

      {creation && (
        <>
          <h3 className="form-section">Initialisation du dossier</h3>
          <div className="form-grid">
            <label className="check">
              <input type="checkbox" checked={!!form.initialiser_plan} onChange={set('initialiser_plan')} />
              Copier le plan comptable marocain (référentiel CGNC)
            </label>
            <Field label="Créer le premier exercice" error={errors.premier_exercice} hint="Année, ex. 2026 — laisser vide pour plus tard">
              <input type="number" min={1990} max={2100} value={form.premier_exercice ?? ''} onChange={set('premier_exercice')} />
            </Field>
          </div>
        </>
      )}
    </fieldset>
  )
}
