# 40-minute runbook: "Databricks and Azure, better together"

**Before you start (screen setup):**
three browser tabs plus one terminal.
1. Azure portal → SQL database `adventureworks` → **Query editor** (logged in as `demoadmin`)
2. Azure portal → **Cloud Shell** in `fe-demo/azure` (pip packages installed, `.env` filled)
3. Databricks Free Edition → notebook `00_connectivity_check` open, widgets filled, **serverless attached and warm**
4. Optional: the storage account → container `landing` → `reviews/`

Clean start: `99_cleanup.sql` has been run, and the Azure resources are up.

---

## Timeline

| Time | Segment | Where | Pattern |
|---|---|---|---|
| 0:00–0:04 | Framing: "coexist, don't rip and replace" | slides / README diagram | — |
| 0:04–0:08 | The Azure estate today | Azure portal | — |
| 0:08–0:11 | Can Free Edition reach Azure? | notebook 00 | — |
| 0:11–0:20 | **Query in place** (or the fallback story) | notebook 01 + portal | ① |
| 0:20–0:26 | **Azure pushes in** | Cloud Shell + notebook 02 | ② |
| 0:26–0:33 | Combine Azure data + AI | notebook 03 (+ Genie) | value |
| 0:33–0:37 | **Serve results back to Azure** | Cloud Shell + portal | ③ |
| 0:37–0:40 | Graduating to Azure Databricks + Q&A | talk track | — |

---

## 0:00–0:04 · Framing
**Say:** "Most companies already run their operations on Azure: SQL databases, data lake storage,
Power BI. The question is never *'replace all of it?'* It's *'how do I add a lakehouse
for analytics and AI without breaking what works?'* Today we'll do that with two **free** accounts,
in three ways: Databricks reads Azure **in place**, Azure **pushes** data to Databricks, and Databricks
**hands results back** to Azure."

Show the mermaid diagram from the README.

## 0:04–0:08 · The Azure estate
**Do (Query editor):**
```sql
SELECT TOP 5 p.Name, SUM(d.LineTotal) AS revenue
FROM SalesLT.SalesOrderDetail d JOIN SalesLT.Product p ON p.ProductID = d.ProductID
GROUP BY p.Name ORDER BY revenue DESC;
```
**Say:** "This is our operational system, an Azure SQL Database with the AdventureWorks sample. We also
have customer reviews arriving as CSV files in ADLS Gen2." *(Optional: show `landing/reviews/product_reviews.csv` in the storage browser.)*

## 0:08–0:11 · Connectivity check (notebook 00)
**Do:** Run all. Read the result table.
**Say:** "Free Edition is fully serverless. For safety, its outbound traffic is restricted to trusted
destinations. So instead of assuming, we test. This is exactly what you'd do in a real
network review."
* **OPEN** → "Great, we can query Azure SQL directly." Go to **0:11 A**.
* **BLOCKED** → "This is the most common enterprise situation too: the database isn't reachable
  from the analytics platform. So Azure sends the data instead." Go to **0:11 B**.

## 0:11–0:20 · Pattern ① Query in place
### A. Egress open → notebook 01
1. Fill the widgets (password from `.env`). Run cell 1 → connection + foreign catalog.
2. **Catalog Explorer** → `azure_sql_aw.saleslt` → open `product`. **Say:** "Azure SQL now appears in
   Unity Catalog like any other catalog. I can grant on it, audit it, and trace lineage."
3. Run the category revenue query. **Say:** "Databricks SQL, executed against Azure SQL. No copy, no pipeline."
4. **Live moment:** in the Query editor run
   `UPDATE SalesLT.Product SET ListPrice = 9999.99 WHERE ProductID = 680;` → re-run the cell in 01 → the price changes.
5. Run the snapshot cell (bronze tables). Show the **Lineage** tab of `bronze_order_detail`.
   **Say:** "Federation is for exploration and lookups. For heavy analytics we land a governed Delta copy."

### B. Egress blocked → story instead of notebook 01 (≈4 min, then start ② early)
**Say:** "Without a direct path, enterprises reverse the direction: an Azure process (Function, ADF,
Logic App) pushes extracts out. We'll do that from Cloud Shell, and it also loads our SQL tables."
Use the extra ~5 minutes in ② and in the AI segment.

