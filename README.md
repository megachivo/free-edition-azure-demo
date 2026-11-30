# Databricks Free Edition ⇄ Azure: Coexistence Demo (40 min)

A demo **anyone** can run with two free accounts:

* **Databricks Free Edition** (https://www.databricks.com/learn/free-edition). You can sign in with a Microsoft account.
* **An Azure subscription**. The Azure free account works, using the Azure SQL Database *free offer*.

It shows Databricks working **alongside** existing Azure services instead of replacing them,
using three integration patterns:

| # | Pattern | Direction | Azure service | Databricks feature | Works on Free Edition? |
|---|---|---|---|---|---|
| 1 | **Query in place** | Databricks → Azure | Azure SQL Database | Lakehouse Federation (foreign catalog) | Depends on egress. Notebook 00 tells you |
| 2 | **Azure pushes in** | Azure → Databricks | ADLS Gen2 + Azure SQL | UC Volumes + Files API + `read_files` | ✅ always (inbound HTTPS) |
| 3 | **Serve back to Azure** | Azure ← Databricks | Azure SQL Database | SQL warehouse + Statement Execution API | ✅ always (inbound HTTPS) |

In between, Databricks adds the value: it joins SQL sales with ADLS review text, then uses
`ai_analyze_sentiment` + `ai_gen` and an optional Genie space to produce a governed **gold** table.

```mermaid
flowchart LR
  subgraph Azure["Azure subscription (rg-fe-coexist-*)"]
    SQL[(Azure SQL DB<br/>AdventureWorksLT)]
    ADLS[(ADLS Gen2<br/>landing/reviews)]
    CS[Cloud Shell<br/>push / consume scripts]
  end
  subgraph DBX["Databricks Free Edition (serverless)"]
    FC[Foreign catalog<br/>azure_sql_aw]
    VOL[UC Volume<br/>azure_coexist.landing]
    BR[bronze_*] --> SV[silver_reviews<br/>ai_analyze_sentiment] --> GD[gold_product_insights<br/>ai_gen]
  end
  SQL -- "① Federation (TDS 1433, if egress allows)" --> FC --> BR
  ADLS --> CS
  SQL --> CS
  CS -- "② Files API (HTTPS in)" --> VOL --> BR
  GD -- "③ Statement API (HTTPS in)" --> CS -- "dbo.databricks_product_insights" --> SQL
```

## Why three patterns? (The honest Free Edition constraint)

Free Edition is **serverless-only and hosted on AWS**. Its outbound internet is *"restricted to a
limited set of trusted domains"* ([limitations](https://docs.databricks.com/aws/en/getting-started/free-edition-limitations)).
It has no account console, no private networking, and no Azure managed identity (Access Connector).
So:

* **Direct Federation to Azure SQL may or may not work** in a given Free Edition workspace.
  Notebook `00_connectivity_check` tests it live in 30 seconds and tells you which path to run.
* **Direct `abfss://` access to ADLS isn't available**, because there's no Azure storage credential.
  The data is pushed in from the Azure side instead (Pattern 2). That's a realistic pattern anyway:
  it's what Azure Functions / ADF / Logic Apps do.
* Patterns 2 and 3 are **inbound** calls to Databricks, so they always work. The demo never
  dead-ends.

The closing section of the runbook covers how each limit goes away on **Azure Databricks**.

## Kit contents

```
azure/
  setup.sh                    # creates RG + Azure SQL (AdventureWorksLT, free offer) + ADLS Gen2 + .env
  sqlserver.json              # ARM template for the SQL server (so it can carry tags)
  allow_ip.sh                 # allow one Free Edition egress IP (when policy blocks the open rule)
  teardown.sh                 # deletes the resource group
  make_reviews.py             # synthetic product reviews that join to AdventureWorksLT
  common.py                   # .env loader, SQL + Databricks clients
  push_to_databricks.py       # Pattern 2: ADLS + Azure SQL → UC Volume
  consume_from_databricks.py  # Pattern 3: gold table → Azure SQL
  requirements.txt
notebooks/                    # import into Free Edition
  00_connectivity_check.py
  01_query_in_place_federation.py   # Pattern 1
  02_land_bronze.sql                # Pattern 2 landing
  03_gold_and_ai.sql                # join + AI functions + Genie
  99_cleanup.sql
docs/DEMO_SCRIPT.md           # minute-by-minute 40-min runbook + talk track + troubleshooting
```

## Setup (≈15 min, do it the day before)

### 1 · Azure side (Cloud Shell, ~6 min)
1. Portal → **Cloud Shell** (Bash).
2. ```bash
   git clone https://github.com/megachivo/free-edition-azure-demo.git fe-demo && cd fe-demo/azure
   chmod +x *.sh && ./setup.sh            # LOCATION=westeurope ./setup.sh to change region
   pip install --user -r requirements.txt
   ```
   * The script tries the Azure SQL **free offer** first. If the subscription can't use it (offer already used,
     or internal/sponsored subscriptions, where Azure returns a generic `InternalServerError`), it falls back to
     **Basic** tier (about USD 5/month, prorated, until teardown). Force Basic with `FREE_LIMIT=false`.
   * Firewall: `setup.sh` always allows the IP of the shell it runs in. It then *tries* to open the
     **demo** SQL firewall to the internet, because Free Edition serverless has no fixed egress IPs.
     The data is sample data only, with a generated strong password. Many company subscriptions **deny that by
     Azure Policy**, and the script just continues in `ip-only` mode. In that case, run notebook 01 once.
     The error *"Client with IP address 'x.x.x.x' is not allowed"* shows Free Edition's egress IP.
     Then run `./allow_ip.sh x.x.x.x --24` and re-run. Use `--24`: serverless notebooks and the SQL warehouse
     leave from **different IPs in the same /24**. With only the /32, notebook queries work but SQL editor, Genie
     and dashboard queries on `azure_sql_aw` fail. Notebook 00 also prints the egress IP, so you can do this before 01. Skip the open attempt
     entirely with `OPEN_FIREWALL_FOR_FREE_EDITION=false`.
   * Org policies that require tags: every resource is tagged `owner=<your az login>` and
     `purpose=free-edition-coexistence-demo`. Override the owner with `OWNER=...`.
   * Re-running is safe. Use `SUFFIX=<same suffix> ./setup.sh` to reuse the same resource group. Your
     `DATABRICKS_*` values in `.env` are kept.

