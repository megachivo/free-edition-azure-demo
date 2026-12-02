"""Shared helpers: load .env, open Azure SQL, open Databricks workspace client."""
import os
import pathlib

HERE = pathlib.Path(__file__).resolve().parent
CATALOG = os.environ.get("DEMO_CATALOG", "workspace")
SCHEMA = os.environ.get("DEMO_SCHEMA", "c360_azure")
VOLUME = "landing"
VOLUME_PATH = f"/Volumes/{CATALOG}/{SCHEMA}/{VOLUME}"

# Where each c360 source lives on the Azure side
ADLS_USERS_PREFIX = "crm/users/"      # CRM export (JSON)
ADLS_EVENTS_PREFIX = "app/events/"    # app / clickstream events (CSV), e.g. Event Hubs capture
SQL_ORDERS_TABLE = "dbo.orders"       # ERP orders (Azure SQL)


def load_env() -> dict:
    env_file = HERE / ".env"
    if not env_file.exists():
        raise SystemExit(f"Missing {env_file}. Run ./setup.sh first.")
    vals = {}
    for line in env_file.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        vals[k.strip()] = v.strip().strip("'").strip('"')
    for k in list(vals):  # real environment variables win over the file
        if os.environ.get(k):
            vals[k] = os.environ[k]
    return vals


def sql_connect(env: dict):
    import pymssql  # pip install pymssql

    return pymssql.connect(
        server=env["SQL_HOST"], user=env["SQL_USER"], password=env["SQL_PASSWORD"],
        database=env["SQL_DB"], port=1433, tds_version="7.4", login_timeout=30,
    )


def blob_container(env: dict):
    from azure.storage.blob import BlobServiceClient  # pip install azure-storage-blob

    return BlobServiceClient.from_connection_string(env["STORAGE_CONN"]).get_container_client(env["CONTAINER"])


def workspace(env: dict):
    from databricks.sdk import WorkspaceClient  # pip install databricks-sdk

    # Laptop users can reuse a Databricks CLI profile instead of pasting a token:
    #   DATABRICKS_CONFIG_PROFILE=my-free-edition python3 push_to_databricks.py
    profile = os.environ.get("DATABRICKS_CONFIG_PROFILE")
    if profile:
        return WorkspaceClient(profile=profile)
    host, token = env.get("DATABRICKS_HOST"), env.get("DATABRICKS_TOKEN")
    if not host or not token:
        raise SystemExit("Set DATABRICKS_HOST and DATABRICKS_TOKEN in azure/.env (README step 2), "
                         "or DATABRICKS_CONFIG_PROFILE=<cli profile>.")
    return WorkspaceClient(host=host, token=token)


def insert_batched(cur, table: str, cols: list, rows: list, batch: int = 0):
    """Multi-row INSERT (SQL Server allows <=2100 params and <=1000 rows per statement).
    ~50x faster than executemany on small (Basic / 5 DTU) databases."""
    batch = batch or max(1, min(1000, 2000 // len(cols)))
    collist = ", ".join(cols)
    for i in range(0, len(rows), batch):
        chunk = rows[i:i + batch]
        values = ", ".join(["(" + ", ".join(["%s"] * len(cols)) + ")"] * len(chunk))
        cur.execute(f"INSERT INTO {table} ({collist}) VALUES {values}", tuple(v for r in chunk for v in r))
