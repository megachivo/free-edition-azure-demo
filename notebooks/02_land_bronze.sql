-- Databricks notebook source
-- MAGIC %md
-- MAGIC # 02 · Pattern 2: Azure pushes data in, and we land it as Delta
-- MAGIC
-- MAGIC `push_to_databricks.py` (running in **Azure Cloud Shell**) wrote files into the UC Volume
-- MAGIC `workspace.azure_coexist.landing` over the Databricks Files API (inbound HTTPS).
-- MAGIC No outbound network from Free Edition is needed.
-- MAGIC
-- MAGIC ```
-- MAGIC ADLS Gen2 ─┐
-- MAGIC            ├─▶ Cloud Shell script ──HTTPS (Files API)──▶ /Volumes/workspace/azure_coexist/landing ──▶ Delta bronze
-- MAGIC Azure SQL ─┘
-- MAGIC ```
-- MAGIC 👉 *First show the files: Catalog Explorer → workspace → azure_coexist → Volumes → landing.*

-- COMMAND ----------

LIST '/Volumes/workspace/azure_coexist/landing/reviews/'

-- COMMAND ----------

-- MAGIC %md ## A · Always: product reviews that came from ADLS Gen2

-- COMMAND ----------

CREATE OR REPLACE TABLE workspace.azure_coexist.bronze_reviews AS
SELECT *, _metadata.file_path AS source_file, current_timestamp() AS ingested_at
FROM read_files('/Volumes/workspace/azure_coexist/landing/reviews/', format => 'csv', header => true);

SELECT channel, COUNT(*) AS reviews, ROUND(AVG(rating), 2) AS avg_rating
FROM workspace.azure_coexist.bronze_reviews GROUP BY channel ORDER BY reviews DESC;

-- COMMAND ----------

-- MAGIC %md
-- MAGIC ## B · Only if you did NOT run notebook 01 (Federation blocked)
-- MAGIC These cells load the Azure SQL extract that `push_to_databricks.py` (full mode) uploaded.
-- MAGIC They create the same bronze tables that 01 would have created. **Skip this section if 01 succeeded.**

-- COMMAND ----------

CREATE OR REPLACE TABLE workspace.azure_coexist.bronze_customer AS
  SELECT * FROM read_files('/Volumes/workspace/azure_coexist/landing/sql_extract/customer/', format => 'csv', header => true);
CREATE OR REPLACE TABLE workspace.azure_coexist.bronze_product AS
  SELECT * FROM read_files('/Volumes/workspace/azure_coexist/landing/sql_extract/product/', format => 'csv', header => true);
CREATE OR REPLACE TABLE workspace.azure_coexist.bronze_product_category AS
  SELECT * FROM read_files('/Volumes/workspace/azure_coexist/landing/sql_extract/product_category/', format => 'csv', header => true);
CREATE OR REPLACE TABLE workspace.azure_coexist.bronze_order_header AS
  SELECT * FROM read_files('/Volumes/workspace/azure_coexist/landing/sql_extract/order_header/', format => 'csv', header => true);
CREATE OR REPLACE TABLE workspace.azure_coexist.bronze_order_detail AS
  SELECT * FROM read_files('/Volumes/workspace/azure_coexist/landing/sql_extract/order_detail/', format => 'csv', header => true);

SHOW TABLES IN workspace.azure_coexist;
