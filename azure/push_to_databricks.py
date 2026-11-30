"""PATTERN 2 — Azure pushes data INTO Databricks Free Edition.

Runs on the Azure side (Cloud Shell, an Azure Function, ADF custom activity...).
Traffic is INBOUND to Databricks over HTTPS, so it works no matter how
restricted Free Edition's outbound network is.

  1. Ensures schema + volume exist in Unity Catalog     (no compute needed)
  2. Copies the reviews CSV from ADLS Gen2 -> UC Volume
  3. Extracts 5 AdventureWorksLT tables -> CSV -> UC Volume

Usage:
  python3 push_to_databricks.py              # reviews + SQL extract
  python3 push_to_databricks.py --reviews-only
"""
import argparse
import csv
import io
import time

from common import CATALOG, SCHEMA, SQL_TABLES, VOLUME, VOLUME_PATH, load_env, sql_connect, workspace


def ensure_uc_objects(w):
    from databricks.sdk.errors import AlreadyExists, ResourceAlreadyExists
    from databricks.sdk.service.catalog import VolumeType

    try:
        w.schemas.create(name=SCHEMA, catalog_name=CATALOG, comment="Free Edition <-> Azure coexistence demo")
        print(f"  created schema {CATALOG}.{SCHEMA}")
    except (AlreadyExists, ResourceAlreadyExists):
        print(f"  schema {CATALOG}.{SCHEMA} already exists")
    try:
        w.volumes.create(catalog_name=CATALOG, schema_name=SCHEMA, name=VOLUME, volume_type=VolumeType.MANAGED)
        print(f"  created volume {VOLUME_PATH}")
    except (AlreadyExists, ResourceAlreadyExists):
        print(f"  volume {VOLUME_PATH} already exists")


def push_reviews(env, w):
    from azure.storage.blob import BlobServiceClient  # pip install azure-storage-blob

    blob = BlobServiceClient.from_connection_string(env["STORAGE_CONN"]).get_blob_client(
        container=env["CONTAINER"], blob="reviews/product_reviews.csv"
    )
    data = blob.download_blob().readall()
    target = f"{VOLUME_PATH}/reviews/product_reviews.csv"
    w.files.upload(target, io.BytesIO(data), overwrite=True)
    print(f"  ADLS {env['STORAGE']}/{env['CONTAINER']}/reviews/product_reviews.csv -> {target} ({len(data):,} bytes)")


def push_sql_extract(env, w):
    conn = sql_connect(env)
    cur = conn.cursor()
    for name, query in SQL_TABLES.items():
        cur.execute(query)
        cols = [c[0] for c in cur.description]
        buf = io.StringIO()
        wr = csv.writer(buf)
        wr.writerow(cols)
        rows = cur.fetchall()
        wr.writerows(rows)
        target = f"{VOLUME_PATH}/sql_extract/{name}/{name}.csv"
        w.files.upload(target, io.BytesIO(buf.getvalue().encode("utf-8")), overwrite=True)
        print(f"  Azure SQL SalesLT.{name:<17} {len(rows):>5} rows -> {target}")
    conn.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reviews-only", action="store_true")
    args = ap.parse_args()

    env = load_env()
    w = workspace(env)
    t0 = time.time()
    print(f"Databricks: {w.config.host}  (user {w.current_user.me().user_name})")
    print("[1/3] Unity Catalog objects")
    ensure_uc_objects(w)
    print("[2/3] ADLS Gen2 -> Volume")
    push_reviews(env, w)
    if not args.reviews_only:
        print("[3/3] Azure SQL -> Volume")
        push_sql_extract(env, w)
    print(f"Done in {time.time() - t0:.1f}s. Now run notebook 02_land_bronze in Databricks.")


if __name__ == "__main__":
    main()
