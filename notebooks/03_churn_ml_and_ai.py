# Databricks notebook source
# MAGIC %md
# MAGIC # 03 · Predict churn and generate AI retention offers
# MAGIC
# MAGIC `churn_features` joins data that came from **three Azure systems** (CRM export, ERP database, app events).
# MAGIC Now we add what none of them can do alone:
# MAGIC 1. Train a **churn model** (scikit-learn + MLflow), registered in **Unity Catalog**
# MAGIC 2. Score every customer → `churn_predictions`
# MAGIC 3. Pick the high-value customers at risk and have an **LLM write a personal retention message** (`ai_query`)
# MAGIC 4. Publish `retention_targets`. Pattern 3 sends it back to Azure SQL for the CRM / marketing team.

# COMMAND ----------

# MAGIC %pip install -q scikit-learn mlflow
# MAGIC %restart_python

# COMMAND ----------

import mlflow, pandas as pd
from mlflow.models import infer_signature
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import roc_auc_score, f1_score, accuracy_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

CATALOG, SCHEMA = "workspace", "c360_azure"
MODEL = f"{CATALOG}.{SCHEMA}.c360_churn_model"
CAT = ["canal", "country", "platform"]
NUM = ["age_group", "gender", "order_count", "total_amount", "total_item", "event_count",
       "session_count", "days_since_creation", "days_since_last_activity", "days_last_event"]

pdf = spark.table(f"{CATALOG}.{SCHEMA}.churn_features").toPandas()
pdf[CAT] = pdf[CAT].fillna("unknown").astype(str)
pdf[NUM] = pdf[NUM].astype("float64")  # model input; integer copies are kept for output below
print(f"{len(pdf):,} customers · churn rate {pdf['churn'].mean():.1%}")

# COMMAND ----------

# MAGIC %md ### 1 · Train and register the model

# COMMAND ----------

X, y = pdf[CAT + NUM], pdf["churn"].astype(int)
X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=0.2, random_state=42, stratify=y)
model = Pipeline([
    ("prep", ColumnTransformer([("cat", OneHotEncoder(handle_unknown="ignore", sparse_output=False), CAT)],
                               remainder="passthrough")),
    ("clf", HistGradientBoostingClassifier(max_iter=200, learning_rate=0.1, random_state=42)),
])

mlflow.set_registry_uri("databricks-uc")
mlflow.set_experiment(f"/Users/{spark.sql('SELECT current_user()').first()[0]}/c360_azure_churn")
with mlflow.start_run(run_name="hist_gradient_boosting") as run:
    model.fit(X_tr, y_tr)
    proba = model.predict_proba(X_te)[:, 1]
    metrics = {"auc": roc_auc_score(y_te, proba), "f1": f1_score(y_te, proba > 0.5),
               "accuracy": accuracy_score(y_te, proba > 0.5)}
    mlflow.log_metrics(metrics)
    info = mlflow.sklearn.log_model(model, name="model", input_example=X_tr.head(5),
                                    signature=infer_signature(X_tr, proba), registered_model_name=MODEL)
print({k: round(v, 3) for k, v in metrics.items()})

client = mlflow.MlflowClient()
version = max(int(v.version) for v in client.search_model_versions(f"name='{MODEL}'"))
client.set_registered_model_alias(MODEL, "prod", version)
print(f"Registered {MODEL} v{version} as @prod")

# COMMAND ----------

# MAGIC %md ### 2 · Score every customer → `churn_predictions`

# COMMAND ----------

prod = mlflow.sklearn.load_model(f"models:/{MODEL}@prod")
pdf["churn_probability"] = prod.predict_proba(pdf[CAT + NUM])[:, 1].round(4)
pdf["churn_prediction"] = (pdf["churn_probability"] > 0.5).astype(int)
for c in ["order_count", "days_since_last_activity"]:
    pdf[c + "_out"] = pdf[c].round().astype("Int64")
pdf["total_amount_out"] = pdf["total_amount"].round(2)
out = pdf.drop(columns=["order_count", "days_since_last_activity", "total_amount"]).rename(
    columns={"order_count_out": "order_count", "days_since_last_activity_out": "days_since_last_activity",
             "total_amount_out": "total_amount"})
cols = ["user_id", "firstname", "lastname", "email", "country", "canal", "platform", "order_count",
        "total_amount", "days_since_last_activity", "churn", "churn_probability", "churn_prediction"]
