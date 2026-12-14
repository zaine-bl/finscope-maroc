# FinScope Maroc — Dictionnaire de données & rapport de profiling

*Semaine 1 — Discovery & Profiling. Document basé sur les **vrais fichiers** HCP, pas sur des
hypothèses.*

Source profilée : **HCP — Indice des Prix à la Consommation, mensuel (`I_I4166`)**, base 100 = 2017,
licence ODbL. Fichiers : `i_i4166_data.xlsx` + `i_i4166_metadata.xlsx`.

---

## 1. Structure réelle du fichier source

Le classeur `data` contient **un seul onglet `Data`** au **format large (wide)** :

```
r1 : (titre)
r2 : Villes | Divisions et groupes de produits | Août-2026 | Juill-2026 | ... | Janv-2017
r3+: National | (GR) GENERAL                    | 119.6     | 118.7      | ... | ...
```

- Les 2 premières colonnes sont des **libellés** ; les **116 colonnes suivantes sont des mois**.
- Les mois vont de **Août-2026 (gauche) à Janv-2017 (droite)** — ordre **décroissant**.
- En-têtes **en français uniquement**, sur une seule ligne. Pas d'arabe dans le fichier data.
- **0 % de valeurs manquantes** dans la matrice de chiffres (318 304 cellules, 0 vide).

Le classeur `metadata` confirme : périodicité **mensuelle**, unité **« Indice »**, source
**« Division des Indices Statistiques »**.

---

## 2. Dimensions observées

### Géographies — 19 (National + 18 villes)

`National`, Agadir, Casablanca, Fès, Kénitra, Marrakech, Oujda, Rabat, Tétouan, Meknès, Tanger,
Laâyoune, Dakhla, Guelmim, Settat, Safi, Béni Mellal, Al Hoceima, Errachidia.

### Catégories — 148, sur 4 niveaux hiérarchiques

Le **niveau se déduit de la longueur du code** entre parenthèses :

| Niveau | Code | Nombre | Exemple |
|--------|------|--------|---------|
| `GENERAL` | `GR` | 1 | `(GR) GENERAL` |
| `division` | 2 chiffres | 12 | `(01) PRODUITS ALIMENTAIRES…` |
| `groupe` | 3 chiffres | 43 | `(011) PRODUITS ALIMENTAIRES` |
| `classe` | 4 chiffres | 92 | `(0111) PAIN ET CÉRÉALES` |

Les 12 divisions : Produits alimentaires et boissons non alcoolisées (01) · Boissons alcoolisées,
tabac et stupéfiants (02) · Articles d'habillement et chaussures (03) · Logement, eau, gaz,
électricité (04) · Meubles et entretien du foyer (05) · Santé (06) · Transports (07) ·
Communications (08) · Loisirs et culture (09) · Enseignement (10) · Restaurants et hôtels (11) ·
Biens et services divers (12).

### Période — 116 mois

De **Janvier 2017** à **Août 2026**, en continu, sans trou.

---

## 3. Couverture par ville (⚠️ incomplète au détail fin)

**GENERAL et les 12 divisions sont présents dans TOUTES les villes.** Les **groupes** et **classes**
sont partiels pour certaines villes. On **n'invente jamais** les combinaisons absentes : on les
affiche seulement là où elles existent.

| Ville | GEN | DIV | GRP | CLS | Total |
|-------|----:|----:|----:|----:|------:|
| National | 1 | 12 | 43 | 92 | 148 |
| Casablanca, Fès, Kénitra, Marrakech, Oujda, Rabat, Tanger, Settat | 1 | 12 | 43 | 92 | 148 |
| Agadir, Meknès | 1 | 12 | 43 | 91 | 147 |
| Safi, Errachidia | 1 | 12 | 42–43 | 89–90 | 145 |
| Al Hoceima | 1 | 12 | 41 | 87 | 141 |
| Tétouan, Laâyoune | 1 | 12 | 41–42 | 85–86 | 140 |
| Guelmim | 1 | 12 | 40 | 86 | 139 |
| Béni Mellal | 1 | 12 | 41 | 84 | 138 |
| Dakhla | 1 | 12 | 38 | 79 | 130 |

---

## 4. Transformation attendue : unpivot (wide → long)

Le fichier est large ; la table de faits est **longue**. On dépivote les 116 colonnes-mois en lignes.

```
AVANT : Ville | Catégorie | Août-2026 | … | Janv-2017
APRÈS : Ville | Catégorie | reference_date | cpi_value
```