## 0:20–0:26 · Pattern ② Azure pushes in
**Do (Cloud Shell):**
```bash
python3 push_to_databricks.py --reviews-only   # path A (SQL already landed via Federation)
python3 push_to_databricks.py                  # path B (reviews + 5 SQL tables)
```
**Say while it runs:** "This runs *in Azure*. It reads the data lake and the database with Azure
credentials, then calls the Databricks Files API over HTTPS into a Unity Catalog **Volume**. It needs
no inbound firewall holes in Azure and no outbound access from Databricks."

**Do (Databricks):** Catalog Explorer → `workspace.azure_coexist` → Volumes → `landing` (files are there).
Open notebook **02** → run section A (and section B on path B).
**Say:** "`read_files` turns the landed files into Delta tables, with the source file recorded on every row."

## 0:26–0:33 · Combine and add AI (notebook 03)
1. Run cell 1 (`ai_analyze_sentiment`). **Say:** "This is a built-in SQL function, no ML team required. We score each
   distinct text once to save cost."
2. Run cell 2 (gold) and cell 3. **Say:** "Sales from **Azure SQL** joined with customer voice from
   **ADLS**: revenue at risk. Neither system could answer this alone."
3. Run cell 4 (`ai_gen`). **Say:** "An LLM proposes the next action for the top at-risk products."
4. *(Optional, 2 min)* Genie space on `gold_product_insights`: *"Which category has the most revenue at risk?"*

## 0:33–0:37 · Pattern ③ Serve results back to Azure
**Do (Cloud Shell):** `python3 consume_from_databricks.py`
**Do (Query editor):**
```sql
SELECT TOP 10 * FROM dbo.databricks_product_insights WHERE health = 'AT RISK' ORDER BY revenue DESC;
```
**Say:** "The insight is back in the Azure SQL database the business already uses. Their apps, Power BI reports,
and Excel workbooks don't change. That's coexistence: Databricks adds analytics and AI,
and Azure stays the system of record."

## 0:37–0:40 · Graduating to Azure Databricks (talk track)
| On Free Edition (today) | On Azure Databricks |
|---|---|
| Egress restricted, so Federation may be blocked | **NCC** with stable egress IPs or **private endpoints** to Azure SQL / ADLS |
| No Azure identity, so ADLS is pushed in | **Access Connector (managed identity)** → storage credential → external locations / `abfss://` directly |
| SQL auth in the connection | **Entra ID / OAuth** connections, secrets in Key Vault-backed scopes |
| Batch extract (push script) | **Lakeflow Connect SQL Server** connector (CDC / change tracking) |
| Script-based reverse ETL | **Lakebase**, Power BI native connector / publish, ADF Databricks activities |
| Email / Microsoft sign-in | **Entra ID SSO + SCIM / automatic identity management** |

**Close:** "Everything you saw is free to reproduce. The README has the full kit."

---

## Troubleshooting (keep this open)
| Symptom | Fix |
|---|---|
| 00 shows `DNS FAIL` for SQL | Wrong host in the widget. Use `SQL_HOST` from `.env` (`*.database.windows.net`) |
| 01: `Client with IP address 'x' is not allowed` | Expected in `ip-only` mode. Run `./allow_ip.sh x --24` in Cloud Shell, wait ~1 min, and re-run cell 1. Do this during the dry run |
| Federation works in notebooks but fails in the SQL editor / Genie (`FAILED_JDBC.CONNECTION`, no IP shown) | The warehouse uses another IP in the same range. Allow the /24: `./allow_ip.sh <notebook IP> --24` |
| 01: timeout / `Connection refused` | Egress blocked in this workspace → switch to path **B** |
| 01: login failed for `demoadmin` | Paste `SQL_PASSWORD` exactly (no quotes) |
| Push script: `Missing .env` or `Set DATABRICKS_HOST` | Fill the `DATABRICKS_*` values in `azure/.env` |
| Push script: pymssql login timeout | Cloud Shell IP changed → `az sql server firewall-rule create ... -n this-shell` with `curl -s https://api.ipify.org` |
| `ai_analyze_sentiment` / `ai_gen` error | Model quota hit. Re-run in a minute or show the cached result from the dry run |
| "Cannot create the resource" / runs disabled | Free Edition **daily quota exceeded**. Compute returns the next day. Rehearse the day before |
| Azure SQL free DB paused | First query wakes it (~30–60 s). Run a query in the Query editor 5 min before the demo |
