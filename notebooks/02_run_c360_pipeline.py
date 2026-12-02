# Databricks notebook source
# MAGIC %md
# MAGIC # 02 · Customer 360 pipeline (Lakeflow Spark Declarative Pipelines)
# MAGIC
# MAGIC The c360 medallion pipeline from `dbdemos lakehouse-retail-c360`, with its sources moved to the Azure estate:
# MAGIC
# MAGIC | Layer | Table | Source |
# MAGIC |---|---|---|
# MAGIC | Bronze | `churn_users_bronze` | CRM JSON: ADLS → **Azure push** → UC Volume → Auto Loader |
# MAGIC | Bronze | `churn_app_events` | App events CSV: ADLS → **Azure push** → UC Volume → Auto Loader |
# MAGIC | Bronze | `churn_orders_bronze` | ERP orders: **Azure SQL** (Federation snapshot `orders_raw`) |
# MAGIC | Silver | `churn_users`, `churn_orders` | cleaned, anonymized, expectations drop bad rows |
# MAGIC | Gold | `churn_features` | one row per customer: CRM + ERP + app activity |
# MAGIC
# MAGIC This notebook creates the pipeline (first run), or updates it, and runs it. The SQL lives in `../pipeline/transformations/`.

# COMMAND ----------

dbutils.widgets.dropdown("full_refresh", "false", ["false", "true"], "Full refresh")

# COMMAND ----------

import time, os
from databricks.sdk import WorkspaceClient

CATALOG, SCHEMA = "workspace", "c360_azure"
LANDING = f"/Volumes/{CATALOG}/{SCHEMA}/landing"
ORDERS_SOURCE = f"{CATALOG}.{SCHEMA}.orders_raw"
PIPELINE_NAME = "c360 - Azure coexistence"

w = WorkspaceClient()
nb_path = dbutils.notebook.entry_point.getDbutils().notebook().getContext().notebookPath().get()
repo_root = "/Workspace" + nb_path.rsplit("/notebooks/", 1)[0] if not nb_path.startswith("/Workspace") else nb_path.rsplit("/notebooks/", 1)[0]
sql_dir = f"{repo_root}/pipeline/transformations"
print("Pipeline SQL folder:", sql_dir)

# COMMAND ----------

# MAGIC %md ### 1 · Make sure the ERP orders are available (`orders_raw`)
# MAGIC Normally notebook 01 created it from Azure SQL through Federation. If Federation was blocked, use the extract
# MAGIC that `push_to_databricks.py --with-orders` uploaded.

# COMMAND ----------

if spark.catalog.tableExists(ORDERS_SOURCE):
    print(f"✅ {ORDERS_SOURCE} exists (from Federation, notebook 01)")
else:
    extract = f"{LANDING}/orders_extract/"
    try:
        dbutils.fs.ls(extract)
    except Exception:
        raise Exception("No orders yet: run notebook 01 (Federation) or `push_to_databricks.py --with-orders` first.")
    spark.sql(f"""CREATE OR REPLACE TABLE {ORDERS_SOURCE}
                  COMMENT 'Azure SQL dbo.orders extract pushed by Azure (Federation fallback)'
                  AS SELECT * FROM read_files('{extract}', format => 'csv', header => true)""")
    print(f"✅ {ORDERS_SOURCE} created from the pushed extract")
display(spark.sql(f"SELECT COUNT(*) AS orders FROM {ORDERS_SOURCE}"))

# COMMAND ----------

# MAGIC %md ### 2 · Create or update the pipeline, then run it

# COMMAND ----------

files = sorted(f for f in os.listdir(sql_dir) if f.endswith(".sql"))
spec = {
    "name": PIPELINE_NAME,
    "catalog": CATALOG,
    "schema": SCHEMA,
    "serverless": True,
    "development": True,
    "continuous": False,
    "channel": "CURRENT",
    "root_path": f"{repo_root}/pipeline",
    "libraries": [{"file": {"path": f"{sql_dir}/{f}"}} for f in files],
    "configuration": {"c360.landing": LANDING, "c360.orders_source": ORDERS_SOURCE},
}

existing = [p for p in w.pipelines.list_pipelines(filter=f"name LIKE '{PIPELINE_NAME}'") if p.name == PIPELINE_NAME]
if existing:
    pipeline_id = existing[0].pipeline_id
    w.api_client.do("PUT", f"/api/2.0/pipelines/{pipeline_id}", body={**spec, "id": pipeline_id})
    print("Updated pipeline", pipeline_id)
else:
    pipeline_id = w.api_client.do("POST", "/api/2.0/pipelines", body=spec)["pipeline_id"]
    print("Created pipeline", pipeline_id)

host = w.config.host.rstrip("/")
displayHTML(f'<a href="{host}/pipelines/{pipeline_id}" target="_blank">👉 Open the pipeline graph</a>')

# COMMAND ----------

full_refresh = dbutils.widgets.get("full_refresh") == "true"
update_id = w.api_client.do("POST", f"/api/2.0/pipelines/{pipeline_id}/updates",
                            body={"full_refresh": full_refresh})["update_id"]
print(f"Started update {update_id} (full_refresh={full_refresh}). Watch the graph while it runs…")
t0 = time.time()
while True:
    st = w.api_client.do("GET", f"/api/2.0/pipelines/{pipeline_id}/updates/{update_id}")["update"]["state"]
    if st in ("COMPLETED", "FAILED", "CANCELED"):
        break
    time.sleep(10)
print(f"Update {st} in {time.time() - t0:.0f}s")
assert st == "COMPLETED", f"Pipeline update {st}. Open the pipeline graph for details."

# COMMAND ----------

# MAGIC %md ### 3 · What landed + data quality

# COMMAND ----------

tables = ["churn_users_bronze", "churn_app_events", "churn_orders_bronze", "churn_users", "churn_orders", "churn_features"]
display(spark.sql(" UNION ALL ".join(
    f"SELECT '{t}' AS table, COUNT(*) AS rows FROM {CATALOG}.{SCHEMA}.{t}" for t in tables)))

# COMMAND ----------

# Expectations: rows that passed or failed each data-quality rule in the latest update
dq = spark.sql(f"""
  SELECT origin.flow_name AS flow, e.name AS expectation, SUM(e.passed_records) AS passed, SUM(e.failed_records) AS failed
  FROM event_log('{pipeline_id}'),
       LATERAL explode(from_json(details:flow_progress.data_quality.expectations,
                       'array<struct<name:string,dataset:string,passed_records:long,failed_records:long>>')) AS t(e)
  WHERE event_type = 'flow_progress' AND origin.update_id = '{update_id}'
    AND details:flow_progress.data_quality.expectations IS NOT NULL
  GROUP BY ALL ORDER BY flow""")
display(dq)

# COMMAND ----------

# MAGIC %md
# MAGIC **Incremental demo (optional):** in Cloud Shell run `python3 push_to_databricks.py --batch 2`, then re-run this notebook.
# MAGIC Auto Loader picks up **only the new files**, and the bronze row counts grow.
# MAGIC
# MAGIC Next: notebook **03**, churn model + AI retention offers.