### 2 · Databricks Free Edition (~4 min)
1. Sign in (*Sign in with Microsoft* is a nice touch for Azure audiences).
2. **Settings → Developer → Access tokens → Generate** (lifetime 7 days).
3. **SQL Warehouses → Serverless Starter Warehouse** → copy the ID from the URL / Connection details.
4. Edit `azure/.env` in Cloud Shell (`code .env`) and fill `DATABRICKS_HOST` (e.g. `https://dbc-xxxx.cloud.databricks.com`),
   `DATABRICKS_TOKEN` and `DATABRICKS_WAREHOUSE_ID`.
   *Running the scripts on a laptop with the Databricks CLI?* Skip the token and use
   `DATABRICKS_CONFIG_PROFILE=<profile> python3 push_to_databricks.py` (same for `consume_from_databricks.py`).
5. **Workspace → Create → Git folder** → `https://github.com/megachivo/free-edition-azure-demo` (or **Import** each file in `notebooks/`).

### 3 · Dry run (~5 min)
* Run `00_connectivity_check` with your `SQL_HOST` / `STORAGE` values. Write down which path you got.
* Run the whole flow once: 01 (if open) → `push_to_databricks.py` → 02 → 03 → `consume_from_databricks.py`.
* Then reset with `99_cleanup.sql` (Databricks only; keep Azure running) so the live demo starts clean.
* ⚠️ Free Edition has a **daily compute quota**. If you exceed it, compute is paused until the next day.
  Don't rehearse heavily on demo day.

Then present with **[docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md)**.

## Teardown
* Databricks: run `notebooks/99_cleanup.sql`, then revoke the PAT.
* Azure: `cd azure && ./teardown.sh` (deletes the resource group).
