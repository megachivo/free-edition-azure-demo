"""PATTERN 3: Azure consumes results FROM Databricks (reverse ETL).

Reads workspace.c360_azure.retention_targets from the Free Edition SQL warehouse
(Statement Execution API, inbound HTTPS) and writes it to Azure SQL dbo.retention_targets.
The CRM / marketing apps and Power BI reports already connected to Azure SQL can then act on it.

Usage: python3 consume_from_databricks.py
"""
import time

from common import CATALOG, SCHEMA, insert_batched, load_env, sql_connect, workspace

SOURCE = f"{CATALOG}.{SCHEMA}.retention_targets"
COLUMNS = [
    ("user_id", "NVARCHAR(36)"), ("firstname", "NVARCHAR(100)"), ("lastname", "NVARCHAR(100)"),
    ("country", "NVARCHAR(20)"), ("canal", "NVARCHAR(20)"), ("order_count", "INT"),
    ("total_amount", "DECIMAL(12,2)"), ("days_since_last_activity", "INT"),
    ("churn_probability", "DECIMAL(6,4)"), ("offer_tier", "NVARCHAR(10)"),
    ("retention_message", "NVARCHAR(MAX)"),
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
    casts = {"order_count": "INT", "days_since_last_activity": "INT", "total_amount": "DECIMAL(12,2)",
             "churn_probability": "DECIMAL(6,4)"}
    select = ", ".join(f"CAST({c} AS {casts[c]}) AS {c}" if c in casts else c for c, _ in COLUMNS)
    print(f"[1/2] Reading {SOURCE} from Databricks")
    resp = w.statement_execution.execute_statement(warehouse_id=wh, statement=f"SELECT {select} FROM {SOURCE}",
                                                   wait_timeout="50s")
    while resp.status.state in (StatementState.PENDING, StatementState.RUNNING):
        time.sleep(3)
        resp = w.statement_execution.get_statement(resp.statement_id)
    if resp.status.state != StatementState.SUCCEEDED:
        raise SystemExit(f"Query failed: {resp.status.error}")
    rows = [tuple(r) for r in (resp.result.data_array or [])]
    print(f"  {len(rows)} rows")

    print("[2/2] Writing to Azure SQL dbo.retention_targets")
    conn = sql_connect(env)
    cur = conn.cursor()
    ddl = ", ".join(f"{c} {t}" for c, t in COLUMNS)
    cur.execute("IF OBJECT_ID('dbo.retention_targets') IS NOT NULL DROP TABLE dbo.retention_targets")
    cur.execute(f"CREATE TABLE dbo.retention_targets ({ddl}, loaded_at DATETIME2 DEFAULT SYSUTCDATETIME())")
    insert_batched(cur, "dbo.retention_targets", [c for c, _ in COLUMNS], rows)
    conn.commit()
    cur.execute("SELECT TOP 5 firstname, lastname, offer_tier, total_amount, LEFT(retention_message, 90) "
                "FROM dbo.retention_targets WHERE retention_message IS NOT NULL ORDER BY total_amount DESC")
    print("  Top retention targets now in Azure SQL:")
    for r in cur.fetchall():
        print(f"    {r[0]} {r[1]:<14} {r[2]:<6} ${r[3]:>8}  \"{r[4]}...\"")
    conn.close()
    print("Done. Azure portal Query editor: SELECT * FROM dbo.retention_targets ORDER BY total_amount DESC")


if __name__ == "__main__":
    main()