Volume résultant : **2 744 lignes × 116 mois = 318 304 observations**.

**Grain de la table de faits :**
> une ligne = **une ville × une catégorie × un mois** (fréquence mensuelle, base 2017, source `I_I4166`).

---

## 5. Schéma canonique (cible)

### `fact_cpi_observation`

| Colonne | Type | Origine / règle |
|---------|------|-----------------|
| `reference_date` | DATE | en-tête de colonne mois → 1er jour du mois |
| `geography_code` | STRING | colonne *Villes* (standardisée) |
| `category_code` | STRING | code entre parenthèses (`GR`, `01`, `011`, `0111`) |
| `cpi_value` | FLOAT64 | valeur de la cellule |
| `frequency` | STRING | constante `MONTHLY` |
| `index_base_year` | INT64 | constante `2017` |
| `source_id` | STRING | constante `I_I4166` |

Clé naturelle (unicité + clé du snapshot SCD2) :
`reference_date × geography_code × category_code × frequency × index_base_year`.

### `dim_geography`

| Colonne | Type | Règle |
|---------|------|-------|
| `geography_code` | STRING | clé |
| `geography_name` | STRING | libellé |
| `geography_type` | STRING | `NATIONAL` si `National`, sinon `CITY` |

### `dim_category`

| Colonne | Type | Règle |
|---------|------|-------|
| `category_code` | STRING | clé (`GR`, `01`, `011`, `0111`) |
| `category_label` | STRING | libellé sans le code |
| `category_level` | STRING | `GENERAL` / `division` / `groupe` / `classe` (longueur du code) |
| `parent_code` | STRING | code tronqué d'un niveau (`0111`→`011`→`01`→`GR`) ; `NULL` pour `GR` |

### `dim_date`

| Colonne | Type |
|---------|------|
| `reference_date` | DATE (1er du mois) |
| `year` | INT64 |
| `month` | INT64 |
| `quarter` | INT64 |

### `dim_data_source`

| Colonne | Type | Valeur |
|---------|------|--------|
| `source_id` | STRING | `I_I4166` |
| `source_name` | STRING | HCP — IPC mensuel (base 100 : 2017) |
| `frequency` | STRING | `MONTHLY` |
| `licence` | STRING | `ODbL` |
| `publisher` | STRING | HCP — Division des Indices Statistiques |

---

## 6. Règles de parsing & nettoyage

### Mois français → numéro (12 jetons observés)

| Jeton | Mois | | Jeton | Mois |
|-------|------|-|-------|------|
| Janv | 01 | | Juill | 07 |
| Févr | 02 | | Août | 08 |
| Mars | 03 | | Sept | 09 |
| Avr | 04 | | Oct | 10 |
| Mai | 05 | | Nov | 11 |
| Juin | 06 | | Déc | 12 |

Format de colonne : `"<Jeton>-AAAA"` → `reference_date = AAAA-MM-01`.

### Autres règles
- **Code catégorie** : extraire par regex `^\((\w+)\)\s*(.*)$` → `category_code` + `category_label`.
- **Niveau** : `GR` → GENERAL ; sinon par longueur du code (2/3/4).
- **`cpi_value`** : nombre décimal (point). Valeurs toujours positives.
- **Libellés géographie** : nettoyer les accents/casse de façon cohérente pour la jointure, mais
  **conserver le libellé d'origine** dans la couche `raw`.

---

## 7. Décisions & garde-fous

- **Périmètre v1 :** on charge **les 4 niveaux** (GENERAL + divisions + groupes + classes) → fidélité
  totale ; les marts choisiront le niveau selon la question.
- **Ne jamais mélanger les niveaux** dans un classement (une division contient ses groupes, qui
  contiennent leurs classes → double comptage). Filtrer via `category_level`.
- **Couverture ville partielle** au niveau groupe/classe → afficher seulement les combinaisons
  présentes, ne rien fabriquer.
- **Ne pas concaténer** la série base 2017 avec l'ancienne série base 2006 (panier et méthodo
  différents).
- Les comparaisons sont des comparaisons **d'évolution de prix**, pas de niveau absolu.

---

## 8. Prochaine étape (Semaine 2)

Ingestion Python : lire le XLSX → unpivot → structure canonique ci-dessus → écrire un CSV/Parquet,
calculer le SHA-256, et préparer le chargement idempotent dans BigQuery `raw`.
