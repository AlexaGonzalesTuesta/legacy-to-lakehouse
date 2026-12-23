"""The two legacy databases this pipeline migrates. A dataset is a contract file, a source and its gold tables."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Tuple

from pyspark.sql import functions as F

from legacy import build_legacy, funds as fund_source, simulate
from . import gold
from .pipeline import ROOT
from .store import Store


@dataclass(frozen=True)
class Dataset:
    id: str
    contracts: Path
    build: Callable[[Path], Dict[str, int]]
    simulate: Callable[[Path, int], Dict[str, int]]
    gold: Callable[[Store], Dict[str, Any]]
    report: Callable[[Store, Path], Dict[str, Any]]  # what the board shows from gold
    history: Tuple[str, str]                         # SCD Type 2 table and its key
    planted: Dict[str, int]
    schema_prefix: str                               # Unity Catalog schemas: <prefix>_bronze, _silver, _gold


def _rows(df):
    return [r.asDict() for r in df.collect()]


def report_recalls(store: Store, _db: Path) -> Dict[str, Any]:
    g = lambda t: store.read("gold", t)  # noqa: E731
    campaigns = _rows(g("recall_completion_by_campaign").filter("vehicles_affected >= 20")
                      .orderBy("completion_rate", F.desc("vehicles_affected")).limit(12))
    text = {r["campaign_number"]: r for r in _rows(store.read("silver", "recalls").groupBy("campaign_number").agg(
        F.first("summary").alias("summary"), F.first("report_received_date").alias("reported")))}
    for c in campaigns:
        info = text.get(c["campaign_number"], {})
        c["summary"] = (info.get("summary") or "")[:240]
        c["reported"] = str(info.get("reported") or "")
    totals = g("recall_completion_by_campaign").agg(F.sum("vehicles_affected").alias("a"),
                                                   F.sum("vehicles_repaired").alias("r")).collect()[0]
    return {"summary": {"recall_vehicles": int(totals["a"] or 0), "recall_repairs_done": int(totals["r"] or 0)},
            "gold": {"lowest_completion_campaigns": campaigns,
                     "lowest_completion_dealers": _rows(g("recall_completion_by_dealer").orderBy("completion_rate").limit(10))}}


def report_funds(store: Store, db: Path) -> Dict[str, Any]:
    """Tie each fund's value on the new platform to the legacy report, and explain every difference."""
    g = lambda t: store.read("gold", t)  # noqa: E731
    legacy = fund_source.legacy_fund_values(db)
    funds = []
    for r in _rows(g("fund_valuation")):
        old = legacy.get(r["fund_code"], 0.0)
        funds.append({**r, "fund_name": fund_source.FUNDS[r["fund_code"]], "legacy_value": round(old, 2),
                      "market_value": round(r["market_value"], 2), "difference": round(r["market_value"] - old, 2)})
    funds.sort(key=lambda f: -abs(f["difference"]))
    bad = store.read("silver", "quarantine").filter("table_name = 'prices'").select(
        F.split("primary_key", r"\|").getItem(0).alias("security_id"),
        F.split("primary_key", r"\|").getItem(1).alias("bad_price_date"),
        F.get_json_object("row_json", "$.price").alias("bad_price"), "failed_rules")
    silver_price = store.read("silver", "prices").groupBy("security_id").agg(
        F.max_by("price", "price_date").alias("used_price"), F.max("price_date").alias("used_price_date"))
    held = store.read("silver", "positions").groupBy("security_id").agg(
        F.concat_ws(", ", F.array_sort(F.collect_set("fund_code"))).alias("funds"), F.sum("quantity").alias("quantity"))
    exceptions = _rows(bad.join(silver_price, "security_id").join(held, "security_id", "left")
                       .join(store.read("silver", "securities").select("security_id", "issuer_name", "asset_class"), "security_id")
                       .withColumn("value_difference", F.round(F.col("quantity") * (F.col("used_price") - F.col("bad_price")
                                                               .cast("decimal(18,4)")), 2).cast("double"))
                       .orderBy(F.desc_nulls_last("value_difference")))
    off = [f for f in funds if abs(f["difference"]) >= 1]
    return {"summary": {"funds": len(funds), "funds_misvalued": len(off),
                        "value_misstated": round(sum(abs(f["difference"]) for f in off), 2),
                        "total_market_value": round(sum(f["market_value"] for f in funds), 2)},
            "gold": {"funds": funds, "price_exceptions": exceptions}}


DATASETS = {
    "funds": Dataset("funds", ROOT / "config" / "funds.yml", fund_source.build, fund_source.simulate_day, gold.funds,
                     report_funds, ("securities", "security_id"), fund_source.PLANTED, "funds"),
    "recalls": Dataset("recalls", ROOT / "config" / "tables.yml", build_legacy.build, simulate.simulate_day, gold.recalls,
                       report_recalls, ("dealers", "dealer_code"), build_legacy.PLANTED, "l2l"),
}
