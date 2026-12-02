# Databricks Free Edition ⇄ Azure: Customer 360 Coexistence Demo (40 min)

A churn-reduction demo **anyone** can run with two free accounts. It's built on the
[dbdemos `lakehouse-retail-c360`](https://notebooks.databricks.com/demos/lakehouse-retail-c360/index.html)
dataset and pipeline, re-platformed so the data lives where it would in a real retailer: **on Azure**.

* **Databricks Free Edition** (https://www.databricks.com/learn/free-edition). You can sign in with a Microsoft account.
* **An Azure subscription**. The Azure free account works, using the Azure SQL Database *free offer*.

## The story

A retailer runs on Azure: its **ERP** writes orders to **Azure SQL**, the **CRM** exports customers to
**ADLS Gen2**, and the **app** drops clickstream events into ADLS. Nobody can see churn coming, because the
data sits in three systems. Databricks joins them, predicts churn, writes personalized retention offers with an
LLM, and hands the result **back to Azure SQL** for the CRM team. No Azure system is replaced.

| c360 source | Lives on Azure in | Reaches Databricks via | Pattern |
|---|---|---|---|
| ERP **orders** (~178K) | Azure SQL `dbo.orders` | **Lakehouse Federation**: query in place, then snapshot | ① Query in place |
| CRM **customers** (~69K, JSON) | ADLS Gen2 `landing/crm/users/` | Azure **pushes** files into a UC Volume → Auto Loader | ② Azure pushes in |
| App **events** (~178K, CSV) | ADLS Gen2 `landing/app/events/` | Azure **pushes** files into a UC Volume → Auto Loader | ② Azure pushes in |
| **Retention targets** (churn risk + AI offer) | Azure SQL `dbo.retention_targets` | Statement Execution API → Azure SQL | ③ Serve back |

```mermaid
flowchart LR
  subgraph Azure["Azure subscription (rg-fe-coexist-*)"]
    SQL[(Azure SQL · ERP<br/>dbo.orders)]
    ADLS[(ADLS Gen2<br/>crm/users · app/events)]
    CS[Cloud Shell<br/>push / consume scripts]
    RT[(Azure SQL<br/>dbo.retention_targets)]
  end
  subgraph DBX["Databricks Free Edition (serverless)"]
    FC[Foreign catalog<br/>azure_sql_erp] --> OR[orders_raw]
    VOL[UC Volume<br/>c360_azure.landing]
    subgraph SDP["Lakeflow pipeline (c360)"]
      BR[bronze] --> SV[silver + expectations] --> GD[churn_features]
    end
    GD --> ML[churn model<br/>MLflow + UC] --> TG[retention_targets<br/>ai_query offers]
  end
  SQL -- "① Federation (TDS 1433)" --> FC
  OR --> BR
  ADLS --> CS -- "② Files API (HTTPS in)" --> VOL --> BR
  TG -- "③ Statement API (HTTPS in)" --> CS --> RT
```

## Why three patterns? (The honest Free Edition constraint)

Free Edition is **serverless-only and hosted on AWS**. Its outbound internet *"is restricted to a limited set of
trusted domains"* ([limitations](https://docs.databricks.com/aws/en/getting-started/free-edition-limitations)), and it has
no Azure managed identity (Access Connector), private networking or account console.

* **Federation to Azure SQL works when egress allows it.** We verified it on a Free Edition workspace. Some
  accounts are more restricted, so notebook `00_connectivity_check` tests it in about 15 seconds.
  If it's blocked, `push_to_databricks.py --with-orders` delivers the same `orders_raw` table, and everything
  downstream is identical.
* **Direct `abfss://` access to ADLS isn't possible** (no Azure credential), so Azure pushes the files in. That's
  what Azure Functions, ADF or Logic Apps do in real life.
* Patterns ② and ③ are **inbound** HTTPS calls to Databricks, so they always work.

## Kit contents

```
azure/
  setup.sh                    # RG + Azure SQL server/db + ADLS Gen2 + .env (policy-friendly: tags, no open-firewall dependency)
  sqlserver.json              # ARM template for the SQL server (so it can carry tags)
  seed_c360.py                # downloads the dbdemos c360 dataset → orders into Azure SQL, users+events into ADLS
  push_to_databricks.py       # Pattern ②: ADLS → UC Volume (--batch 1|2 for the incremental demo; --with-orders fallback)
  consume_from_databricks.py  # Pattern ③: retention_targets → Azure SQL
  allow_ip.sh                 # allow Free Edition's egress /24 on the SQL firewall (when policy blocks the open rule)
  teardown.sh                 # deletes the resource group
  common.py, requirements.txt
pipeline/transformations/     # Lakeflow (SDP) SQL adapted from dbdemos c360: 01-bronze, 02-silver, 03-gold
notebooks/
  00_connectivity_check.py    # can Free Edition reach Azure? prints its egress IP
  01_federation_erp_orders.py # Pattern ①: foreign catalog on Azure SQL, live query, snapshot
  02_run_c360_pipeline.py     # creates/updates + runs the pipeline; row counts + data-quality results
  03_churn_ml_and_ai.py       # churn model (MLflow/UC), scoring, AI-written retention offers
  99_cleanup.py
docs/DEMO_SCRIPT.md           # minute-by-minute 40-min runbook + talk track + troubleshooting
```

## Setup (≈20 min, do it the day before)

### 1 · Azure side (Cloud Shell, ~10 min)
1. Portal → **Cloud Shell** (Bash).
2. ```bash
   git clone https://github.com/megachivo/free-edition-azure-demo.git fe-demo && cd fe-demo/azure
   chmod +x *.sh && ./setup.sh                       # ~5 min · LOCATION=westeurope ./setup.sh to change region
   pip install --user -r requirements.txt
   python3 seed_c360.py                              # ~3 min · loads the c360 data into Azure SQL + ADLS
   ```
   * The script tries the Azure SQL **free offer** first. If the subscription can't use it (offer already used,
     or internal/sponsored subscriptions, where Azure returns a generic `InternalServerError`), it falls back to
     **Basic** tier (about USD 5/month, prorated, until teardown). Force Basic with `FREE_LIMIT=false`.
   * Firewall: `setup.sh` allows the IP of the shell it runs in and *tries* to open the demo SQL firewall to the
     internet (Free Edition serverless has no fixed egress IPs). The data is demo data only, with a generated strong
     password. Many company subscriptions **deny that by Azure Policy**, and the script continues in `ip-only` mode.
     Then run notebook 00, which prints Free Edition's egress IP, and **`./allow_ip.sh <ip> --24`**. Use the /24:
     serverless notebooks and the SQL warehouse leave from different IPs in the same /24, and they rotate.
   * Org policies that require tags: every resource is tagged `owner=<your az login>` and
     `purpose=free-edition-coexistence-demo` (override with `OWNER=...`).
   * Re-running is safe: `SUFFIX=<same suffix> ./setup.sh` reuses the resource group and keeps `DATABRICKS_*` in `.env`.

### 2 · Databricks Free Edition (~5 min)
1. Sign in (*Sign in with Microsoft* is a nice touch for Azure audiences).
2. **Workspace → Create → Git folder** → `https://github.com/megachivo/free-edition-azure-demo`.
3. **Settings → Developer → Access tokens → Generate** (lifetime 7 days). **SQL Warehouses → Serverless Starter
   Warehouse** → copy its ID.
4. In Cloud Shell, `code .env` and fill `DATABRICKS_HOST` (e.g. `https://dbc-xxxx.cloud.databricks.com`),
   `DATABRICKS_TOKEN` and `DATABRICKS_WAREHOUSE_ID`.
   *Laptop with the Databricks CLI?* Skip the token: `DATABRICKS_CONFIG_PROFILE=<profile> python3 push_to_databricks.py`.
5. Optional but recommended: store the SQL password as a secret so notebook 01's password widget can stay blank:
   `databricks secrets create-scope fe-azure-demo && databricks secrets put-secret fe-azure-demo sql_password`.

### 3 · Dry run (~6 min)
Run the whole flow once: 00 → (`allow_ip.sh` if needed) → 01 → `push --batch 1` → 02 → `push --batch 2` → 02 → 03 →
`consume`. We measured about **5 minutes end to end** on Free Edition. Then reset with `notebooks/99_cleanup.py`
(Databricks only; keep Azure running) so the live demo starts clean.

⚠️ Free Edition has a **daily compute quota**. If you exceed it, compute pauses until the next day. Don't rehearse
repeatedly on demo day.

Then present with **[docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md)**.

## Teardown
* Databricks: run `notebooks/99_cleanup.py`, then revoke the PAT.
* Azure: `cd azure && ./teardown.sh` (deletes the resource group).

## Verified
End to end on a Databricks Free Edition workspace (AWS us-east-2) + Azure SQL Basic + ADLS Gen2 (eastus2), 2026-12-02:
Federation and fallback paths, incremental Auto Loader, data-quality expectations (≈7K bad orders dropped),
churn model registered in UC (`@prod`), localized `ai_query` messages, serve-back to Azure SQL.

## Credits & license
Dataset and pipeline logic adapted from [dbdemos](https://github.com/databricks-demos/dbdemos-notebooks)
`lakehouse-retail-c360`, © Databricks, Inc., used under the DB license (for use with Databricks Services).
The dataset is downloaded at setup time from
[databricks-demos/dbdemos-dataset](https://github.com/databricks-demos/dbdemos-dataset) and not redistributed here.
Earlier AdventureWorksLT version of this kit: tag [`v1-adventureworks`](https://github.com/megachivo/free-edition-azure-demo/tree/v1-adventureworks).
