"""PATTERN 2: Azure pushes data INTO Databricks Free Edition.

Runs on the Azure side (Cloud Shell, an Azure Function, an ADF custom activity, ...).
Traffic is INBOUND to Databricks over HTTPS, so it works however restricted
Free Edition's outbound network is.

  1. Ensures schema + volume exist in Unity Catalog          (no compute needed)
  2. Copies CRM users (JSON) + app events (CSV) from ADLS Gen2 -> UC Volume
     (the Lakeflow pipeline then ingests them incrementally with Auto Loader)
  3. --with-orders: also extracts ERP orders from Azure SQL -> UC Volume
     (fallback when Federation is blocked)

Usage:
  python3 push_to_databricks.py                 # all CRM + app files
  python3 push_to_databricks.py --batch 1       # first half of the files  (demo: initial load)
  python3 push_to_databricks.py --batch 2       # second half              (demo: incremental load)
  python3 push_to_databricks.py --with-orders   # + Azure SQL orders extract (Federation blocked)
"""
import argparse
import concurrent.futures as cf
import csv
import io
import time

from common import (ADLS_EVENTS_PREFIX, ADLS_USERS_PREFIX, CATALOG, SCHEMA, SQL_ORDERS_TABLE, VOLUME,
                    VOLUME_PATH, blob_container, load_env, sql_connect, workspace)


def ensure_uc_objects(w):
    from databricks.sdk.errors import NotFound
    from databricks.sdk.service.catalog import VolumeType

    # get-then-create: "already exists" comes back as BadRequest, not AlreadyExists
    try:
        w.schemas.get(f"{CATALOG}.{SCHEMA}")
        print(f"  schema {CATALOG}.{SCHEMA} already exists")
    except NotFound:
        w.schemas.create(name=SCHEMA, catalog_name=CATALOG,
                         comment="Free Edition <-> Azure coexistence demo (c360 retail churn)")
        print(f"  created schema {CATALOG}.{SCHEMA}")
    try:
        w.volumes.read(f"{CATALOG}.{SCHEMA}.{VOLUME}")
        print(f"  volume {VOLUME_PATH} already exists")
    except NotFound:
        w.volumes.create(catalog_name=CATALOG, schema_name=SCHEMA, name=VOLUME, volume_type=VolumeType.MANAGED)
        print(f"  created volume {VOLUME_PATH}")


def pick(names, batch):
    names = sorted(names)
    half = len(names) // 2
    return names if batch == 0 else (names[:half] if batch == 1 else names[half:])


def copy_prefix(env, w, prefix, target_dir, batch):
    cc = blob_container(env)
    names = pick([b.name for b in cc.list_blobs(name_starts_with=prefix)], batch)

    def copy(name):
        data = cc.download_blob(name).readall()
        w.files.upload(f"{target_dir}/{name.rsplit('/', 1)[-1]}", io.BytesIO(data), overwrite=True)
        return len(data)

    with cf.ThreadPoolExecutor(8) as ex:
        total = sum(ex.map(copy, names))
    print(f"  ADLS {prefix:<12} {len(names):>3} files ({total / 1e6:5.1f} MB) -> {target_dir}")


def push_orders_extract(env, w):
    conn = sql_connect(env)
    cur = conn.cursor()
    cur.execute(f"SELECT order_id, user_id, transaction_date, item_count, amount FROM {SQL_ORDERS_TABLE}")
    buf = io.StringIO()
    wr = csv.writer(buf)
    wr.writerow([c[0] for c in cur.description])
    n = 0
    for row in cur:
        wr.writerow(row)
        n += 1
    conn.close()
    target = f"{VOLUME_PATH}/orders_extract/orders.csv"
    w.files.upload(target, io.BytesIO(buf.getvalue().encode("utf-8")), overwrite=True)
    print(f"  Azure SQL {SQL_ORDERS_TABLE}: {n:,} rows -> {target}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--batch", type=int, choices=[0, 1, 2], default=0, help="0=all, 1=first half, 2=second half")
    ap.add_argument("--with-orders", action="store_true", help="also extract Azure SQL orders (Federation fallback)")
    args = ap.parse_args()

    env = load_env()
    w = workspace(env)
    t0 = time.time()
    print(f"Databricks: {w.config.host}  (user {w.current_user.me().user_name})")
    print("[1/3] Unity Catalog objects")
    ensure_uc_objects(w)
    print(f"[2/3] ADLS Gen2 -> Volume (batch {args.batch or 'all'})")
    copy_prefix(env, w, ADLS_USERS_PREFIX, f"{VOLUME_PATH}/users", args.batch)
    copy_prefix(env, w, ADLS_EVENTS_PREFIX, f"{VOLUME_PATH}/events", args.batch)
    if args.with_orders:
        print("[3/3] Azure SQL orders -> Volume (Federation fallback)")
        push_orders_extract(env, w)
    print(f"Done in {time.time() - t0:.1f}s. Next: notebook 02_run_c360_pipeline.")


if __name__ == "__main__":
    main()
