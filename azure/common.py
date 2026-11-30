"""Shared helpers: load .env, open Azure SQL, open Databricks workspace client."""
import os
import pathlib

HERE = pathlib.Path(__file__).resolve().parent
CATALOG = os.environ.get("DEMO_CATALOG", "workspace")
SCHEMA = os.environ.get("DEMO_SCHEMA", "azure_coexist")
VOLUME = "landing"
VOLUME_PATH = f"/Volumes/{CATALOG}/{SCHEMA}/{VOLUME}"

# Same column lists are used by the Federation snapshot (notebook 01) so both
# paths produce identical bronze tables. ThumbNailPhoto (varbinary) is skipped.
SQL_TABLES = {
    "customer": "SELECT CustomerID, FirstName, LastName, CompanyName, EmailAddress, SalesPerson FROM SalesLT.Customer",
    "product": "SELECT ProductID, Name, ProductNumber, Color, StandardCost, ListPrice, ProductCategoryID FROM SalesLT.Product",
    "product_category": "SELECT ProductCategoryID, ParentProductCategoryID, Name FROM SalesLT.ProductCategory",
    "order_header": "SELECT SalesOrderID, OrderDate, CustomerID, SubTotal, TaxAmt, Freight, TotalDue, OnlineOrderFlag FROM SalesLT.SalesOrderHeader",
    "order_detail": "SELECT SalesOrderID, SalesOrderDetailID, OrderQty, ProductID, UnitPrice, UnitPriceDiscount, LineTotal FROM SalesLT.SalesOrderDetail",
}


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
    # Real environment variables win over the file.
    for k in list(vals):
        if os.environ.get(k):
            vals[k] = os.environ[k]
    return vals


def sql_connect(env: dict):
    import pymssql  # pip install pymssql

    return pymssql.connect(
        server=env["SQL_HOST"],
        user=env["SQL_USER"],
        password=env["SQL_PASSWORD"],
        database=env["SQL_DB"],
        port=1433,
        tds_version="7.4",
        login_timeout=30,
    )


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
