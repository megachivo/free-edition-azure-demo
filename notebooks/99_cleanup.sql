-- Databricks notebook source
-- MAGIC %md # 99 · Cleanup (Databricks side). Azure side: `azure/teardown.sh`

-- COMMAND ----------

DROP CATALOG IF EXISTS azure_sql_aw CASCADE;
DROP CONNECTION IF EXISTS azure_sql_adventureworks;
DROP SCHEMA IF EXISTS workspace.azure_coexist CASCADE;
