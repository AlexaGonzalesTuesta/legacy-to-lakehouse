# Design decisions

**Watermark extracts instead of full copies.** Each table names a column that changes whenever a row
changes (`updated_at`). The extractor ships only rows newer than the last successful extract. Nightly
loads processed about 1% to 3% of the rows a full reload does. Trade-off: a row updated without touching
`updated_at` is missed. A production system would use database change data capture (CDC) instead.

**Bronze keeps raw text.** Landed files are stored exactly as received, plus batch id, file path and load
time, so any silver result can be rebuilt and audited. Bronze holds raw PII, so access is restricted.

**Silver uses MERGE.** On Databricks each night is one `MERGE INTO` per table: update changed rows,
insert new ones, and delete rows the legacy system soft-deleted (`is_deleted`). Locally the same
semantics run on Parquet so tests do not need a Databricks workspace.

**Bad rows are quarantined, not dropped.** Every contract has quality rules. A failing row goes to
`silver.quarantine` with the rule it broke, and reconciliation reports it as missing. Silently dropping
it would make the migration look complete when it is not.

**PII is hashed with a salt.** Client and owner names, emails and phones become salted SHA-256 hashes in silver. Equal
values still match for joins and deduplication, but cannot be read. The salt comes from an environment
secret in production.

**Ratings and regions are SCD Type 2.** When a bond's credit rating (or a dealer's region) changes, the old
row is closed and a new one opened, so a past report still shows the rating that applied at the time.

**Stale prices are flagged, not hidden.** When a price is quarantined, gold values the position at the newest
valid price and marks it stale. The alternative, dropping the position, would understate the fund.

**The domain lives in config and gold.** Extract, bronze, silver, quarantine and reconciliation read the
contract file. Adding fund operations took a contract, a source and three gold tables.

**Reconciliation compares keys and hashes.** The legacy side writes every live primary key with a SHA-256
of its business columns. Spark computes the same hash from silver, and a full outer join finds missing,
extra and changed rows. PII and the watermark are excluded from the hash, because silver changes PII on
purpose.

**Gold is rebuilt each night.** At this size a full rebuild is simple and cheap. At scale, gold would be
updated incrementally from the silver change feed.
