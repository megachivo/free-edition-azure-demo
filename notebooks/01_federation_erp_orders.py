# Databricks notebook source
# MAGIC %md
# MAGIC # 01 · Pattern 1: Query the ERP *in place* (Lakehouse Federation → Azure SQL)
# MAGIC
# MAGIC **Run if notebook 00 showed Azure SQL = OPEN.** Otherwise skip to `push_to_databricks.py --with-orders`.
# MAGIC
# MAGIC The retailer's ERP orders live in **Azure SQL** (`dbo.orders`, ~178K rows). Unity Catalog registers
# MAGIC the database as a **foreign catalog**, and queries are pushed down to SQL Server. Nothing is copied
# MAGIC until we decide to. Grants, lineage and audit all apply in Databricks.
# MAGIC
# MAGIC ```
# MAGIC Free Edition (serverless) ──TDS 1433──▶ Azure SQL Database · dbo.orders (ERP)
# MAGIC          ▲ Unity Catalog: connection azure_sql_erp_conn + foreign catalog azure_sql_erp
# MAGIC ```

# COMMAND ----------

dbutils.widgets.text("sql_host", "sql-fe-coexist-xxxxxx.database.windows.net", "Azure SQL host")
dbutils.widgets.text("sql_db", "retail_erp", "Database")
dbutils.widgets.text("sql_user", "demoadmin", "User")
dbutils.widgets.text("sql_password", "", "Password (blank = use secret)")
dbutils.widgets.text("secret_scope", "fe-azure-demo", "Secret scope (optional)")

# COMMAND ----------

# MAGIC %md ### 1 · Create the connection and the foreign catalog (≈30 s)
# MAGIC Built from widgets, so the password is never saved in notebook text. Better practice: store it as a secret
# MAGIC (`databricks secrets put-secret fe-azure-demo sql_password`) and leave the widget blank.

# COMMAND ----------

host = dbutils.widgets.get("sql_host").strip()
db   = dbutils.widgets.get("sql_db").strip()
user = dbutils.widgets.get("sql_user").strip()
pwd  = dbutils.widgets.get("sql_password")
if not pwd:
    try:
        pwd = dbutils.secrets.get(dbutils.widgets.get("secret_scope"), "sql_password")
    except Exception:
        pass
assert pwd, "Paste SQL_PASSWORD from azure/.env into the widget (or store it as secret <scope>/sql_password)"
pwd_sql = pwd.replace("'", "\\'")

spark.sql("CREATE SCHEMA IF NOT EXISTS workspace.c360_azure")
spark.sql("DROP CATALOG IF EXISTS azure_sql_erp CASCADE")
spark.sql("DROP CONNECTION IF EXISTS azure_sql_erp_conn")
spark.sql(f"""
  CREATE CONNECTION azure_sql_erp_conn TYPE sqlserver
  OPTIONS (host '{host}', port '1433', user '{user}', password '{pwd_sql}')
  COMMENT 'Azure SQL Database: retail ERP (orders)'
""")
spark.sql(f"CREATE FOREIGN CATALOG azure_sql_erp USING CONNECTION azure_sql_erp_conn OPTIONS (database '{db}')")
display(spark.sql("SHOW TABLES IN azure_sql_erp.dbo"))

# COMMAND ----------

# MAGIC %md
# MAGIC ### 2 · Query live ERP data with Databricks SQL
# MAGIC 👉 *Catalog Explorer → `azure_sql_erp` → `dbo` → `orders`. It looks like any other UC table.*

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT CAST(transaction_date AS DATE) AS day,
# MAGIC        COUNT(*)                       AS orders,
# MAGIC        COUNT(DISTINCT user_id)        AS customers,
# MAGIC        ROUND(SUM(amount), 0)          AS revenue
# MAGIC FROM azure_sql_erp.dbo.orders
# MAGIC GROUP BY 1
# MAGIC ORDER BY 1

# COMMAND ----------

# MAGIC %md
# MAGIC ### 3 · The "it's live" moment 🎬
# MAGIC 1. In **Azure portal → SQL database → Query editor**, a new order arrives in the ERP:
# MAGIC    ```sql
# MAGIC    INSERT INTO dbo.orders (order_id, user_id, transaction_date, item_count, amount)
# MAGIC    SELECT TOP 1 NEWID(), user_id, SYSUTCDATETIME(), 3, 999.00 FROM dbo.orders WHERE user_id IS NOT NULL;
# MAGIC    ```
# MAGIC 2. Re-run the cell below. The order shows up right away because nothing was copied.
# MAGIC 3. Optional: **See performance → Query profile** shows the pushed-down remote query.
# MAGIC
# MAGIC *(Clean up after the demo: `DELETE FROM dbo.orders WHERE transaction_date >= '2024-01-01';`)*

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT order_id, user_id, transaction_date, item_count, amount, current_timestamp() AS queried_at
# MAGIC FROM azure_sql_erp.dbo.orders
# MAGIC ORDER BY transaction_date DESC
# MAGIC LIMIT 5

# COMMAND ----------

# MAGIC %md
# MAGIC ### 4 · Land a governed snapshot in Delta
# MAGIC Federation is good for exploration and lookups. The pipeline (notebook 02) works from a Delta snapshot,
# MAGIC so heavy joins don't hit the ERP. Pattern 2's fallback (`push --with-orders`) produces the same table.

# COMMAND ----------

# MAGIC %sql
# MAGIC CREATE OR REPLACE TABLE workspace.c360_azure.orders_raw
# MAGIC COMMENT 'Snapshot of Azure SQL dbo.orders (ERP) via Lakehouse Federation'
# MAGIC AS SELECT * FROM azure_sql_erp.dbo.orders;
# MAGIC
# MAGIC SELECT COUNT(*) AS orders, ROUND(SUM(amount), 0) AS revenue FROM workspace.c360_azure.orders_raw;

# COMMAND ----------

# MAGIC %md
# MAGIC 👉 *Open `orders_raw` → **Lineage**: upstream is the Azure SQL foreign table.*
# MAGIC
# MAGIC Next: in **Cloud Shell** run `python3 push_to_databricks.py --batch 1` (CRM + app events from ADLS), then notebook **02**.
