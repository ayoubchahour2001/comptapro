# ComptaPro

Multi-company accounting web app for Moroccan businesses, based on the national chart of accounts (CGNC). It covers the full cycle: journal entries, VAT, general ledger, trial balance, balance sheet and income statement.

![Dashboard with demo data](docs/dashboard.png)

**Main features**

- Several companies and fiscal years, with five user profiles and permissions per company
- Journal entries with real-time balance checks, validation and reversal
- Excel and CSV import with an error report per line, and Excel and PDF export
- VAT invoices and VAT returns, bank and account reconciliation, simple payroll
- Audit history that cannot be edited

| Trial balance | Journals |
|---|---|
| ![Trial balance](docs/balance.png) | ![Journals](docs/journaux.png) |

**Built with:** Python, Django, Django REST Framework, React, TypeScript, PostgreSQL and Docker. The backend has 110 automated tests.

**Try it quickly without PostgreSQL**

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export DJANGO_DEBUG=1 DB_ENGINE=sqlite
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```

In a second terminal: `cd frontend && npm install && npm run dev`, then open http://localhost:5173.

The full documentation below is in French, because the app is made for Moroccan accountants.

---

# ComptaPro — Application web de comptabilité (Maroc)

Application de comptabilité multi-sociétés inspirée d'EBP, conforme au cahier des charges v1.0.
**État actuel : comptabilité complète jusqu'à la balance générale, au bilan et au CPC.**

| Couche | Technologie |
|---|---|
| Frontend | React 19 + TypeScript (Vite) |
| Backend | Python 3.13, Django 5.1, Django REST Framework |
| Base de données | PostgreSQL 16 |
| Exports | openpyxl (Excel), ReportLab (PDF) |
| Déploiement | Docker Compose, Nginx, Caddy (HTTPS automatique) |

---

## 1. Fonctions disponibles

### Fondations
| Cahier des charges | Réalisé |
|---|---|
| §2.3, §23 Connexion sécurisée | Session Django (cookie HttpOnly) + CSRF, mots de passe **Argon2**, limitation des tentatives, expiration de session, changement de mot de passe obligatoire à la 1re connexion |
| §3 Multi-sociétés | Sélection de la société au démarrage ; **isolation vérifiée côté serveur** sur chaque requête (`X-Company-Id`) |
| §3.4, §6 Plan comptable | Référentiel **CGNC** + plan propre à chaque société ; longueur de compte imposable (3421 → 34210000) ; comptes auxiliaires (tiers) rattachés à un collectif ; désactivation, jamais de suppression |
| §5 Interface | Menu horizontal ; barre supérieure société / exercice / période ; confirmations ; raccourcis clavier |
| §22 Droits et traçabilité | 5 profils, permissions ajustables par personne et par société ; historique non modifiable |

### Comptabilité
| Cahier des charges | Réalisé |
|---|---|
| §7 Journaux | VE, AC, BQ, CA, OD, PA, IM (+ AN à-nouveaux) créés pour chaque société ; création, renommage du code et du nom, compte de trésorerie, désactivation |
| §7.3–7.5, §9 Consultation | Filtre société / exercice / journal / dates ; recherche par compte, libellé, pièce, **montant exact**, code de lettrage, statut ; colonnes configurables ; totaux |
| §8 Saisie | Saisie multi-lignes, **plusieurs onglets**, totaux et équilibre en temps réel ; brouillard puis **validation par un utilisateur autorisé** ; écriture validée verrouillée, correction par **extourne** ; contrôles : dates, exercice ouvert, période non verrouillée, journal actif, comptes actifs, tiers obligatoire sur un collectif, **doublons signalés** ; n° de pièce proposé |
| §11 Import Excel | **Tous les journaux** ; XLSX et CSV ; détection des colonnes ; récapitulatif avant import ; prévisualisation avec **erreurs par n° de ligne** (colonnes manquantes, dates, comptes inexistants, montants, pièces déséquilibrées, doublons, lignes vides, journal différent, date hors période) ; exclusion de lignes ; import tout-ou-rien ; modèle Excel téléchargeable |
| §12 Export Excel | Par journal / période / statut, nom de fichier `VE_2026_06.xlsx`, mêmes colonnes que l'import (aller-retour) |
| §14 Balance | Balance générale (sous-totaux par classe, contrôle d'équilibre) et balance auxiliaire (clients, fournisseurs, personnel) ; filtres période, classe, plage de comptes, validées uniquement ; **Excel et PDF** |
| §15 Grand livre | Général et auxiliaire, **solde progressif**, report en début de période ; Excel et PDF |
| §4 Clôture | Contrôles (aucun brouillard, équilibre) ; **génération automatique des à-nouveaux** dans l'exercice suivant (classes 1 à 5 détaillées par tiers, résultat en 1181 / 1189) ; réouverture : à-nouveaux supprimés puis recréés |
| §17 États financiers | **Bilan** (brut / amortissements / net, N et N-1, contrôle actif = passif) et **CPC** (résultats d'exploitation, financier, courant, non courant, net ; N et N-1) au format CGNC ; date d'arrêté ; Excel et PDF |
| §19 Accueil | Chiffre d'affaires, achats, résultat, banques, caisse, créances clients, dettes fournisseurs, TVA, écritures en attente ; graphique mensuel produits / charges ; répartition des charges |

### Évolutions issues de la recette (« Remarques de test »)
| Remarque | Réalisé |
|---|---|
| Saisie — compte | Recherche dans la cellule compte (numéro avec ou sans espaces, ex. `4411 0003`, ou nom) ; nom du compte / tiers affiché dès le choix ; **création d'un compte ou sous-compte sans quitter la saisie** (« + Nouveau sous-compte 4411… » propose le numéro libre suivant, ex. 44110003) ; alerte si le libellé existe déjà ; modification du compte (`F2` ou ✎) ; suppression seulement si le compte n'a aucune écriture |
| Saisie — lignes | Colonne **N° pièce** entre Libellé et Débit (n° de facture par ligne, par défaut celui de l'écriture) ; interrupteur **Libellé automatique** (en haut à droite) qui recopie le libellé et la pièce sur les lignes suivantes, pour tous les journaux |
| Recherche d'écriture | Bouton dans la barre du haut (`Alt R`) : par **n° de compte / sous-compte** (grand livre du compte avec solde final débiteur ou créditeur), par **montant exact** (1 250,50) dans tous les journaux avec journal, pièce, débit ou crédit, ou par **libellé** ; **téléchargement Excel / PDF en un clic** |
| Balance | Case **« Afficher les comptes sans mouvement »** cochée par défaut (capital, réserves… à zéro) — aussi dans les exports |
| Import Excel | Étape de **correspondance des colonnes** (liste déroulante par colonne du fichier) ; option « plusieurs journaux selon la colonne Journal » ; fichier avec ou sans ligne de titres ; **modèles de correspondance** enregistrables ; chaque écriture rangée dans le mois de sa date ; consultation des journaux **mois par mois** (onglets) |
| Liasse fiscale | **Tableaux n°1 à n°27** du modèle normal (bilan actif Brut / Amortissements et provisions / Net N / Net N-1, passif, CPC, ESG, tableau de financement, ETIC) + identification ; tableaux d'information complétables à l'écran ; **Excel et PDF** (liasse complète ou un tableau). À faire valider par l'expert-comptable |
| Mes dossiers | Première page : toutes les sociétés avec **CA de l'exercice + devise** (MAD / EUR / USD… modifiable par dossier), résultat, écritures ; choix de l'exercice avant d'ouvrir ; ajout d'une société (période, TVA, devise, reprise du plan d'une autre société) ; **copie du plan comptable** (comptes, sous-comptes, tiers) d'une société vers les autres ; ajout d'**exercices antérieurs** (2025, 2024… jusqu'à la première année) |

### TVA (menu TVA)
| Fonction | Détail |
|---|---|
| Factures de vente / d'achat | Saisie HT + taux (20, 14, 10, 7, 0 %) par ligne : TVA et TTC calculés, écriture passée au journal VE / AC (TVA regroupée par taux sur 4455, 34552 ou 34551 pour les immobilisations), n° unique par tiers, encaissement / paiement (date + mode) avec écriture de règlement en banque ou en caisse |
| Déclaration de TVA | Mensuelle ou trimestrielle (au choix, par défaut selon la fiche société), régime des **encaissements** (droit commun) ou des **débits** ; calcul automatique : TVA facturée par taux − TVA récupérable (charges / immobilisations) − crédit antérieur = TVA due ou crédit à reporter ; relevé des déductions (n° facture, fournisseur, IF, ICE, HT, taux, TVA, mode et date de paiement) |
| Validation | Écriture de liquidation au journal OD (débit 4455, crédit 3455x, crédit 4456 ou débit 3456), crédit reporté automatiquement sur la période suivante, statut « déposée » (date + référence SIMPL), export PDF / Excel |
| Écritures saisies hors module | Prises en compte à leur date, taux déduit du HT de l'écriture et signalé |

| Relevé des déductions (modèle DGI) | Colonnes : N° pièce, N° facture, fournisseur, ICE, IF, désignation, HT, taux, TVA, TTC, mois, régime (1 mensuel / 2 trimestriel, choisi sur la 1re ligne et appliqué à toutes), prorata ; désignation et prorata modifiables ; filtre « 34552 seulement / tous les comptes 3455 » ; **fichier ZIP SIMPL-TVA** (XML `DeclarationReleveDeduction`, balises dans l'ordre du cahier des charges EDI, modes de paiement DGI 1 à 7) avec contrôles avant téléchargement (IF société, IF/ICE fournisseurs, date et mode de paiement) |
| Délais de paiement | Factures fournisseurs non rapprochées, alerte au-delà de 60 jours après la date de facture (date, échéance, jours de retard), retrait d'une facture de la liste (accord fournisseur), export Excel, suivi des dépôts trimestriels |

Non traités (à voir avec l'expert-comptable) : retenue à la source, autoliquidation, avoirs (passer une écriture d'extourne). Le prorata saisi figure dans le relevé Excel ; le fichier XML suit l'ordre de balises du cahier des charges EDI (sans balise prorata).

### Rapprochement, paie, suivi
| Écran | Détail |
|---|---|
| Rapprochement (lettrage) | Recherche de n'importe quel compte ou tiers, écritures avec solde progressif, sélection → **Lettrer** (codes A, B… Z, AA… uniques par compte ; lettrage partiel en minuscules), délettrage, lettrage automatique des montants identiques. Le règlement d'une facture saisi dans le module TVA est lettré automatiquement ; la date de paiement des écritures saisies hors module est reprise du lettrage |
| Paie | Salariés (CIN, CNSS, nom, prénom, date d'entrée, salaire de base, solde de congés) ; état mensuel (mois précédent par défaut) : jours d'absence → jours travaillés (base 26 j) et brut (base × jours / 26 + primes, modifiable), net saisi, congés restants (1,5 j acquis par mois) ; fiche salarié (ancienneté, congés acquis / pris / restants, primes, absences, historique) ; export Excel |
| Suivi | Trois tableaux mois par mois : déclarations (TVA, délais de paiement automatiques ; IR, CNSS, acomptes IS à cocher), écritures par journal (nombre par mois), lettrage des clients, fournisseurs et sous-comptes ; le mois où le travail s'est arrêté est marqué en rouge (vert s'il est à jour) |
| IF | Obligatoire à la création d'une société, affiché sur les cartes de l'accueil (avec les dates de l'exercice) et en tête de chaque tableau de la liasse (écran, PDF, Excel) |

Restent à faire (non nécessaires pour la balance et le bilan) : lettrage, déclarations de TVA, export AGL, Power BI, GED, modules complémentaires.

### Raccourcis clavier

| Raccourci | Action |
|---|---|
| `Ctrl K` | Recherche rapide / aller à un écran |
| `Alt S` / `Alt J` | Saisie / Consultation des journaux |
| `Alt B` / `Alt G` | Balance générale / Grand livre |
| `Alt R` / `Alt L` | Recherche d'écriture / Liasse fiscale |
| `Alt V` / `Alt A` / `Alt D` | Factures de vente / d'achat / Déclaration de TVA |
| `F2` dans la cellule compte | Modifier le compte choisi |
| `Alt P` / `Alt T` / `Alt E` / `Alt H` | Plan comptable / Tiers / Exercices / Accueil |
| `Entrée` sur le crédit de la dernière ligne | Ajoute une ligne pré-remplie avec le montant qui équilibre |
| `Ctrl S` / `Ctrl Entrée` | Enregistrer en brouillard / Enregistrer et valider |
| `/` | Placer le curseur dans la recherche |

---

## 2. Lancer en développement (sur votre ordinateur)

Prérequis : Python 3.12+, Node.js 20+, PostgreSQL 16.

```bash
# Base de données
createuser -P comptabilite        # mot de passe : comptabilite
createdb -O comptabilite comptabilite

