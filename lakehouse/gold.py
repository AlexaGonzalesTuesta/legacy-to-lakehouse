"""Gold tables per business domain. Everything before gold is the same code for every dataset."""
from __future__ import annotations

from typing import Dict

from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F

from .store import Store


def recalls(store: Store) -> Dict[str, DataFrame]:
    s = lambda t: store.read("silver", t)  # noqa: E731
    recall = s("recalls").select("campaign_number", "make", "model", "model_year", "component_group", "park_it")
    owners = s("vehicle_owners").select("vin", "make", "model", "model_year", "preferred_dealer")
    dealers = s("dealers").select("dealer_code", "dealer_name", "city", "state", "region", "status")
    orders = s("repair_orders").filter("status = 'completed'").select("vin", "campaign_number").distinct() \
        .withColumn("repaired", F.lit(True))

    # Every owner vehicle covered by a recall, and whether the repair is done.
    exposure = (owners.join(F.broadcast(recall), on=["make", "model", "model_year"])
                .join(orders, on=["vin", "campaign_number"], how="left")
                .withColumn("repaired", F.coalesce("repaired", F.lit(False))))
    by_campaign = (exposure.groupBy("campaign_number", "component_group", "park_it")
                   .agg(F.countDistinct("vin").alias("vehicles_affected"),
                        F.sum(F.col("repaired").cast("int")).alias("vehicles_repaired"),
                        F.concat_ws(", ", F.array_sort(F.collect_set(F.concat_ws(" ", "make", "model")))).alias("vehicles"))
                   .withColumn("completion_rate", F.round(F.col("vehicles_repaired") / F.col("vehicles_affected"), 4)))
    by_dealer = (exposure.groupBy(F.col("preferred_dealer").alias("dealer_code"))
                 .agg(F.count("*").alias("open_recall_repairs_needed"),
                      F.sum(F.col("repaired").cast("int")).alias("repairs_completed"))
                 .join(F.broadcast(dealers), on="dealer_code", how="left")
                 .withColumn("completion_rate", F.round(F.col("repairs_completed") / F.col("open_recall_repairs_needed"), 4)))
    trend = (s("complaints").withColumn("month", F.date_format("filed_date", "yyyy-MM"))
             .groupBy("make", "model", "component_group", "month")
             .agg(F.count("*").alias("complaints"), F.sum(F.col("crash").cast("int")).alias("crashes"),
                  F.sum("injuries").alias("injuries")))
    return {"recall_completion_by_campaign": by_campaign, "recall_completion_by_dealer": by_dealer,
            "complaint_trend_monthly": trend}


def funds(store: Store) -> Dict[str, DataFrame]:
    s = lambda t: store.read("silver", t)  # noqa: E731
    # Newest valid price per security. A price older than the valuation date is flagged as stale, never hidden.
    newest = Window.partitionBy("security_id").orderBy(F.col("price_date").desc())
    price = (s("prices").withColumn("_rn", F.row_number().over(newest)).filter("_rn = 1")
             .select("security_id", "price", "price_date"))
    valuation_date = s("prices").agg(F.max("price_date").alias("valuation_date"))
    valued = (s("positions").select("fund_code", "security_id", "quantity")
              .join(s("securities").select("security_id", "issuer_name", "asset_class"), "security_id")
              .join(price, "security_id", "left").crossJoin(F.broadcast(valuation_date))
              .withColumn("market_value", F.col("quantity") * F.col("price"))
              .withColumn("is_stale", F.col("price_date").isNull() | (F.col("price_date") < F.col("valuation_date"))))
    by_fund = (valued.groupBy("fund_code", "valuation_date")
               .agg(F.count("*").alias("positions"), F.sum("market_value").cast("double").alias("market_value"),
                    F.sum(F.col("is_stale").cast("int")).alias("stale_positions")))
    exposure = (valued.groupBy("fund_code", "asset_class")
                .agg(F.sum("market_value").cast("double").alias("market_value")))
    stale = (valued.filter("is_stale").select(
        "security_id", "issuer_name", "asset_class", "fund_code", "price", "price_date", "valuation_date",
        F.col("market_value").cast("double").alias("market_value")))
    return {"fund_valuation": by_fund, "asset_class_exposure": exposure, "stale_price_positions": stale}
