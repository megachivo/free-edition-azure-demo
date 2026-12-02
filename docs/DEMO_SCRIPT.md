# 40-minute runbook: "Customer 360 on Azure, with Databricks"

**Before you start (screen setup):** four browser tabs plus Cloud Shell.
1. Azure portal → SQL database → **Query editor** (logged in as `demoadmin`)
2. Azure portal → storage account → container `landing` (folders `crm/users`, `app/events`)
3. Azure portal → **Cloud Shell** in `fe-demo/azure` (`.env` filled, pip packages installed)
4. Databricks Free Edition → Git folder `free-edition-azure-demo/notebooks`, notebook 00 open with widgets filled, **serverless warm**

Clean start: `99_cleanup.py` has run, the Azure resources are up, `seed_c360.py` has run, and the firewall allows Free Edition's /24.
Wake the database 5 minutes before: run `SELECT COUNT(*) FROM dbo.orders` in the Query editor.

---

## Timeline

| Time | Segment | Where | Pattern |
|---|---|---|---|
| 0:00–0:04 | Framing: "your customer data is on Azure, in three places" | README diagram | — |
| 0:04–0:07 | The Azure estate: ERP DB + CRM/app files | Azure portal | — |
| 0:07–0:09 | Can Free Edition reach Azure? | notebook 00 | — |
| 0:09–0:16 | **Query the ERP in place** + live order | notebook 01 + Query editor | ① |
| 0:16–0:19 | **Azure pushes CRM + app files** (batch 1) | Cloud Shell | ② |
| 0:19–0:26 | **c360 pipeline**: bronze → silver → gold, quality, incremental | notebook 02 + pipeline graph | ② |
| 0:26–0:33 | **Churn model + AI retention offers** | notebook 03 | value |
| 0:33–0:37 | **Serve results back to Azure SQL** | Cloud Shell + Query editor | ③ |
| 0:37–0:40 | Graduating to Azure Databricks + Q&A | talk track | — |

---

## 0:00–0:04 · Framing
**Say:** "A retailer is losing customers and can't see it coming. Their data is already on Azure: orders in
the ERP's **Azure SQL** database, customer profiles exported from the CRM to **ADLS**, and app clicks landing in ADLS too.
Each team sees one slice. We won't replace any of it. We'll add a lakehouse **next to** it, with a free
Databricks account, and connect three ways: read Azure **in place**, let Azure **push** files to us, and **hand the
answer back** to Azure."

## 0:04–0:07 · The Azure estate
**Do (Query editor):**
```sql
SELECT CAST(transaction_date AS DATE) AS day, COUNT(*) AS orders, SUM(amount) AS revenue
FROM dbo.orders GROUP BY CAST(transaction_date AS DATE) ORDER BY day;
```
**Say:** "178 thousand orders in the operational database." Then show the storage browser: "69 thousand CRM
customers as JSON, and app events as CSV."

## 0:07–0:09 · Connectivity check (notebook 00)
Run all. **Say:** "Free Edition is serverless, and its outbound traffic is controlled. So we test, like any network review would."
* **Azure SQL OPEN** → continue with ① below.
* **BLOCKED** → "Then Azure sends the ERP extract too." Run `python3 push_to_databricks.py --batch 1 --with-orders`
  and skip to 0:19. Use the saved time in notebook 03.

## 0:09–0:16 · Pattern ① Query the ERP in place (notebook 01)
1. Run cell 1 (connection + foreign catalog). Open **Catalog Explorer → `azure_sql_erp` → `dbo` → `orders`**.
   **Say:** "Azure SQL is now a governed catalog in Unity Catalog: grants, lineage, audit. No data copied."
2. Run the daily revenue query. **Say:** "Databricks SQL, pushed down to Azure SQL."
3. **Live moment:** in the Query editor run
   ```sql
   INSERT INTO dbo.orders (order_id, user_id, transaction_date, item_count, amount)
   SELECT TOP 1 NEWID(), user_id, SYSUTCDATETIME(), 3, 999.00 FROM dbo.orders WHERE user_id IS NOT NULL;
   ```
   Re-run the "latest orders" cell. The new $999 order appears.
4. Run the snapshot cell → `orders_raw`. Show its **Lineage** tab. **Say:** "For heavy analytics we land a
   governed Delta snapshot, so the ERP isn't hammered by analytics queries."

## 0:16–0:19 · Pattern ② Azure pushes in (batch 1)
**Do (Cloud Shell):** `python3 push_to_databricks.py --batch 1`
**Say while it runs (~20 s):** "This runs *in Azure*, with Azure credentials. It reads the data lake and calls the
Databricks Files API over HTTPS into a Unity Catalog **Volume**. Databricks doesn't need outbound access, and Azure doesn't need inbound firewall holes."
Show **Catalog → workspace → c360_azure → Volumes → landing** (users / events folders).

