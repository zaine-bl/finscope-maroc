# FinScope Maroc — Architecture

> Plateforme d'intelligence économique sur le **coût de la vie au Maroc**, construite sur les
> données officielles du HCP (Indice des Prix à la Consommation).
>
> **Question centrale :** comment le coût de la vie a-t-il évolué au Maroc, et quelles villes et
> catégories de consommation ont connu les plus fortes hausses de prix ?

Chaque chiffre affiché par FinScope doit être rattaché à **une source identifiable, une période de
référence et un calcul reproductible**.

---

## 1. Vue d'ensemble

```mermaid
flowchart LR
  subgraph IAC["Infrastructure as Code — un seul terraform apply"]
    direction LR

    subgraph COLLECT["PART 1 — COLLECT"]
      SRC["Source HCP<br/>(IPC mensuel I_I4166<br/>+ annuel I_I3981, XLSX)"]
      ING["Job d'ingestion<br/>(Cloud Run)"]
      GCS[("Cloud Storage<br/>bucket landing<br/>1 fichier / run = historique")]
      RAW[("BigQuery<br/>dataset raw")]
      SRC --> ING -->|"fichier brut + SHA-256"| GCS -->|"load job"| RAW
    end

    subgraph TRANSFORM["PART 2 — TRANSFORM (dbt)"]
      DBT["dbt (BigQuery)"]
      STG[("staging / curated<br/>typé, nettoyé")]
      SNAP[("snapshot SCD2<br/>révisions d'observations")]
      MART[("marts : star schema<br/>dim_* + fact_cpi<br/>+ vues Q1–Q5")]
      RAW --> DBT --> STG --> MART
      DBT --> SNAP
    end

    ORCH["Orchestrateur<br/>(Cloud Composer / Scheduler)"]
    ORCH -->|"1. déclenche collect"| ING
    ORCH -->|"2. dbt build"| DBT

    APP["Application<br/>(Streamlit sur Cloud Run)"]
    MART --> APP
  end
```

**Principe de conception :** *discovery avant engineering*. On profile les vrais fichiers HCP
avant de figer le schéma. Chaque couche a une seule responsabilité.

---

## 2. Correspondance des composants (local → GCP)

Le projet a été conçu localement puis porté sur la stack cloud imposée par le capstone. La
modélisation et dbt ne changent presque pas ; seule l'infrastructure change.

| Brique logique        | Implémentation GCP                 | Rôle |
|-----------------------|------------------------------------|------|
| Entrepôt de données   | **BigQuery**                       | Stockage + calcul analytique (dbt-bigquery) |
| Zone d'atterrissage   | **Cloud Storage** (bucket landing) | 1 fichier XLSX brut par run = l'historique |
| Job d'ingestion       | **Cloud Run** (job)                | Télécharge, calcule le checksum, charge dans `raw` |
| Transformation        | **dbt**                            | staging → star schema + snapshot + marts |
| Orchestration         | **Cloud Composer** *(ou Cloud Scheduler)* | collect → transform, dans cet ordre |
| Infrastructure        | **Terraform**                      | tout le cloud provisionné en IaC |
| Application           | **Streamlit sur Cloud Run**        | lit les marts, répond à Q1–Q5 |
| CI                    | **GitHub Actions**                 | `dbt test`, lint, tests Python |

---

## 3. Flux de données et couches BigQuery

```
Source HCP (XLSX) ──► Cloud Run ──► GCS (landing) ──► BigQuery raw ──► dbt ──► marts ──► Streamlit
```

| Couche BigQuery        | Contenu | Matérialisation |
|------------------------|---------|-----------------|
| `raw`                  | données chargées telles quelles depuis le fichier | table |
| `staging` (curated)    | colonnes typées, valeurs nettoyées, libellés standardisés, garde-fous enum/plage | view / table |
| `marts` (analytics)    | star schema + vues métier Q1–Q5 | table |

**Grain de la table de faits :** une ligne = **une observation** = `période de référence × géographie
× catégorie × fréquence × base d'indice × série source`. Un même mois peut avoir un indice national,
un indice Casablanca, un indice « Alimentation »… ils ne doivent jamais être confondus ni agrégés par
accident.

**Star schema :**
- `fact_cpi_observation` (grain ci-dessus ; mesure : `cpi_value`)
- `dim_date` · `dim_geography` · `dim_category` · `dim_data_source`

---

## 4. SCD Type 2 — suivi des révisions

Le HCP peut **réviser une valeur déjà publiée** (ex. 121,45 → 121,60). On ne veut pas écraser
silencieusement : on historise.

- **Outil :** un `snapshot` dbt, `strategy='check'` sur `cpi_value`.
- **Clé naturelle :** `reference_date × geography_code × category_code × frequency × index_base_year`.
- **Résultat :** chaque révision ferme l'ancienne version (`dbt_valid_to`) et ouvre la nouvelle
  (`dbt_valid_to is null` = version courante). On obtient un suivi *bitemporal* : « valeur telle
  qu'on la connaissait à telle date ».

C'est un SCD2 authentique : on l'applique uniquement à ce qui change réellement (les observations),
pas aux dimensions stables (`dim_geography`, `dim_category`).

---

## 5. Idempotence et chargement incrémental

Deux évènements distincts à gérer :
1. **Nouvelle observation publiée** → insertion.
2. **Observation existante modifiée** → nouvelle version (voir §4).

Mécanismes :
- **SHA-256 par fichier** : même checksum ⇒ on saute le traitement ; checksum différent ⇒ on archive
  et on traite.
