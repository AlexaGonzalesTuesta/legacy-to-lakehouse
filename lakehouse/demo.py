"""Run the whole migration for one dataset: build the legacy database, do the initial full load, then N
nightly incremental loads, then a full reload for comparison. Writes site/data/<dataset>.json for the board."""
from __future__ import annotations

import shutil
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from pyspark.sql import SparkSession
from pyspark.sql import functions as F

from legacy.extract import extract_batch
from .datasets import DATASETS
from .pipeline import ROOT, Pipeline, load_contracts, save_json
from .store import ParquetStore, Store


def local_spark(app: str = "legacy-to-lakehouse") -> SparkSession:
    return (SparkSession.builder.master("local[2]").appName(app)
            .config("spark.ui.enabled", "false")
            .config("spark.sql.shuffle.partitions", "4")
            .config("spark.sql.session.timeZone", "UTC")
            .config("spark.ui.showConsoleProgress", "false")
            .getOrCreate())


def _rows(df) -> List[Dict[str, Any]]:
    return [r.asDict() for r in df.collect()]


def run_demo(work: Path, days: int = 7, spark: Optional[SparkSession] = None, store: Optional[Store] = None,
             landing: Optional[str] = None, full_store: Optional[Store] = None, full_landing: Optional[str] = None,
             out: Optional[Path] = None, log=print, dataset: str = "funds") -> Dict[str, Any]:
    ds = DATASETS[dataset]
    spark = spark or local_spark()
    if (work / "legacy").exists():
        shutil.rmtree(work / "legacy")
    landing = landing or str(work / "landing")
    for p in (landing, full_landing or str(work / "landing_full")):
        if not p.startswith("/Volumes") and Path(p).exists():
            shutil.rmtree(p)
    store = store or ParquetStore(spark, str(work / "lakehouse"))
    store.reset()
    cfg = load_contracts(ds.contracts)
    db = work / "legacy" / f"{dataset}.db"
    state = work / "legacy" / "extract_state.json"

    counts = ds.build(db)
    log(f"Legacy database built: {counts}")
    pipe = Pipeline(spark, store, landing, cfg, ds.gold)
    batches, simulated = [], []
    for day in range(0, days + 1):
        if day:
            simulated.append({"day": day, **ds.simulate(db, day)})
        manifest = extract_batch(db, Path(landing), cfg["tables"], day, state, full=(day == 0))
        res = pipe.run_batch(day, manifest)
        res["extracted"] = manifest["tables"]
        batches.append(res)
        ready = sum(r["status"] == "ready" for r in res["reconciliation"])
        log(f"Batch {day} ({res['mode']}): {res['rows_processed']:,} rows loaded in {res['load_seconds']}s, "
            f"{ready} of {len(res['reconciliation'])} tables match the legacy system")

    # Full reload of the same final legacy state, for the cost comparison.
    full_landing = full_landing or str(work / "landing_full")
    full_store = full_store or ParquetStore(spark, str(work / "lakehouse_full"))
    full_store.reset()
    manifest = extract_batch(db, Path(full_landing), cfg["tables"], 0, work / "legacy" / "full_state.json", full=True)
    full = Pipeline(spark, full_store, full_landing, cfg, ds.gold).run_batch(0, manifest, reconcile=False)
    full_seconds = full["load_seconds"]
    log(f"Full reload for comparison: {full['rows_processed']:,} rows in {full_seconds}s")

    snapshot = summarize(spark, store, cfg, batches, simulated, full, full_seconds, counts, ds, db)
    if out:
        save_json(snapshot, out)
        log(f"Wrote {out}")
    return snapshot


def summarize(spark, store: Store, cfg, batches, simulated, full, full_seconds, counts, ds, db) -> Dict[str, Any]:
    last = batches[-1]
    incr = [b for b in batches if b["mode"] == "incremental"]
    avg_incr_rows = round(sum(b["rows_processed"] for b in incr) / len(incr)) if incr else 0
    avg_incr_secs = round(sum(b["load_seconds"] for b in incr) / len(incr), 2) if incr else 0
    avg_recon_secs = round(sum(b["reconcile_seconds"] for b in incr) / len(incr), 2) if incr else 0
    s = lambda t: store.read("silver", t)  # noqa: E731
    hist_table, hist_key = ds.history
    hist = s(f"{hist_table}_history")
    history = _rows(hist.join(hist.groupBy(hist_key).count().filter("count > 1").select(hist_key), hist_key)
                    .orderBy(hist_key, "valid_from"))
    business = ds.report(store, db)
    pii_cols = sum(len(c.get("pii", [])) for c in cfg["tables"].values())
    layers = {layer: {} for layer in ("bronze", "silver", "gold")}
    for t in cfg["tables"]:
        layers["bronze"][t] = store.read("bronze", t).count()
        layers["silver"][t] = s(t).count()
    layers["silver"][f"{hist_table}_history"] = hist.count()
    layers["silver"]["quarantine"] = s("quarantine").count() if store.exists("silver", "quarantine") else 0
    for t in last["gold"]:
        layers["gold"][t] = last["gold"][t]
    return {
        "dataset": ds.id,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "spark_version": spark.version,
        "legacy_counts": counts, "planted_problems": ds.planted,
        "summary": {
            "tables": len(last["reconciliation"]),
            "tables_ready": sum(r["status"] == "ready" for r in last["reconciliation"]),
            "rows_matched": sum(r["matched_rows"] for r in last["reconciliation"]),
            "rows_legacy": sum(r["legacy_rows"] for r in last["reconciliation"]),
            "nightly_rows_avg": avg_incr_rows, "nightly_load_seconds_avg": avg_incr_secs,
            "nightly_reconcile_seconds_avg": avg_recon_secs,
            "full_reload_rows": full["rows_processed"], "full_reload_seconds": full_seconds,
            "rows_saved_pct": round(100 * (1 - avg_incr_rows / full["rows_processed"]), 1) if full["rows_processed"] else 0,
            "pii_columns_hashed": pii_cols, "nights": len(incr),
            **business["summary"],
        },
        "reconciliation": last["reconciliation"],
        "batches": [{k: b[k] for k in ("batch_id", "mode", "rows_processed", "load_seconds", "reconcile_seconds", "tables",
                                        "extracted")} for b in batches],
        "simulated_changes": simulated,
        "layers": layers,
        "gold": business["gold"],
        "history": history[:12],
        "contracts": {t: {"primary_key": c["primary_key"], "watermark": c["watermark"], "pii": c.get("pii", []),
                          "scd2": c.get("scd2", []), "expectations": [e["name"] for e in c.get("expectations", [])],
                          "source": c.get("source", "")} for t, c in cfg["tables"].items()},
    }
