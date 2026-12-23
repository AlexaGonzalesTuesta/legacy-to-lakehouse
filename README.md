# Legacy to Lakehouse

[![CI](https://github.com/AlexaGonzalesTuesta/legacy-to-lakehouse/actions/workflows/ci.yml/badge.svg)](https://github.com/AlexaGonzalesTuesta/legacy-to-lakehouse/actions/workflows/ci.yml)

A PySpark pipeline that moves a legacy fund operations database into a Databricks lakehouse with nightly incremental loads, and proves, table by table and fund by fund, that the new copy can be trusted before the old system is switched off.

**[Open the cutover readiness board](https://alexagonzalestuesta.github.io/legacy-to-lakehouse/)**: rebuilt by GitHub Actions on every push from a full run of the pipeline.

![Cutover readiness board: blocked price table, fund valuation, nightly loads, pipeline layers](https://alexagonzalestuesta.github.io/legacy-to-lakehouse/demo.gif)

## Why this exists

Most on-prem to cloud migrations do not fail on the copy. They fail on trust. Nobody can show that the new tables hold exactly what the old ones did, so the legacy database keeps running next to the cloud platform, and the company pays for both. This project builds the pipeline a migration team runs every night, and the check a business owner needs before signing off:

1. **Extract** only rows that changed since the last night (watermark on `updated_at`).
2. **Bronze:** land raw rows with batch id, source file and load time.
3. **Silver:** type, validate, deduplicate, hash personal data, and `MERGE` into Delta tables, with soft deletes, a quarantine table for bad rows, and SCD Type 2 history.
4. **Gold:** value every fund, and flag positions valued on a stale price.
5. **Reconcile:** compare every legacy primary key and row hash with the lakehouse, and mark each table **Ready** or **Blocked** with the reason.

## What's different

- **It answers the cutover question.** The board shows missing, extra and changed rows per table, and why. In the demo, `prices` is blocked by 8 bad legacy rows (planted on purpose), and the board names the two rules they broke.
- **It shows when the old system is the wrong one.** The legacy report carries five bonds at zero and picks up three prices dated next year. That understates 5 of 8 funds by $60.9M. The board ties every dollar of the difference to a quarantined row.
- **A new business domain is a config file, not a rewrite.** The same extract, bronze, silver, quarantine and reconciliation code runs two databases: fund operations (`config/funds.yml`) and vehicle recalls (`config/tables.yml`, with real NHTSA data). Switch between them in the top bar.
- **Privacy built in.** Client name, email and phone are salted SHA-256 hashes from silver onward. Quarantined rows are hashed too.
- **Same code on Databricks and in CI.** The notebook runs on serverless compute with Delta `MERGE INTO`; GitHub Actions runs the same pipeline on local Spark with Parquet.

## 2-minute tour

1. Open the [board](https://alexagonzalestuesta.github.io/legacy-to-lakehouse/). Four of five tables are ready for cutover.
2. The blocked **prices** row opens on its own. Eight legacy rows were quarantined: 5 with a zero price, 3 dated next year. The panel gives example keys and the query to see them.
3. Open **Fund valuation** in the left menu. Each fund is valued by the legacy report and by the lakehouse. **Price exceptions** lists the 8 rows behind the $60.9M gap.
4. Open **Nightly loads**. Each night processes about 620 rows instead of 18,227.
5. Open **Pipeline** to see row counts in every layer and the credit rating history kept by SCD Type 2.
6. Click **Vehicle recalls** in the top bar to see the same pipeline on a different business.

## Results

From the runs the board shows (`python -m lakehouse --days 7`):

| Measure | Fund operations | Vehicle recalls |
|---|---|---|
| Tables ready for cutover | 4 of 5 (`prices` blocked by 8 planted rows) | 4 of 5 (`repair_orders` blocked by 8 planted rows) |
| Legacy rows matched in the lakehouse | 18,198 of 18,206 | 19,797 of 19,805 |
| Rows processed per nightly load | 619 on average, 96.6% fewer than a full reload | 216 on average, 98.9% fewer |
| Business finding | Legacy report understates 5 of 8 funds by $60.9M | 3,429 of 9,311 recall repairs done |
| PII columns hashed before silver | 3 of 3 | 3 of 3 |

The missing rows are exactly the quarantined ones. 13 tests pass, including an end-to-end migration of each database. Load times are on the board. At this size a nightly load is not faster than a full reload, because Spark's fixed work per table outweighs the rows saved, so rows processed is the number to trust.

## How it works

```
legacy SQLite database ──nightly──► landing zone (CSV + manifest + key/hash snapshot)
        (on-prem)                            │
                                             ▼
                          bronze ──► silver (MERGE, quarantine, PII hash, SCD2) ──► gold
                                             │
                               reconciliation vs. legacy snapshot ──► cutover board
```

| Path | What it does |
|---|---|
| `config/funds.yml`, `config/tables.yml` | Data contract per table: primary key, watermark, PII, SCD2 columns, quality rules |
| `legacy/` | The on-prem side: database builder, nightly change simulator, watermark extractor |
| `lakehouse/transforms.py` | Pure PySpark transformations: typing, expectations, dedupe, PII hashing, SCD2, row hash |
| `lakehouse/pipeline.py` | Bronze, silver and reconciliation for one batch |
| `lakehouse/gold.py`, `lakehouse/datasets.py` | The business tables of each dataset, and what the board reports from them |
| `lakehouse/store.py` | Delta (MERGE INTO) and Parquet storage with the same interface |
| `notebooks/run_on_databricks.py` | Runs everything on Databricks into Unity Catalog Delta tables |
| `site/` | The cutover readiness board |
| `docs/` | Databricks setup, cutover runbook, design decisions |

## Run it

**On Databricks (recommended):** follow [docs/databricks-setup.md](docs/databricks-setup.md). Clone the repo as a Git folder, open `notebooks/run_on_databricks`, and click **Run all**.

**Locally:** needs Python 3.10+ and Java 17. On Windows, local Spark also needs Hadoop's `winutils.exe`, so Databricks or WSL is easier.

```
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest -q
python -m lakehouse --days 7
python -m http.server -d site 8000
```

Then open http://localhost:8000.

## Limitations and next steps

- **Watermarks miss silent updates.** A legacy row changed without touching `updated_at` is never extracted. Production would read the database's change data capture (CDC) log.
- **The legacy database is SQLite.** It stands in for SQL Server or Oracle. The extractor would use a JDBC or ODBC connection in practice.
- **Gold is rebuilt each night.** Fine at this size; at scale it would update incrementally from the Delta change data feed.
- **Local runs use Parquet, not Delta.** The MERGE semantics are the same and tested, but Delta features (time travel, `DESCRIBE HISTORY`) only exist in the Databricks run.
- **Timing is from a small dataset.** Rows processed is the reliable cost signal here; the seconds are dominated by Spark's fixed work per table.
- **Synthetic data.** Larkspur Funds is fictional and all of its data is generated. In the recall dataset, recalls and complaints are real NHTSA records; dealers, owners and repair orders are generated. The 8 bad rows in each were planted to prove the checks work, so the $60.9M shows the method, not a real loss.
- **Pricing is simplified.** A stale price is flagged and used. A real fund would send it to a fair-value process, and would also handle accrued interest, currencies and corporate actions.

## Why I built this

During my IT Business Analyst internship at Abbott, I built a Power BI dashboard on Azure Synapse query logs so the team could decide which BI views to migrate to Databricks. That work showed me that the hardest part of a migration is not moving the data. It is proving the new copy is complete and right, so people trust it enough to turn the old system off. I built this to practice the data engineering side of that problem in PySpark on Databricks, first with real recall and complaint data from the automotive industry. I then added fund operations to learn how an asset manager's data fits together, and to test whether the pipeline could take on a new business without being rewritten.

## How I built it

I designed the checks and the data contracts, and used an AI coding assistant to write and test the code faster. I started from the checklist a migration team works through, then wrote one data contract per table in YAML so every rule is in one reviewable place. I kept every PySpark transformation a pure function so it could be tested on its own, and put storage behind one interface, so the same pipeline runs on Delta in Databricks and on Parquet in GitHub Actions. I planted known bad rows in each legacy database to prove the quarantine and reconciliation catch them, and I report load times honestly, including where Spark overhead hides the savings at small scale.
