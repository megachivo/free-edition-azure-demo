-- Databricks notebook source
-- MAGIC %md
-- MAGIC # 03 · Combine Azure SQL and ADLS data, then add AI (silver → gold)
-- MAGIC
-- MAGIC Sales data from **Azure SQL** + review text from **ADLS Gen2** → one governed gold table.
-- MAGIC Works the same whether the bronze tables came from Federation (01) or from the push (02-B).

-- COMMAND ----------

-- MAGIC %md ### 1 · Sentiment with `ai_analyze_sentiment` (built-in SQL AI function)
-- MAGIC Cost-aware pattern: score each **distinct** text once, then join the scores back.

-- COMMAND ----------

CREATE OR REPLACE TABLE workspace.azure_coexist.silver_reviews AS
WITH texts  AS (SELECT DISTINCT review_text FROM workspace.azure_coexist.bronze_reviews),
     scored AS (SELECT review_text, ai_analyze_sentiment(review_text) AS sentiment FROM texts)
SELECT r.review_id, CAST(r.product_id AS INT) AS product_id, CAST(r.rating AS INT) AS rating,
       r.review_text, CAST(r.review_date AS DATE) AS review_date, r.channel, s.sentiment
FROM workspace.azure_coexist.bronze_reviews r
JOIN scored s USING (review_text);

SELECT sentiment, COUNT(*) AS reviews, ROUND(AVG(rating), 2) AS avg_rating
FROM workspace.azure_coexist.silver_reviews GROUP BY sentiment ORDER BY reviews DESC;

-- COMMAND ----------

-- MAGIC %md ### 2 · Gold: product health = sales (Azure SQL) × customer voice (ADLS)

-- COMMAND ----------

CREATE OR REPLACE TABLE workspace.azure_coexist.gold_product_insights
COMMENT 'Product health: AdventureWorks sales (Azure SQL) joined with review sentiment (ADLS Gen2). Built on Databricks Free Edition.'
AS
WITH sales AS (
  SELECT CAST(ProductID AS INT) AS product_id,
         SUM(CAST(OrderQty AS INT))             AS units_sold,
         SUM(CAST(LineTotal AS DECIMAL(18,2)))  AS revenue
  FROM workspace.azure_coexist.bronze_order_detail GROUP BY 1
), voice AS (
  SELECT product_id, COUNT(*) AS review_count, AVG(rating) AS avg_rating,
         100 * AVG(CASE WHEN sentiment = 'negative' THEN 1 ELSE 0 END) AS pct_negative
  FROM workspace.azure_coexist.silver_reviews GROUP BY 1
)
SELECT CAST(p.ProductID AS INT)                        AS product_id,
       p.Name                                          AS product_name,
       c.Name                                          AS category,
       COALESCE(s.units_sold, 0)                       AS units_sold,
       CAST(COALESCE(s.revenue, 0) AS DECIMAL(18,2))   AS revenue,
       COALESCE(v.review_count, 0)                     AS review_count,
       CAST(v.avg_rating   AS DECIMAL(4,2))            AS avg_rating,
       CAST(v.pct_negative AS DECIMAL(5,2))            AS pct_negative,
       CASE WHEN v.review_count IS NULL THEN 'NO REVIEWS'
            WHEN v.pct_negative >= 50   THEN 'AT RISK'
            WHEN v.pct_negative >= 25   THEN 'WATCH'
            ELSE 'HEALTHY' END                         AS health
FROM workspace.azure_coexist.bronze_product p
LEFT JOIN workspace.azure_coexist.bronze_product_category c
       ON CAST(p.ProductCategoryID AS INT) = CAST(c.ProductCategoryID AS INT)
LEFT JOIN sales s ON s.product_id = CAST(p.ProductID AS INT)
LEFT JOIN voice v ON v.product_id = CAST(p.ProductID AS INT);

SELECT health, COUNT(*) AS products, ROUND(SUM(revenue), 2) AS revenue
FROM workspace.azure_coexist.gold_product_insights GROUP BY health ORDER BY revenue DESC;

-- COMMAND ----------

-- MAGIC %md ### 3 · Revenue at risk: products that sell well but have unhappy customers

-- COMMAND ----------

SELECT product_name, category, units_sold, revenue, review_count, pct_negative, health
FROM workspace.azure_coexist.gold_product_insights
WHERE health IN ('AT RISK', 'WATCH') AND revenue > 0
ORDER BY revenue DESC
LIMIT 10;

-- COMMAND ----------

-- MAGIC %md ### 4 · Ask an LLM for the next action (`ai_gen`, Foundation Model API)

-- COMMAND ----------

WITH top_risk AS (
  SELECT g.product_name, g.revenue, g.pct_negative,
         array_join(collect_set(r.review_text), ' | ') AS complaints
  FROM workspace.azure_coexist.gold_product_insights g
  JOIN workspace.azure_coexist.silver_reviews r
    ON r.product_id = g.product_id AND r.sentiment = 'negative'
  WHERE g.health = 'AT RISK' AND g.revenue > 0
  GROUP BY ALL
  ORDER BY g.revenue DESC
  LIMIT 3
)
SELECT product_name, revenue, pct_negative,
       ai_gen(concat('You are a retail operations analyst. In ONE short sentence, recommend a concrete action for the product "',
                     product_name, '" given these customer complaints: ', complaints)) AS recommended_action
FROM top_risk;

-- COMMAND ----------

-- MAGIC %md
-- MAGIC ### 5 · Optional (2 min): ask in plain English
-- MAGIC **+ New → Genie space** → add `gold_product_insights` and `silver_reviews` → ask:
-- MAGIC *"Which category has the most revenue at risk?"*
-- MAGIC
-- MAGIC Next: in **Cloud Shell**, run `python3 consume_from_databricks.py` to publish this gold table back into Azure SQL.
