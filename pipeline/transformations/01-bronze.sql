-- =============================================================================
-- BRONZE: raw data from the Azure estate, ingested incrementally.
-- Adapted from dbdemos 'lakehouse-retail-c360' (c) Databricks, Inc. (DB license).
-- Pipeline configuration (set by notebook 02):
--   c360.landing        /Volumes/workspace/c360_azure/landing   (filled by push_to_databricks.py)
--   c360.orders_source  workspace.c360_azure.orders_raw         (Azure SQL snapshot / extract)
-- =============================================================================

-- App events (CSV) that Azure pushed from ADLS Gen2 into the UC Volume.
-- Auto Loader only processes NEW files on each update (push --batch 2 to see it).
CREATE OR REFRESH STREAMING TABLE churn_app_events (
  CONSTRAINT correct_schema EXPECT (_rescued_data IS NULL)
)
COMMENT "Application events and sessions (source: ADLS Gen2 app/events -> UC Volume)"
AS SELECT * FROM STREAM read_files('${c360.landing}/events', format => 'csv', header => true, inferColumnTypes => true);

-- CRM customer export (JSON) that Azure pushed from ADLS Gen2.
CREATE OR REFRESH STREAMING TABLE churn_users_bronze (
  CONSTRAINT correct_schema EXPECT (_rescued_data IS NULL)
)
COMMENT "Raw CRM users (source: ADLS Gen2 crm/users -> UC Volume), ingested incrementally with Auto Loader"
AS SELECT * FROM STREAM read_files('${c360.landing}/users', format => 'json', inferColumnTypes => true);

-- ERP orders from Azure SQL (Lakehouse Federation snapshot from notebook 01,
-- or the push extract when Federation is blocked).
CREATE OR REFRESH MATERIALIZED VIEW churn_orders_bronze
COMMENT "Raw ERP orders (source: Azure SQL dbo.orders)"
AS SELECT * FROM ${c360.orders_source};
