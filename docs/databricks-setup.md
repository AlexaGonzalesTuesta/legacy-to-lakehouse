# Run it on Databricks (Free Edition works)

About 15 minutes, most of it waiting for the run.

## 1. Clone the repo into your workspace

1. In Databricks, click **Workspace** in the left sidebar, then **Home**.
2. Click **Create > Git folder**.
3. Paste `https://github.com/AlexaGonzalesTuesta/legacy-to-lakehouse` as the Git repository URL and click **Create Git folder**.

## 2. Run the pipeline

1. Open the folder **legacy-to-lakehouse > notebooks > run_on_databricks**.
2. At the top right, connect to **Serverless**.
3. Click **Run all**. The defaults are the `funds` dataset, catalog `workspace` and 7 nightly loads. To run the vehicle recall dataset, change the **Dataset** box at the top and click **Run all** again.

The notebook builds the legacy database on the driver, lands each nightly extract in the volume
`workspace.l2l.landing`, and runs bronze, silver and gold into Delta tables. Silver tables are
updated with `MERGE INTO`.

## 3. Look at what it built

- **Catalog > workspace > funds_silver > prices > History** shows one MERGE per night.
- **Catalog > workspace > funds_silver > quarantine** shows the 8 bad price rows and the rule each one broke.
- **Catalog > workspace > funds_silver > client_accounts > Sample data** shows the hashed PII columns.
- **Catalog > workspace > funds_gold > fund_valuation** is the business table.
- The last cells of the notebook show the cutover readiness table and each fund valued by both systems.

To run again from scratch, click **Run all** again. The notebook drops and recreates that dataset's schemas (`funds_*` or `l2l_*`).
