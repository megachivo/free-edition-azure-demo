# Databricks notebook source
# MAGIC %md # 99 · Cleanup (Databricks side). Azure side: `azure/teardown.sh`
# MAGIC Deletes the pipeline, the foreign catalog + connection, and the `workspace.c360_azure` schema
# MAGIC (tables, volume with landed files, registered model).

# COMMAND ----------

from databricks.sdk import WorkspaceClient
w = WorkspaceClient()
for p in w.pipelines.list_pipelines(filter="name LIKE 'c360 - Azure coexistence'"):
    w.pipelines.delete(p.pipeline_id)
    print("deleted pipeline", p.pipeline_id)

for stmt in ["DROP CATALOG IF EXISTS azure_sql_erp CASCADE",
             "DROP CONNECTION IF EXISTS azure_sql_erp_conn",
             "DROP SCHEMA IF EXISTS workspace.c360_azure CASCADE"]:
    spark.sql(stmt)
    print("ok:", stmt)
