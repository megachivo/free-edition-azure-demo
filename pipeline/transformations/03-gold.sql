-- =============================================================================
-- GOLD: one row per customer with behavioral + transactional features (for BI / ML).
-- Joins Azure SQL (orders) with ADLS (CRM users, app events) data.
-- Adapted from dbdemos 'lakehouse-retail-c360' (c) Databricks, Inc. (DB license).
-- =============================================================================

CREATE OR REFRESH MATERIALIZED VIEW churn_features
COMMENT "Customer 360: CRM profile (ADLS) + ERP orders (Azure SQL) + app activity (ADLS). Input for churn ML."
AS
  WITH
    churn_orders_stats AS (
      SELECT user_id, count(*) AS order_count, sum(amount) AS total_amount,
             sum(item_count) AS total_item, max(creation_date) AS last_transaction
      FROM churn_orders GROUP BY user_id),
    churn_app_events_stats AS (
      SELECT first(platform) AS platform, user_id, count(*) AS event_count,
             count(DISTINCT session_id) AS session_count,
             max(to_timestamp(date, "MM-dd-yyyy HH:mm:ss")) AS last_event
      FROM churn_app_events GROUP BY user_id)
  SELECT *,
         datediff(now(), creation_date)      AS days_since_creation,
         datediff(now(), last_activity_date) AS days_since_last_activity,
         datediff(now(), last_event)         AS days_last_event
  FROM churn_users
  INNER JOIN churn_orders_stats     USING (user_id)
  INNER JOIN churn_app_events_stats USING (user_id);