- **Clé naturelle** : pas de doublon d'observation ; `WRITE_TRUNCATE` + partitionnement, ou upsert.
- Re-exécuter le pipeline ne duplique pas les données et ne retravaille pas l'inchangé.

---

## 6. Orchestration

Un DAG qui déclenche **collect** puis **transform**, dans cet ordre.
- **Option retenue par défaut :** Cloud Composer (Airflow managé — l'outil enseigné).
- **Alternative à coût quasi nul :** Cloud Scheduler + Cloud Run (à justifier dans le README).
  > ⚠️ Composer est facturé en continu : on le lance pour la démo puis `terraform destroy`.

---

## 7. Infrastructure as Code (Terraform)

Toutes les ressources cloud sont provisionnées par Terraform : bucket, datasets BigQuery, job
Cloud Run, orchestrateur, comptes de service et rôles IAM (principe du moindre privilège).
Rien n'est codé en dur : `project`, `region`, noms de ressources viennent de variables / fichiers de
config lus **à la fois** par l'infra et par le code applicatif.

---

## 8. Sécurité et coût

- **Jamais committé** : `.env`, `terraform.tfvars`, `*.tfstate`, clés de service account → `.gitignore`.
- **Données brutes** hors de Git ; on fournit des instructions de téléchargement reproductibles et de
  petits échantillons autorisés.
- **Coût** : documenter dans le README tout ce qui est facturé à vide (Composer) et détruire après démo.

---

## 9. Sources de données

| Source | Dataset | Fréquence | Rôle | Licence |
|--------|---------|-----------|------|---------|
| HCP IPC mensuel | `I_I4166` | mensuel, base 100 = 2017 | **source principale** | ODbL |
| HCP IPC annuel  | `I_I3981` | annuel, base 100 = 2017 | **réconciliation** | ODbL |
| Publications HCP | notes mensuelles | mensuel | **validation / provenance** | — |

- Couverture : national + ~18 villes, 12 divisions (jusqu'à 43 groupes), depuis janvier 2017.
- **Ne pas** concaténer la série base 2017 avec l'ancienne série base 2006 (panier et méthodo différents).
- World Bank **retiré** de la v1 : déjà utilisé en cours, et non nécessaire à la question centrale.

---

## 10. Questions métier (marts / vues)

| ID | Question | Donnée |
|----|----------|--------|
| Q1 | Hausse cumulée du coût de la vie depuis 2017 ? | IPC national |
| Q2 | Quelles catégories ont le plus augmenté ? | IPC par division |
| Q3 | Quelles villes ont connu les plus fortes hausses ? | IPC par ville |
| Q4 | Évolution d'une ville vs moyenne nationale ? | IPC national + ville |
| Q5 | Équivalent pouvoir d'achat d'un salaire passé ? | IPC dans le temps |

Chaque mart porte la question en commentaire ou doc block. Les comparaisons sont des comparaisons
**d'évolution de prix** (pas de niveau absolu), et respectent la base d'indice.

---

## 11. Structure du dépôt (adaptée GCP)

```
finscope-maroc/
├── README.md
├── docs/
│   ├── architecture.md          ← ce document
│   ├── data-dictionary.md
│   └── data-sources.md
├── terraform/                   ← un root, déploie collect + transform
│   ├── variables.tf / outputs.tf / versions.tf
│   ├── collect.tf               ← bucket, dataset raw, Cloud Run, service account
│   └── transformation.tf        ← datasets dbt, orchestrateur, DAG
├── collect/                     ← PART 1 (ingestion Python → Cloud Run)
│   ├── main.py / extract.py / validate.py / load.py
│   ├── requirements.txt / .env.example
│   └── config/                  ← YAML bucket/dataset/table, lu par Terraform ET le code
├── orchestration/
│   └── dags/finscope_pipeline.py
├── transformation/
│   └── dbt/
│       ├── dbt_project.yml / profiles.yml.example
│       ├── models/{staging,intermediate,marts}/
│       ├── snapshots/
│       └── tests/
└── app/                         ← Streamlit (déployé sur Cloud Run)
    └── Home.py
```

---

## 12. Décisions ouvertes

- [ ] **Orchestrateur** : Cloud Composer (enseigné) vs Cloud Scheduler + Cloud Run (coût).
- [ ] **Application** : Streamlit complet vs version minimale pour la démo.
- [ ] **Durée** : plan en 10 semaines à confirmer / compresser selon l'échéance.

---

## 13. Feuille de route (résumé)

| Sem. | Objectif | Livrable |
|------|----------|----------|
| 1 | Discovery & profiling des XLSX HCP | dictionnaire de données réel + schéma BigQuery |
| 2 | Ingestion Python (download, SHA-256, standardisation) | script testé en local |
| 3 | Landing GCS + load BigQuery `raw` + idempotence | données brutes dans BigQuery |
| 4 | dbt : staging/curated + star schema + tests de base | warehouse analytique |
| 5 | dbt : snapshot SCD2 + marts Q1–Q5 + `source freshness` | marts testés |
| 6 | Ingestion en Cloud Run + DAG d'orchestration | pipeline orchestré |
| 7 | Terraform : tout le cloud en IaC | `terraform apply` reproductible |
| 8 | Streamlit sur Cloud Run | application fonctionnelle |
| 9 | CI (GitHub Actions), gestion d'erreurs, hardening | projet reproductible |
| 10 | Docs, diagramme, screenshots, README, `terraform destroy` | FinScope v1.0 portfolio |
