# Databricks notebook source
# MAGIC %md
# MAGIC # Legacy to Lakehouse: run the migration on Databricks
# MAGIC
# MAGIC Builds a legacy database, lands an initial full extract and the nightly incremental extracts in a
# MAGIC Unity Catalog volume, and runs the PySpark pipeline into Delta tables. Pick the dataset at the top:
# MAGIC `funds` (fund operations, schemas `funds_*`) or `recalls` (vehicle recalls, schemas `l2l_*`).
# MAGIC
# MAGIC - `*_bronze` raw landed rows (restricted: contains raw PII)
# MAGIC - `*_silver` typed, validated, merged with `MERGE INTO`, PII hashed, plus `quarantine` and SCD Type 2 history
# MAGIC - `*_gold` business tables: fund valuation and stale prices, or recall completion and complaint trends
# MAGIC
# MAGIC Run it with **Run all**. It takes about 5 to 10 minutes on Free Edition serverless compute.

# COMMAND ----------

# MAGIC %pip install -q "PyYAML>=6.0,<7"

# COMMAND ----------

dbutils.widgets.dropdown("dataset", "funds", ["funds", "recalls"], "Dataset")
dbutils.widgets.text("catalog", "workspace", "Catalog")
dbutils.widgets.text("nights", "7", "Nightly loads to simulate")
dataset = dbutils.widgets.get("dataset")
catalog = dbutils.widgets.get("catalog")
nights = int(dbutils.widgets.get("nights"))

# COMMAND ----------

import os
import sys
from pathlib import Path

repo_root = os.path.abspath(os.path.join(os.getcwd(), ".."))
if repo_root not in sys.path:
    sys.path.insert(0, repo_root)

from lakehouse.datasets import DATASETS  # noqa: E402
from lakehouse.demo import run_demo  # noqa: E402
from lakehouse.store import DeltaStore  # noqa: E402

spark.sql(f"CREATE SCHEMA IF NOT EXISTS {catalog}.l2l COMMENT 'Landing zone for Legacy to Lakehouse'")
spark.sql(f"CREATE VOLUME IF NOT EXISTS {catalog}.l2l.landing COMMENT 'Nightly extracts from the legacy database'")
landing = f"/Volumes/{catalog}/l2l/landing/{dataset}_nightly"
full_landing = f"/Volumes/{catalog}/l2l/landing/{dataset}_full_reload"
for path in (landing, full_landing):
    dbutils.fs.rm(path, True)

# COMMAND ----------

prefix = DATASETS[dataset].schema_prefix
store = DeltaStore(spark, catalog, prefix)
full_store = DeltaStore(spark, catalog, f"{prefix}_full")
run = run_demo(Path("/tmp/l2l") / dataset, dataset=dataset, days=nights, spark=spark, store=store, landing=landing,
               full_store=full_store, full_landing=full_landing, out=Path("/tmp/l2l") / f"{dataset}.json")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Cutover readiness

# COMMAND ----------

display(spark.createDataFrame([
    (r["table"], r["legacy_rows"], r["lakehouse_rows"], r["missing"], r["extra"], r["changed"], r["status"])
    for r in run["reconciliation"]],
    "table string, legacy_rows long, lakehouse_rows long, missing long, extra long, changed long, status string"))

# COMMAND ----------

# Why the blocked table is blocked: every quarantined row and the rule it broke
display(spark.sql(f"""
  SELECT table_name, failed_rules, primary_key, batch_id
  FROM {catalog}.{prefix}_silver.quarantine ORDER BY table_name, failed_rules, primary_key"""))

# COMMAND ----------

# The business question each dataset answers
if dataset == "funds":
    # Fund values on the new platform next to the legacy report
    display(spark.createDataFrame(
        [(f["fund_code"], f["fund_name"], float(f["legacy_value"]), float(f["market_value"]), float(f["difference"]))
         for f in run["gold"]["funds"]],
        "fund_code string, fund_name string, legacy_value double, lakehouse_value double, difference double"))
else:
    display(spark.sql(f"""
      SELECT campaign_number, component_group, vehicles_affected, vehicles_repaired, completion_rate
      FROM {catalog}.{prefix}_gold.recall_completion_by_campaign
      WHERE vehicles_affected >= 20 ORDER BY completion_rate LIMIT 10"""))

# COMMAND ----------

# Every change Delta recorded on the blocked silver table (one MERGE per night)
display(spark.sql(f"DESCRIBE HISTORY {catalog}.{prefix}_silver.{'prices' if dataset == 'funds' else 'repair_orders'}"))
