export interface CompanyAccess {
  id: number
  raison_sociale: string
  is_active: boolean
  role: string
  role_label: string
  permissions: string[]
}

export interface User {
  id: number
  username: string
  first_name: string
  last_name: string
  full_name: string
  email: string
  telephone?: string
  is_active: boolean
  is_superuser: boolean
  must_change_password: boolean
  last_login: string | null
  date_joined?: string
  companies?: CompanyAccess[]
}

export interface Company {
  id: number
  raison_sociale: string
  nom_commercial: string
  forme_juridique: string
  capital: string | null
  activite: string
  ice: string
  identifiant_fiscal: string
  registre_commerce: string
  taxe_professionnelle: string
  cnss: string
  adresse: string
  ville: string
  code_postal: string
  pays: string
  telephone: string
  email: string
  devise: string
  mois_debut_exercice: number
  longueur_comptes: number
  assujetti_tva: boolean
  regime_tva: 'mensuelle' | 'trimestrielle'
  is_active: boolean
  created_at: string
  updated_at: string
}

export interface FiscalPeriod {
  id: number
  numero: number
  libelle: string
  date_debut: string
  date_fin: string
  est_verrouillee: boolean
}

export interface FiscalYear {
  id: number
  code: string
  libelle: string
  date_debut: string
  date_fin: string
  statut: 'ouvert' | 'cloture'
  statut_label: string
  cloture_le: string | null
  cloture_par_nom: string | null
  created_at: string
  nb_mois: number
  periods: FiscalPeriod[]
}

export interface Account {
  id: number
  numero: string
  libelle: string
  type_compte: 'general' | 'auxiliaire'
  type_compte_label: string
  classe: string
  classe_label: string
  type_collectif: string
  type_collectif_label: string
  compte_collectif: number | null
  compte_collectif_numero: string | null
  compte_collectif_libelle: string | null
  lettrable: boolean
  est_actif: boolean
  ice: string
  identifiant_fiscal: string
  adresse: string
  telephone: string
  email: string
  notes: string
  nb_auxiliaires: number
}

export interface ReferenceAccount {
  id: number
  numero: string
  libelle: string
  classe: string
  est_imputable: boolean
  type_collectif: string
  lettrable: boolean
}

export interface Membership {
  id: number
  username: string
  full_name: string
  email: string
  user_is_active: boolean
  role: string
  role_label: string
  extra_permissions: string[]
  revoked_permissions: string[]
  effective_permissions: string[]
  is_active: boolean
  created_at: string
}

export interface Catalog {
  roles: { code: string; label: string; permissions: string[] }[]
  permissions: { code: string; label: string }[]
}

export interface AuditEntry {
  id: number
  created_at: string
  username: string
  action: string
  action_label: string
  object_type: string
  object_id: string
  object_repr: string
  old_values: Record<string, unknown> | null
  new_values: Record<string, unknown> | null
  reason: string
  ip_address: string | null
}

export interface SavedPeriod {
  id: number
  nom: string
  date_debut: string
  date_fin: string
}

export interface Journal {
  id: number
  code: string
  libelle: string
  type_journal: string
  type_label: string
  compte_contrepartie: number | null
  compte_contrepartie_numero: string | null
  est_actif: boolean
  nb_ecritures: number
}

export interface LigneEcriture {
  id?: number
  compte: number | null
  compte_numero?: string
  compte_libelle?: string
  compte_auxiliaire: number | null
  aux_numero?: string | null
  aux_libelle?: string | null
  libelle: string
  debit: string
  credit: string
  echeance: string | null
  lettrage?: string
  piece?: string
}

export interface Ecriture {
  id: number
  journal: number
  journal_code: string
  date: string
  numero_piece: string
  reference: string
  libelle: string
  statut: 'brouillard' | 'validee'
  statut_label: string
  source: string
  source_label: string
  total: string
  fiscal_year: number
  fiscal_year_code: string
  fiscal_year_cloture: boolean
  extourne_de: number | null
  created_at: string
  created_by_nom: string | null
  validated_at: string | null
  validated_by_nom: string | null
  lignes: LigneEcriture[]
  avertissements?: string[]
}

export interface LigneConsultation {
  id: number
  ecriture_id: number
  date: string
  journal_code: string
  numero_piece: string
  reference: string
  statut: string
  compte_numero: string
  compte_libelle: string
  aux_numero: string | null
  aux_libelle?: string | null
  exercice?: string
  piece?: string
  libelle: string
  debit: string
  credit: string
  lettrage: string
}

export interface CompteSaisie {
  id: number
  numero: string
  libelle: string
  type: 'general' | 'auxiliaire'
  collectif: string
  compte_collectif: number | null
  mouvemente?: boolean
}
