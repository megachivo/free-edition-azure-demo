# Databricks notebook source
# MAGIC %md
# MAGIC # 01 · Pattern 1 — Query Azure SQL *in place* (Lakehouse Federation)
# MAGIC
# MAGIC **Run only if notebook 00 showed Azure SQL = OPEN.**
# MAGIC
# MAGIC No copies, no pipelines. Unity Catalog registers Azure SQL as a **foreign catalog**,
# MAGIC and queries are pushed down to SQL Server. Governance (grants, lineage, audit) is applied in Databricks.
# MAGIC
# MAGIC ```
# MAGIC Free Edition (serverless) ──TDS 1433──▶ Azure SQL Database (AdventureWorksLT)
# MAGIC          ▲ Unity Catalog: connection + foreign catalog "azure_sql_aw"
# MAGIC ```

# COMMAND ----------

dbutils.widgets.text("sql_host", "sql-fe-coexist-xxxxxx.database.windows.net", "Azure SQL host")
dbutils.widgets.text("sql_db", "adventureworks", "Database")
dbutils.widgets.text("sql_user", "demoadmin", "User")
dbutils.widgets.text("sql_password", "", "Password (blank = use secret)")
dbutils.widgets.text("secret_scope", "fe-azure-demo", "Secret scope (optional)")

# COMMAND ----------

# MAGIC %md ### 1 · Create the connection and the foreign catalog (≈30 s)
# MAGIC Built from widgets so the password is never saved in notebook text.
# MAGIC In production, use `password secret('<scope>','<key>')` or OAuth (Entra ID).

# COMMAND ----------

host = dbutils.widgets.get("sql_host").strip()
db   = dbutils.widgets.get("sql_db").strip()
user = dbutils.widgets.get("sql_user").strip()
pwd  = dbutils.widgets.get("sql_password")
if not pwd:  # better practice: databricks secrets put-secret fe-azure-demo sql_password
    try:
        pwd = dbutils.secrets.get(dbutils.widgets.get("secret_scope"), "sql_password")
    except Exception:
        pass
assert pwd, "Paste SQL_PASSWORD from azure/.env into the widget (or store it as secret <scope>/sql_password)"
pwd_sql = pwd.replace("'", "\\'")

spark.sql("DROP CATALOG IF EXISTS azure_sql_aw CASCADE")
spark.sql("DROP CONNECTION IF EXISTS azure_sql_adventureworks")
spark.sql(f"""
  CREATE CONNECTION azure_sql_adventureworks TYPE sqlserver
  OPTIONS (host '{host}', port '1433', user '{user}', password '{pwd_sql}')
  COMMENT 'Azure SQL Database — Free Edition coexistence demo'
""")
spark.sql(f"CREATE FOREIGN CATALOG azure_sql_aw USING CONNECTION azure_sql_adventureworks OPTIONS (database '{db}')")
display(spark.sql("SHOW TABLES IN azure_sql_aw.saleslt"))

# COMMAND ----------

# MAGIC %md
# MAGIC ### 2 · Query live Azure SQL data with Databricks SQL
# MAGIC 👉 *Show Catalog Explorer → `azure_sql_aw` → `saleslt`. It looks like any other UC catalog.*

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT pc.Name                       AS category,
# MAGIC        COUNT(DISTINCT soh.SalesOrderID) AS orders,
# MAGIC        SUM(sod.OrderQty)             AS units,
# MAGIC        ROUND(SUM(sod.LineTotal), 2)  AS revenue
# MAGIC FROM azure_sql_aw.saleslt.salesorderdetail sod
# MAGIC JOIN azure_sql_aw.saleslt.salesorderheader soh ON sod.SalesOrderID = soh.SalesOrderID
# MAGIC JOIN azure_sql_aw.saleslt.product          p   ON sod.ProductID     = p.ProductID
# MAGIC JOIN azure_sql_aw.saleslt.productcategory  pc  ON p.ProductCategoryID = pc.ProductCategoryID
# MAGIC GROUP BY pc.Name
# MAGIC ORDER BY revenue DESC
# MAGIC LIMIT 10

# COMMAND ----------

# MAGIC %md
# MAGIC ### 3 · The "it's live" moment 🎬
# MAGIC 1. In the **Azure portal → SQL database → Query editor**, run:
# MAGIC    ```sql
# MAGIC    UPDATE SalesLT.Product SET ListPrice = 9999.99 WHERE ProductID = 680;
# MAGIC    ```
# MAGIC 2. Re-run the cell below. The new price appears right away because nothing was copied.
# MAGIC 3. Optional: click **See performance → Query profile** to show the pushed-down remote query.

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT ProductID, Name, ListPrice, current_timestamp() AS queried_at
# MAGIC FROM azure_sql_aw.saleslt.product WHERE ProductID = 680

# COMMAND ----------

# MAGIC %md
# MAGIC ### 4 · Land a governed snapshot in Delta (bronze)
# MAGIC Federation is good for exploration and low-volume lookups. For heavy analytics, materialize once.
# MAGIC These are the same tables that Pattern 2 (`push_to_databricks.py`) produces, so notebook 03 works with either path.

# COMMAND ----------

# MAGIC %sql
# MAGIC CREATE SCHEMA IF NOT EXISTS workspace.azure_coexist;
# MAGIC CREATE VOLUME IF NOT EXISTS workspace.azure_coexist.landing;
# MAGIC
# MAGIC CREATE OR REPLACE TABLE workspace.azure_coexist.bronze_customer AS
# MAGIC   SELECT CustomerID, FirstName, LastName, CompanyName, EmailAddress, SalesPerson FROM azure_sql_aw.saleslt.customer;
# MAGIC CREATE OR REPLACE TABLE workspace.azure_coexist.bronze_product AS
# MAGIC   SELECT ProductID, Name, ProductNumber, Color, StandardCost, ListPrice, ProductCategoryID FROM azure_sql_aw.saleslt.product;
# MAGIC CREATE OR REPLACE TABLE workspace.azure_coexist.bronze_product_category AS
# MAGIC   SELECT ProductCategoryID, ParentProductCategoryID, Name FROM azure_sql_aw.saleslt.productcategory;
# MAGIC CREATE OR REPLACE TABLE workspace.azure_coexist.bronze_order_header AS
# MAGIC   SELECT SalesOrderID, OrderDate, CustomerID, SubTotal, TaxAmt, Freight, TotalDue, OnlineOrderFlag FROM azure_sql_aw.saleslt.salesorderheader;
# MAGIC CREATE OR REPLACE TABLE workspace.azure_coexist.bronze_order_detail AS
# MAGIC   SELECT SalesOrderID, SalesOrderDetailID, OrderQty, ProductID, UnitPrice, UnitPriceDiscount, LineTotal FROM azure_sql_aw.saleslt.salesorderdetail;
# MAGIC
# MAGIC SHOW TABLES IN workspace.azure_coexist;

# COMMAND ----------

# MAGIC %md
# MAGIC 👉 *Open `bronze_order_detail` → **Lineage** tab: the upstream shows the Azure SQL foreign table.*
# MAGIC
# MAGIC Next: run `push_to_databricks.py --reviews-only` in Cloud Shell (ADLS reviews), then notebook **02**.
