/** Menu principal horizontal (§5.2). `phase` = rubrique prévue dans une phase ultérieure. */

export interface NavItem {
  label: string
  to: string
  perm?: string
  admin?: boolean
  phase?: number
  shortcut?: string
}
export interface NavSection {
  label: string
  to?: string
  perm?: string
  items?: NavItem[]
}

export const NAV: NavSection[] = [
  { label: 'Accueil', to: '/accueil' },
  {
    label: 'Général',
    items: [
      { label: 'Plan comptable', to: '/general/plan-comptable', perm: 'plan.consulter', shortcut: 'Alt+P' },
      { label: 'Clients et fournisseurs', to: '/general/tiers', perm: 'plan.consulter', shortcut: 'Alt+T' },
      { label: 'Exercices et périodes', to: '/general/exercices', perm: 'exercice.consulter', shortcut: 'Alt+E' },
    ],
  },
  {
    label: 'Journaux',
    items: [
      { label: 'Consultation des journaux', to: '/journaux', perm: 'ecriture.consulter', shortcut: 'Alt+J' },
      { label: "Recherche d'écriture", to: '/recherche', perm: 'ecriture.consulter', shortcut: 'Alt+R' },
      { label: 'Gestion des journaux', to: '/journaux/gestion', perm: 'ecriture.consulter' },
    ],
  },
  {
    label: 'Balance',
    items: [
      { label: 'Balance générale', to: '/balance', perm: 'etats.consulter', shortcut: 'Alt+B' },
      { label: 'Balance auxiliaire', to: '/balance/auxiliaire', perm: 'etats.consulter' },
      { label: 'Grand livre', to: '/balance/grand-livre', perm: 'etats.consulter', shortcut: 'Alt+G' },
    ],
  },
  {
    label: 'Saisie',
    items: [
      { label: 'Saisie des écritures', to: '/saisie', perm: 'ecriture.saisir', shortcut: 'Alt+S' },
      { label: 'Importation Excel', to: '/saisie/import', perm: 'ecriture.importer' },
      { label: 'Exportation Excel', to: '/saisie/export', perm: 'ecriture.exporter' },
    ],
  },
  {
    label: 'TVA',
    items: [
      { label: 'Factures de vente', to: '/tva/factures/vente', perm: 'tva.consulter', shortcut: 'Alt+V' },
      { label: "Factures d'achat", to: '/tva/factures/achat', perm: 'tva.consulter', shortcut: 'Alt+A' },
      { label: 'Déclaration de TVA', to: '/tva/declaration', perm: 'tva.consulter', shortcut: 'Alt+D' },
      { label: 'Délais de paiement', to: '/tva/delais', perm: 'tva.consulter' },
    ],
  },
  { label: 'Paie', to: '/paie', perm: 'paie.consulter' },
  { label: 'Rapprochement', to: '/rapprochement', perm: 'ecriture.consulter' },
  { label: 'Suivi', to: '/suivi', perm: 'ecriture.consulter' },
  {
    label: 'Rapports',
    items: [
      { label: 'Bilan et CPC', to: '/rapports/etats', perm: 'etats.consulter' },
      { label: 'Liasse fiscale (tableaux 1 à 27)', to: '/rapports/liasse', perm: 'etats.consulter', shortcut: 'Alt+L' },
      { label: 'Export AGL', to: '/rapports/agl', phase: 5 },
    ],
  },
  {
    label: 'Outils',
    items: [
      { label: 'Historique des opérations', to: '/outils/historique', perm: 'historique.consulter' },
      { label: 'Référentiel CGNC', to: '/outils/referentiel' },
    ],
  },
  {
    label: 'Paramètres',
    items: [
      { label: 'Fiche société', to: '/parametres/societe', perm: 'societe.consulter' },
      { label: 'Utilisateurs et droits', to: '/parametres/utilisateurs', perm: 'utilisateurs.gerer' },
      { label: 'Toutes les sociétés', to: '/parametres/societes', admin: true },
      { label: 'Comptes utilisateurs', to: '/parametres/comptes', admin: true },
    ],
  },
]

export const PHASE_LABELS: Record<number, string> = {
  4: 'Prochaine étape — Lettrage',
  5: 'Prochaine étape — Fiscalité',
  6: 'Prochaine étape — Fonctions avancées',
}