# Backend (terminal 1)
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export DJANGO_DEBUG=1
python manage.py migrate
python manage.py seed_demo         # données de démonstration (facultatif)
python manage.py runserver         # http://localhost:8000

# Frontend (terminal 2)
cd frontend
npm install
npm run dev                        # http://localhost:5173
```

Données de démonstration (`seed_demo`) : 2 sociétés, exercice 2025 clôturé (avec à-nouveaux) et exercice 2026 avec environ 80 écritures (ventes, achats, banque, caisse, paie), dont quelques-unes en brouillard.

Comptes de démonstration — mot de passe `Demo-Compta-2026` :

| Identifiant | Profil |
|---|---|
| `admin` | Administrateur général (toutes les sociétés) |
| `comptable` | Comptable sur Société A et Société B (saisit, ne valide pas) |
| `lecteur` | Consultation seule sur Société A |

Pour un essai rapide sans PostgreSQL : `export DB_ENGINE=sqlite` avant `migrate`.

### Tests

```bash
cd backend && DJANGO_DEBUG=1 python manage.py test apps
```

Les tests couvrent les critères §31 : isolation des sociétés, permissions, exercices, plan comptable, historique, connexion/CSRF, journaux, saisie (équilibre, verrouillage, extourne, doublons), import (erreurs par ligne, exclusion, CSV), export/réimport, balance, grand livre, clôture et à-nouveaux, bilan (actif = passif) et CPC.

### Recette manuelle conseillée (avant de confier l'outil)

1. Se connecter en `comptable`, saisir une vente déséquilibrée (refusée), puis équilibrée (brouillard). Vérifier qu'il n'y a pas de bouton « valider ».
2. Se connecter en `admin`, valider l'écriture depuis Journaux ; vérifier qu'elle n'est plus modifiable, puis l'extourner.
3. Importer le modèle Excel (Saisie › Importation) après y avoir glissé une erreur : elle doit apparaître avec son n° de ligne.
4. Balance générale : total débit = total crédit ; cliquer un compte → grand livre ; exporter en PDF et Excel.
5. Bilan : badge « Actif = Passif » ; le résultat net du bilan = celui du CPC.
6. Valider les brouillards de 2026, clôturer 2026 : un exercice 2027 est créé avec l'écriture AN ; son bilan d'ouverture = bilan de clôture 2026.
7. Refaire un mois réel de la société et comparer la balance avec celle de l'ancien logiciel.

---

## 3. Déploiement sur le serveur Linux Cloud

Prérequis : Docker et Docker Compose, un nom de domaine pointant vers le serveur.

```bash
cp .env.example .env
nano .env        # SECRET_KEY, mots de passe, DOMAIN, DJANGO_HTTPS=1, ALLOWED_HOSTS, CSRF_TRUSTED_ORIGINS
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
```

- Caddy obtient et renouvelle automatiquement le certificat HTTPS.
- Au premier démarrage : migrations, chargement du référentiel CGNC et création de l'administrateur général (`ADMIN_USERNAME` / `ADMIN_PASSWORD`, à changer à la 1re connexion).
- Essai local sans domaine : `DJANGO_HTTPS=0` puis `docker compose up -d --build` → http://localhost:8080

### Sauvegardes et restauration

- Sauvegarde automatique quotidienne dans `backups/` (conservation : `BACKUP_RETENTION_DAYS`, 14 jours par défaut).
- Sauvegarde immédiate : `./scripts/backup-now.sh`
- Restauration : `./scripts/restore.sh backups/comptabilite_AAAAMMJJ_HHMMSS.dump`
- **Copier régulièrement `backups/` hors du serveur** (stockage objet, autre serveur) et tester une restauration (§23).

---

## 4. Organisation du code

```
backend/
  config/                 paramètres Django, URLs
  apps/core/              permissions, isolation société, commandes (seed_demo, load_cgnc, bootstrap_admin), tests
  apps/accounts/          utilisateurs, connexion
  apps/companies/         sociétés, affectations utilisateur ↔ société
  apps/fiscal/            exercices, périodes, périodes mémorisées
  apps/chart/             référentiel CGNC (data/cgnc.py) et plan comptable par société
  apps/audit/             historique des opérations
  apps/ledger/            journaux, écritures, règles de saisie, import/export Excel, clôture (à-nouveaux)
  apps/etats/             balance, grand livre, bilan, CPC, indicateurs ; cgnc_etats.py = modèles du bilan et du CPC
