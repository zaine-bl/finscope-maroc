# FinScope Maroc

Plateforme d'intelligence économique sur le **coût de la vie au Maroc**, construite sur les données
officielles du HCP (Indice des Prix à la Consommation, base 100 = 2017).

> **Question centrale :** comment le coût de la vie a-t-il évolué au Maroc, et quelles villes et
> catégories de consommation ont connu les plus fortes hausses de prix ?

Chaque chiffre affiché est rattaché à une **source identifiable**, une **période de référence** et un
**calcul reproductible**.

## Stack

Cloud Run (ingestion) → Cloud Storage (landing) → BigQuery (raw → staging → marts) → dbt
(star schema + snapshot SCD2) → Cloud Composer / Scheduler (orchestration) → Streamlit (app),
le tout provisionné par **Terraform**.

## Structure du dépôt

```
docs/            architecture, dictionnaire de données, sources
terraform/       infrastructure as code
collect/         ingestion Python (HCP XLSX → BigQuery raw)
transformation/  dbt (staging, marts, snapshots, tests)
orchestration/   DAG (collect → transform)
app/             Streamlit
```

## Données

- **Source principale :** HCP — IPC mensuel `I_I4166` (base 100 : 2017, licence ODbL).
- **Réconciliation :** HCP — IPC annuel `I_I3981`.
- Les fichiers bruts **ne sont pas versionnés** (voir `.gitignore`) ; instructions de téléchargement
  dans `docs/data-sources.md`.

## Avancement

- [x] Semaine 1 — Discovery & profiling (`docs/data-dictionary.md`)
- [ ] Semaine 2 — Ingestion Python
- [ ] Semaine 3 — Landing GCS + BigQuery raw
- [ ] Semaine 4-5 — dbt (star schema, SCD2, marts, tests)
- [ ] Semaine 6 — Orchestration
- [ ] Semaine 7 — Terraform
- [ ] Semaine 8 — Application Streamlit
- [ ] Semaine 9-10 — CI, docs, démo
