"""
Modèles du Bilan et du CPC — structure du CGNC (modèle normal, présentation simplifiée).

⚠ À faire valider par un expert-comptable au Maroc (§17, §32).
Chaque poste est défini par des préfixes de comptes. Un compte est rattaché au
poste dont le préfixe est le plus long. Les montants sont les soldes nets :
  - actif : débit − crédit (brut) ; amortissements et provisions : crédit − débit ;
  - passif : crédit − débit ;
  - produits : crédit − débit ; charges : débit − crédit.
Pour adapter les modèles, modifier ce fichier (aucune autre modification nécessaire).
"""

# (code, libellé, préfixes brut, préfixes amortissements/provisions)
BILAN_ACTIF = [
    ("ACTIF IMMOBILISÉ", [
        ("A", "Immobilisations en non-valeurs", ["21"], ["281"]),
        ("B", "Immobilisations incorporelles", ["22"], ["282", "292"]),
        ("C", "Immobilisations corporelles", ["23"], ["283", "293"]),
        ("D", "Immobilisations financières", ["24", "25"], ["294", "295"]),
        ("E", "Écarts de conversion – Actif (immobilisé)", ["27"], []),
    ]),
    ("ACTIF CIRCULANT (hors trésorerie)", [
        ("F", "Stocks", ["31"], ["391"]),
        ("G", "Créances de l'actif circulant", ["34"], ["394"]),
        ("H", "Titres et valeurs de placement", ["35"], ["395"]),
        ("I", "Écarts de conversion – Actif (circulant)", ["37"], []),
    ]),
    ("TRÉSORERIE – ACTIF", [
        ("J", "Trésorerie – Actif (chèques, banques, caisses)", ["51"], ["59"]),
    ]),
]

# (code, libellé, préfixes) ; "RESULTAT" = résultat net de l'exercice calculé par le CPC
BILAN_PASSIF = [
    ("FINANCEMENT PERMANENT", [
        ("A1", "Capital social ou personnel", ["111"]),
        ("A2", "Primes d'émission, de fusion et d'apport", ["112"]),
        ("A3", "Écarts de réévaluation", ["113"]),
        ("A4", "Réserve légale", ["114"]),
        ("A5", "Autres réserves", ["115"]),
        ("A6", "Report à nouveau", ["116"]),
        ("A7", "Résultats nets en instance d'affectation", ["118"]),
        ("A8", "Résultat net de l'exercice", ["119", "RESULTAT"]),
        ("B", "Capitaux propres assimilés", ["13"]),
        ("C", "Dettes de financement", ["14"]),
        ("D", "Provisions durables pour risques et charges", ["15"]),
        ("L", "Comptes de liaison des établissements", ["16"]),
        ("E", "Écarts de conversion – Passif (permanent)", ["17"]),
    ]),
    ("PASSIF CIRCULANT (hors trésorerie)", [
        ("F", "Dettes du passif circulant", ["44"]),
        ("G", "Autres provisions pour risques et charges", ["45"]),
        ("H", "Écarts de conversion – Passif (circulant)", ["47"]),
    ]),
    ("TRÉSORERIE – PASSIF", [
        ("I", "Trésorerie – Passif (crédits, banques créditrices)", ["55"]),
    ]),
]

# CPC : (code, libellé, sens, [(libellé poste, préfixes)])  sens = "P" produit / "C" charge
CPC = [
    ("I", "PRODUITS D'EXPLOITATION", "P", [
        ("Ventes de marchandises (en l'état)", ["711"]),
        ("Ventes de biens et services produits", ["712"]),
        ("Variation de stocks de produits", ["713"]),
        ("Immobilisations produites par l'entreprise pour elle-même", ["714"]),
        ("Subventions d'exploitation", ["716"]),
        ("Autres produits d'exploitation", ["718"]),
        ("Reprises d'exploitation ; transferts de charges", ["719"]),
    ]),
    ("II", "CHARGES D'EXPLOITATION", "C", [
        ("Achats revendus de marchandises", ["611"]),
        ("Achats consommés de matières et fournitures", ["612"]),
        ("Autres charges externes", ["613", "614"]),
        ("Impôts et taxes", ["616"]),
        ("Charges de personnel", ["617"]),
        ("Autres charges d'exploitation", ["618"]),
        ("Dotations d'exploitation", ["619"]),
    ]),
    ("IV", "PRODUITS FINANCIERS", "P", [
        ("Produits des titres de participation et autres titres immobilisés", ["732"]),
        ("Gains de change", ["733"]),
        ("Intérêts et autres produits financiers", ["738"]),
        ("Reprises financières ; transferts de charges", ["739"]),
    ]),
    ("V", "CHARGES FINANCIÈRES", "C", [
        ("Charges d'intérêts", ["631"]),
        ("Pertes de change", ["633"]),
        ("Autres charges financières", ["638"]),
        ("Dotations financières", ["639"]),
    ]),
    ("VIII", "PRODUITS NON COURANTS", "P", [
        ("Produits des cessions d'immobilisations", ["751"]),
        ("Subventions d'équilibre", ["756"]),
        ("Reprises sur subventions d'investissement", ["757"]),
        ("Autres produits non courants", ["758"]),
        ("Reprises non courantes ; transferts de charges", ["759"]),
    ]),
    ("IX", "CHARGES NON COURANTES", "C", [
        ("Valeurs nettes d'amortissements des immobilisations cédées", ["651"]),
        ("Subventions accordées", ["656"]),
        ("Autres charges non courantes", ["655", "658"]),
        ("Dotations non courantes aux amortissements et aux provisions", ["659"]),
    ]),
    ("XII", "IMPÔTS SUR LES RÉSULTATS", "C", [
        ("Impôts sur les résultats", ["67"]),
    ]),
]
