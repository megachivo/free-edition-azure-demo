"""PATTERN 3 — Azure consumes results FROM Databricks (reverse ETL).

Queries the gold table on the Free Edition SQL warehouse (Statement Execution
API, inbound HTTPS) and writes it into Azure SQL as dbo.databricks_product_insights,
so existing Azure apps / Power BI / Excel keep reading "their" SQL database.

Usage: python3 consume_from_databricks.py
"""
import time

from common import CATALOG, SCHEMA, load_env, sql_connect, workspace

GOLD = f"{CATALOG}.{SCHEMA}.gold_product_insights"
COLUMNS = [
    ("product_id", "INT"),
    ("product_name", "NVARCHAR(100)"),
    ("category", "NVARCHAR(100)"),
    ("units_sold", "INT"),
    ("revenue", "DECIMAL(18,2)"),
    ("review_count", "INT"),
    ("avg_rating", "DECIMAL(4,2)"),
    ("pct_negative", "DECIMAL(5,2)"),
    ("health", "NVARCHAR(20)"),
]


def pick_warehouse(w, env):
    if env.get("DATABRICKS_WAREHOUSE_ID"):
        return env["DATABRICKS_WAREHOUSE_ID"]
    whs = list(w.warehouses.list())
    if not whs:
        raise SystemExit("No SQL warehouse found in the workspace.")
    print(f"  using warehouse '{whs[0].name}' ({whs[0].id})")
    return whs[0].id


def main():
    from databricks.sdk.service.sql import StatementState

    env = load_env()
    w = workspace(env)
    wh = pick_warehouse(w, env)
    cols = ", ".join(c for c, _ in COLUMNS)
    print(f"[1/2] Reading {GOLD} from Databricks")
    resp = w.statement_execution.execute_statement(
        warehouse_id=wh, statement=f"SELECT {cols} FROM {GOLD}", wait_timeout="50s"
    )
    while resp.status.state in (StatementState.PENDING, StatementState.RUNNING):
        time.sleep(3)
        resp = w.statement_execution.get_statement(resp.statement_id)
    if resp.status.state != StatementState.SUCCEEDED:
        raise SystemExit(f"Query failed: {resp.status.error}")
    rows = resp.result.data_array or []
    print(f"  {len(rows)} rows")

    print("[2/2] Writing to Azure SQL dbo.databricks_product_insights")
    conn = sql_connect(env)
    cur = conn.cursor()
    ddl_cols = ", ".join(f"{c} {t}" for c, t in COLUMNS)
    cur.execute(
        "IF OBJECT_ID('dbo.databricks_product_insights') IS NULL "
        f"CREATE TABLE dbo.databricks_product_insights ({ddl_cols}, loaded_at DATETIME2 DEFAULT SYSUTCDATETIME())"
    )
    cur.execute("TRUNCATE TABLE dbo.databricks_product_insights")
    placeholders = ", ".join(["%s"] * len(COLUMNS))
    cur.executemany(f"INSERT INTO dbo.databricks_product_insights ({cols}) VALUES ({placeholders})", rows)
    conn.commit()
    cur.execute(
        "SELECT TOP 5 product_name, category, revenue, pct_negative, health "
        "FROM dbo.databricks_product_insights WHERE health = 'AT RISK' ORDER BY revenue DESC"
    )
    print("  Top AT RISK products now visible in Azure SQL:")
    for r in cur.fetchall():
        print(f"    {r[0]:<35} {r[1]:<20} revenue={r[2]:>10}  neg={r[3]}%  {r[4]}")
    conn.close()
    print("Done. Open the Azure portal Query editor: SELECT * FROM dbo.databricks_product_insights")


if __name__ == "__main__":
    main()
