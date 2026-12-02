"""Seed the Azure side with the dbdemos 'lakehouse-retail-c360' dataset.

Simulates a retailer's existing Azure estate:
  * ERP orders          -> Azure SQL table dbo.orders              (~178K rows)
  * CRM customer export -> ADLS Gen2  landing/crm/users/*.json     (~69K customers, with churn label)
  * App events          -> ADLS Gen2  landing/app/events/*.csv     (~178K events)

Data source: https://github.com/databricks-demos/dbdemos-dataset (retail/c360), the same data
dbdemos.install('lakehouse-retail-c360') uses. It is downloaded at runtime into azure/.cache/.

Usage: python3 seed_c360.py            # ~3 min (download + upload + ~90s SQL bulk load on Basic tier)
"""
import concurrent.futures as cf
import json
import pathlib
import time
import urllib.request
from datetime import datetime

from common import (ADLS_EVENTS_PREFIX, ADLS_USERS_PREFIX, HERE, SQL_ORDERS_TABLE, blob_container,
                    insert_batched, load_env, sql_connect)

GITHUB_API = "https://api.github.com/repos/databricks-demos/dbdemos-dataset/contents/retail/c360/{}"
CACHE = HERE / ".cache" / "c360"
SOURCES = ["users", "orders", "events"]


def download(source: str) -> list:
    dest = CACHE / source
    dest.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(GITHUB_API.format(source), headers={"User-Agent": "fe-azure-demo"})
    listing = json.load(urllib.request.urlopen(req, timeout=60))
    files = [f for f in listing if f["type"] == "file" and not f["name"].startswith(("_", "."))]

    def fetch(f):
        p = dest / f["name"]
        if not p.exists() or p.stat().st_size != f["size"]:
            urllib.request.urlretrieve(f["download_url"], p)
        return p

    with cf.ThreadPoolExecutor(8) as ex:
        paths = sorted(ex.map(fetch, files))
    print(f"  {source:<7} {len(paths):>3} files  {sum(p.stat().st_size for p in paths) / 1e6:5.1f} MB")
    return paths


def upload_to_adls(env, paths, prefix):
    cc = blob_container(env)

    def up(p):
        with open(p, "rb") as fh:
            cc.upload_blob(prefix + p.name, fh, overwrite=True)

    with cf.ThreadPoolExecutor(8) as ex:
        list(ex.map(up, paths))
    print(f"  {len(paths)} files -> {env['STORAGE']}/{env['CONTAINER']}/{prefix}")


def to_dt(s):
    return datetime.strptime(s, "%m-%d-%Y %H:%M:%S") if s else None


def load_orders(env, paths):
    rows = []
    for p in paths:
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                o = json.loads(line)
                rows.append((o.get("id"), o.get("user_id"), to_dt(o.get("transaction_date")),
                             int(o["item_count"]) if o.get("item_count") is not None else None,
                             o.get("amount")))
    conn = sql_connect(env)
    cur = conn.cursor()
    cur.execute(f"IF OBJECT_ID('{SQL_ORDERS_TABLE}') IS NOT NULL DROP TABLE {SQL_ORDERS_TABLE}")
    cur.execute(f"""CREATE TABLE {SQL_ORDERS_TABLE} (
        order_id NVARCHAR(36) NULL, user_id NVARCHAR(36) NULL, transaction_date DATETIME2(0) NULL,
        item_count INT NULL, amount DECIMAL(10,2) NULL)""")
    t = time.time()
    conn.commit()
    try:  # TDS bulk copy: ~5x faster than INSERTs on a Basic (5 DTU) database
        conn.bulk_copy(SQL_ORDERS_TABLE, rows, batch_size=5000)
    except AttributeError:  # very old pymssql
        insert_batched(cur, SQL_ORDERS_TABLE, ["order_id", "user_id", "transaction_date", "item_count", "amount"], rows)
    cur.execute(f"CREATE INDEX ix_orders_user ON {SQL_ORDERS_TABLE}(user_id)")
    conn.commit()
    cur.execute(f"SELECT COUNT(*), SUM(amount), MIN(transaction_date), MAX(transaction_date) FROM {SQL_ORDERS_TABLE}")
    n, total, lo, hi = cur.fetchone()
    conn.close()
    print(f"  Azure SQL {SQL_ORDERS_TABLE}: {n:,} rows, revenue {total:,.0f}, {lo:%Y-%m-%d}..{hi:%Y-%m-%d} "
          f"(loaded in {time.time() - t:.0f}s)")


def main():
    env = load_env()
    t0 = time.time()
    print("[1/3] Downloading c360 dataset from github.com/databricks-demos/dbdemos-dataset")
    data = {s: download(s) for s in SOURCES}
    print("[2/3] CRM users + app events -> ADLS Gen2")
    upload_to_adls(env, data["users"], ADLS_USERS_PREFIX)
    upload_to_adls(env, data["events"], ADLS_EVENTS_PREFIX)
    print("[3/3] ERP orders -> Azure SQL")
    load_orders(env, data["orders"])
    print(f"Azure estate seeded in {time.time() - t0:.0f}s.")


if __name__ == "__main__":
    main()
