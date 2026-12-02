-- =============================================================================
-- SILVER: cleaned, typed, anonymized. Data-quality expectations drop bad rows.
-- Adapted from dbdemos 'lakehouse-retail-c360' (c) Databricks, Inc. (DB license).
-- =============================================================================

CREATE OR REFRESH STREAMING TABLE churn_users (
  CONSTRAINT user_valid_id EXPECT (user_id IS NOT NULL) ON VIOLATION DROP ROW
)
COMMENT "CRM users cleaned and anonymized (email hashed) for analysis"
AS SELECT
  id AS user_id,
  sha1(email) AS email,
  to_timestamp(creation_date, "MM-dd-yyyy HH:mm:ss") AS creation_date,
  to_timestamp(last_activity_date, "MM-dd-yyyy HH:mm:ss") AS last_activity_date,
  initcap(firstname) AS firstname,
  initcap(lastname) AS lastname,
  address,
  canal,
  country,
  CAST(gender AS INT) AS gender,
  CAST(age_group AS INT) AS age_group,
  CAST(churn AS INT) AS churn
FROM STREAM(churn_users_bronze);

CREATE OR REFRESH MATERIALIZED VIEW churn_orders (
  CONSTRAINT order_valid_id      EXPECT (order_id IS NOT NULL) ON VIOLATION DROP ROW,
  CONSTRAINT order_valid_user_id EXPECT (user_id  IS NOT NULL) ON VIOLATION DROP ROW
)
COMMENT "ERP orders cleaned for analysis"
AS SELECT
  CAST(amount AS INT)                AS amount,
  CAST(order_id AS STRING)           AS order_id,
  CAST(user_id AS STRING)            AS user_id,
  CAST(item_count AS INT)            AS item_count,
  CAST(transaction_date AS TIMESTAMP) AS creation_date
FROM churn_orders_bronze;
