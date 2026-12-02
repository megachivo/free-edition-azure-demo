# Databricks notebook source
# MAGIC %md
# MAGIC # 00 · Can Free Edition reach Azure? (connectivity check — 2 min)
# MAGIC
# MAGIC Free Edition runs **only serverless compute**, and outbound traffic goes through
# MAGIC Databricks' serverless egress control: *"outbound internet access is restricted to a
# MAGIC limited set of trusted domains"* ([docs](https://docs.databricks.com/aws/en/getting-started/free-edition-limitations)).
# MAGIC It is also hosted on **AWS**, so there are no Azure managed identities / Access Connectors.
# MAGIC
# MAGIC This notebook tells you, **for your workspace, today**, which demo path to run:
# MAGIC
# MAGIC | Result | Path |
# MAGIC |---|---|
# MAGIC | ✅ TCP 1433 to Azure SQL open | **Pattern 1: query in place** (Lakehouse Federation, notebook 01) **+** Patterns 2 & 3 |
# MAGIC | ❌ TCP 1433 blocked / timeout | Skip 01. **Pattern 2: Azure pushes in** (`push_to_databricks.py --with-orders`) + Pattern 3 |
# MAGIC
# MAGIC Patterns 2 and 3 are **inbound** calls to Databricks, so they work either way.

# COMMAND ----------

dbutils.widgets.text("sql_host", "sql-fe-coexist-xxxxxx.database.windows.net", "Azure SQL host")
dbutils.widgets.text("storage_account", "stfecoexistxxxxxx", "Storage account")

# COMMAND ----------

import socket, time

sql_host = dbutils.widgets.get("sql_host").strip()
storage = dbutils.widgets.get("storage_account").strip()

checks = [
    ("Azure SQL (TDS)",       sql_host, 1433),
    ("ADLS Gen2 (dfs)",       f"{storage}.dfs.core.windows.net", 443),
    ("Blob (blob)",           f"{storage}.blob.core.windows.net", 443),
    ("Entra ID login",        "login.microsoftonline.com", 443),
    ("Control: pypi.org",     "pypi.org", 443),
]

def probe(host, port, timeout=6):
    try:
        ip = socket.gethostbyname(host)
    except Exception as e:
        return ("DNS FAIL", type(e).__name__, None)
    t = time.time()
    try:
        socket.create_connection((host, port), timeout=timeout).close()
        return ("OPEN", ip, int((time.time() - t) * 1000))
    except Exception as e:
        return ("BLOCKED", f"{ip} · {type(e).__name__}", None)

rows = []
for name, host, port in checks:
    status, detail, ms = probe(host, port)
    rows.append((name, f"{host}:{port}", status, detail, ms))

display(spark.createDataFrame(rows, "check string, target string, status string, detail string, ms int"))

# Public egress IP of THIS serverless compute (allowlist it with azure/allow_ip.sh <ip> --24)
egress_ip = None
try:
    import urllib.request
    egress_ip = urllib.request.urlopen("https://api.ipify.org", timeout=6).read().decode().strip()
    print(f"Egress IP of this notebook compute: {egress_ip}  ->  ./allow_ip.sh {egress_ip} --24")
except Exception as e:
    print(f"Could not detect egress IP ({type(e).__name__}); notebook 01's firewall error will show it.")

sql_open = rows[0][2] == "OPEN"
print("\n" + ("✅ Azure SQL reachable → run notebook 01 (Federation), then Patterns 2 & 3."
              if sql_open else
              "❌ Azure SQL NOT reachable from Free Edition → skip 01; run push_to_databricks.py --with-orders in Azure Cloud Shell (Pattern 2)."))

import json
dbutils.notebook.exit(json.dumps({"sql_open": sql_open, "egress_ip": egress_ip, "checks": [dict(zip(["check","target","status","detail","ms"], r)) for r in rows]}))

# COMMAND ----------

# MAGIC %md
# MAGIC **Talk track:** an open TCP port proves there is a network path, not that a login will work.
# MAGIC If 01 then fails with *"Client with IP address 'x.x.x.x' is not allowed to access the server"*,
# MAGIC that error shows Free Edition's current egress IP (also printed above). Run `./allow_ip.sh <that IP> --24` in Cloud Shell
# MAGIC and retry. Serverless egress IPs are not fixed, which is why `setup.sh` *tries* to open the demo SQL firewall
# MAGIC (company Azure Policies often deny that). In **Azure Databricks** you would use an
# MAGIC NCC (stable IPs or private endpoints) instead. That is one of the "graduate to Azure
# MAGIC Databricks" talking points at the end.