(spark.createDataFrame(out[cols]).write.mode("overwrite").option("overwriteSchema", "true")
     .saveAsTable(f"{CATALOG}.{SCHEMA}.churn_predictions"))

# COMMAND ----------

# MAGIC %sql
# MAGIC -- Where is the revenue at risk?
# MAGIC SELECT canal, country,
# MAGIC        COUNT(*)                                             AS customers,
# MAGIC        ROUND(AVG(churn_prediction) * 100, 1)                AS pct_predicted_churn,
# MAGIC        ROUND(SUM(CASE WHEN churn_prediction = 1 THEN total_amount END), 0) AS revenue_at_risk
# MAGIC FROM workspace.c360_azure.churn_predictions
# MAGIC GROUP BY ALL
# MAGIC ORDER BY revenue_at_risk DESC
# MAGIC LIMIT 10

# COMMAND ----------

# MAGIC %md ### 3 · Retention targets + AI-written offers (`ai_query`)
# MAGIC The top 500 at-risk customers by spend get an offer tier. The top 20 also get a personal message written by
# MAGIC an LLM (Foundation Model API), **in the customer's own language** (FR / ES / EN). We cap it at 20 rows because each row is one LLM call.

# COMMAND ----------

# MAGIC %sql
# MAGIC CREATE OR REPLACE TABLE workspace.c360_azure.retention_targets
# MAGIC COMMENT 'High-value customers predicted to churn, with offer tier and AI-written retention message. Served back to Azure SQL.'
# MAGIC AS
# MAGIC WITH ranked AS (
# MAGIC   SELECT *, ROW_NUMBER() OVER (ORDER BY total_amount DESC, churn_probability DESC) AS rnk
# MAGIC   FROM workspace.c360_azure.churn_predictions
# MAGIC   WHERE churn_prediction = 1
# MAGIC ), targets AS (
# MAGIC   SELECT *, CASE WHEN rnk <= 50 THEN 'VIP' WHEN rnk <= 200 THEN 'GOLD' ELSE 'SILVER' END AS offer_tier
# MAGIC   FROM ranked WHERE rnk <= 500
# MAGIC ), messages AS (
# MAGIC   SELECT user_id,
# MAGIC          ai_query('databricks-meta-llama-3-3-70b-instruct',
# MAGIC            concat('You write customer retention messages for an online retailer. Write the message in ',
# MAGIC                   CASE country WHEN 'FR' THEN 'French' WHEN 'SPAIN' THEN 'Spanish' ELSE 'English' END,
# MAGIC                   '. Start with "', CASE country WHEN 'FR' THEN 'Bonjour' WHEN 'SPAIN' THEN 'Hola' ELSE 'Hi' END,
# MAGIC                   ' ', firstname, ',". Two warm sentences, max 45 words, no subject line, no placeholders. ',
# MAGIC                   'Thank them for their ', order_count, ' orders and offer ',
# MAGIC                   CASE offer_tier WHEN 'VIP' THEN '25%' WHEN 'GOLD' THEN '15%' ELSE '10%' END,
# MAGIC                   ' off their next order as a ', offer_tier, ' member. Output only the message.')) AS retention_message
# MAGIC   FROM targets WHERE rnk <= 20
# MAGIC )
# MAGIC SELECT t.user_id, t.firstname, t.lastname, t.country, t.canal, t.order_count, t.total_amount,
# MAGIC        t.days_since_last_activity, t.churn_probability, t.offer_tier, m.retention_message,
# MAGIC        current_timestamp() AS scored_at
# MAGIC FROM targets t LEFT JOIN messages m USING (user_id);
# MAGIC
# MAGIC SELECT firstname, country, total_amount, churn_probability, offer_tier, retention_message
# MAGIC FROM workspace.c360_azure.retention_targets WHERE retention_message IS NOT NULL
# MAGIC ORDER BY total_amount DESC LIMIT 5;

# COMMAND ----------

# MAGIC %md
# MAGIC ### 4 · Optional (2 min): ask in plain English
# MAGIC **+ New → Genie space** → add `churn_predictions` and `churn_features` → ask:
# MAGIC *"Which acquisition channel has the most revenue at risk?"*
# MAGIC
# MAGIC Next: in **Cloud Shell**, `python3 consume_from_databricks.py` sends `retention_targets` back to Azure SQL.