frontend/src/
  context/AppContext.tsx  société / exercice / période actifs
  components/             barre supérieure, menu horizontal, fenêtres, notifications
  pages/                  écrans
  nav.ts                  menu principal (ajouter ici les écrans des phases suivantes)
```

**Ajouter un module** : créer une app Django avec un modèle portant `company = ForeignKey(Company)`, une vue héritant de `CompanyScopedMixin` (isolation et permissions automatiques), déclarer ses codes de permission dans `apps/core/permissions.py`, puis ajouter l'écran dans `frontend/src/nav.ts` et `App.tsx`.

---

## 5. Points à faire valider (§32)

- **Plan comptable** : `backend/apps/chart/data/cgnc.py` reprend les comptes usuels du CGNC. Il doit être relu par un expert-comptable au Maroc ; après modification : `python manage.py load_cgnc`.
- **Règles de clôture** : durée maximale d'exercice (24 mois), clôture chronologique, réouverture dans l'ordre inverse.
- **Comptes collectifs et lettrables par défaut** (`COLLECTIFS` et `LETTRABLES` dans `cgnc.py`).
- **Modèles du bilan et du CPC** : `backend/apps/etats/cgnc_etats.py` (rattachement des comptes aux postes, présentation simplifiée du modèle normal). Les reclassements (clients créditeurs, fournisseurs débiteurs, banques créditrices) ne sont pas faits automatiquement.
- **Affectation du résultat** à la clôture : 1181 (bénéfice) / 1189 (perte) dans les à-nouveaux.

## 6. Prochaines étapes possibles

Lettrage automatique et manuel, déclaration de TVA (mensuelle / trimestrielle), export AGL (après analyse d'un fichier ZIP réel), modèles d'import personnalisables par journal, tableaux de bord avancés et Power BI.