## 0:19–0:26 · The c360 pipeline (notebook 02)
1. Run notebook 02. Click **Open the pipeline graph** while it runs (~1 min).
   **Say:** "This is the dbdemos c360 pipeline. The only change is its sources: Auto Loader on the files Azure
   pushed, and the ERP snapshot. Bronze → silver with data-quality rules → a gold customer-360 table."
2. Back in the notebook: row counts + **expectations** table. **Say:** "About 7 thousand orders without an id or a customer were
   dropped automatically, and every rule is tracked."
3. **Incremental (optional, ~2 min):** Cloud Shell `python3 push_to_databricks.py --batch 2` → re-run notebook 02.
   **Say:** "Only the new files are processed. Bronze grows from 34K to 69K customers."

## 0:26–0:33 · Churn model + AI offers (notebook 03)
1. Run cells 1–2. **Say:** "One table, `churn_features`, combines CRM + ERP + app data. That's what makes a model
   possible. We train it, track it in MLflow, and register it in Unity Catalog as `@prod`." Show the model in Catalog Explorer.
2. Revenue-at-risk query by channel / country.
3. Retention cell. **Say:** "The 500 most valuable customers at risk get an offer tier, and the top 20 get a
   personal message written by an LLM *in their own language*." Read one French and one Spanish message aloud.
4. *(Optional, 2 min)* Genie space on `churn_predictions`: *"Which acquisition channel has the most revenue at risk?"*

## 0:33–0:37 · Pattern ③ Serve back to Azure
**Do (Cloud Shell):** `python3 consume_from_databricks.py`
**Do (Query editor):**
```sql
SELECT TOP 10 firstname, lastname, country, offer_tier, total_amount, retention_message
FROM dbo.retention_targets ORDER BY total_amount DESC;
```
**Say:** "The CRM team's database now has who to call, what to offer, and what to say. Their apps, Power BI
reports and Excel don't change. That's coexistence."

## 0:37–0:40 · Graduating to Azure Databricks (talk track)
| On Free Edition (today) | On Azure Databricks |
|---|---|
| Egress control may block Federation; IPs rotate within a /24 | **NCC** with stable egress IPs or **private endpoints** to Azure SQL / ADLS |
| No Azure identity, so ADLS is pushed in | **Access Connector (managed identity)** → external locations / `abfss://` + Auto Loader directly on ADLS |
| SQL auth in the connection | **Entra ID / OAuth** connections, Key Vault-backed secret scopes |
| ERP snapshot via Federation | **Lakeflow Connect SQL Server** (CDC / change tracking) |
| Script-based reverse ETL | **Lakebase**, Power BI publish, ADF / Logic Apps calling Databricks |
| Email / Microsoft sign-in | **Entra ID SSO + SCIM / automatic identity management** |

**Close:** "Everything you saw runs on free accounts. Clone the repo and try it."

**After the demo:** in the Query editor, `DELETE FROM dbo.orders WHERE transaction_date >= '2024-01-01';` (removes the live-demo order).

---

## Troubleshooting (keep this open)
| Symptom | Fix |
|---|---|
| 00 shows `DNS FAIL` for SQL | Wrong host in the widget. Use `SQL_HOST` from `.env` (`*.database.windows.net`) |
| 01: `Client with IP address 'x' is not allowed` | `./allow_ip.sh x --24` in Cloud Shell, wait ~1 min, re-run cell 1 |
| Federation works in notebooks but the SQL editor / Genie fails with `FAILED_JDBC.CONNECTION` | The warehouse uses another IP. Allow the /24 (`./allow_ip.sh <ip> --24`) |
| 01: timeout / connection refused | Egress blocked in this workspace → `push_to_databricks.py --with-orders`, skip 01 |
| 01: login failed for `demoadmin` | Wrong password. Use the widget, or check the secret `fe-azure-demo/sql_password` |
| 02: "No orders yet" | Run 01 or `push --with-orders` first |
| 02: pipeline update FAILED | Open the pipeline graph link; the event log shows the failing table |
| 03: `ai_query` error | Model quota hit. Re-run in a minute, or show the dry-run result. Endpoint must exist: `databricks-meta-llama-3-3-70b-instruct` |
| Push script: `Set DATABRICKS_HOST` | Fill `DATABRICKS_*` in `azure/.env` |
| pymssql login timeout from Cloud Shell | The Cloud Shell IP changed → `./allow_ip.sh $(curl -s https://api.ipify.org)` |
| "Cannot create the resource" / runs disabled | Free Edition **daily quota exceeded**. Compute returns the next day |
