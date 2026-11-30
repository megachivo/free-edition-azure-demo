#!/usr/bin/env bash
# =============================================================================
# Free Edition <-> Azure coexistence demo — Azure side setup
#
# Creates (in ONE resource group, so teardown is a single command):
#   * Azure SQL logical server + database "adventureworks" (AdventureWorksLT sample)
#     using the Azure SQL Database FREE offer (serverless, auto-pause on limit)
#   * ADLS Gen2 storage account + container "landing" with product reviews CSV
#   * A local .env file with every value the demo scripts need
#
# Run it in Azure Cloud Shell (Bash) or any shell with `az` logged in:
#   ./setup.sh                       # defaults
#   LOCATION=westeurope ./setup.sh   # pick a region
#   FREE_LIMIT=false ./setup.sh      # if your subscription already used the free offer
#
# Takes ~5-8 minutes. Cost: $0 with the free offer (else Basic tier ~ USD 5/month).
# =============================================================================
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENV_FILE="${HERE}/.env"

LOCATION="${LOCATION:-eastus2}"
FREE_LIMIT="${FREE_LIMIT:-true}"
# Free Edition runs on serverless compute with NO fixed egress IPs, so the
# SQL firewall must accept the internet for the Federation path to work.
# Sample data only. Teardown removes everything. Set to false to keep it closed
# (Federation will then fail, and you can show the push path, which always works).
OPEN_FIREWALL_FOR_FREE_EDITION="${OPEN_FIREWALL_FOR_FREE_EDITION:-true}"

# (python secrets, not `tr </dev/urandom | head`: that pipe dies on SIGPIPE under pipefail)
SUFFIX="${SUFFIX:-$(python3 -c 'import secrets,string;print("".join(secrets.choice(string.ascii_lowercase+string.digits) for _ in range(6)))')}"
RG="rg-fe-coexist-${SUFFIX}"
SQL_SERVER="sql-fe-coexist-${SUFFIX}"
SQL_DB="adventureworks"
SQL_USER="demoadmin"
SQL_PASSWORD="${SQL_PASSWORD:-Fe$(python3 -c 'import secrets,string;print("".join(secrets.choice(string.ascii_letters+string.digits) for _ in range(18)))')9!}"
STORAGE="stfecoexist${SUFFIX}"
CONTAINER="landing"
# Tags go on every resource. Many orgs enforce an "owner" tag through Azure Policy.
OWNER="${OWNER:-$(az account show --query user.name -o tsv)}"
TAGS=(purpose=free-edition-coexistence-demo "owner=${OWNER}")
TAGS_JSON="{\"purpose\":\"free-edition-coexistence-demo\",\"owner\":\"${OWNER}\"}"

echo "==> Subscription: $(az account show --query name -o tsv)"
echo "==> Region: ${LOCATION}   Suffix: ${SUFFIX}"

echo "==> [1/6] Resource group ${RG}"
az group create -n "$RG" -l "$LOCATION" --tags "${TAGS[@]}" -o none

echo "==> [2/6] SQL logical server ${SQL_SERVER}"
# ARM template instead of `az sql server create`, which cannot set tags.
az deployment group create -g "$RG" -n "sqlserver-${SUFFIX}" \
  --template-file "${HERE}/sqlserver.json" \
  --parameters serverName="$SQL_SERVER" location="$LOCATION" adminUser="$SQL_USER" \
               adminPassword="$SQL_PASSWORD" tags="$TAGS_JSON" -o none
# Clients outside Azure (Free Edition runs on AWS) use Proxy anyway; we pin it so
# only TCP 1433 is needed (Redirect would also need 11000-11999).
az sql server conn-policy update -g "$RG" -s "$SQL_SERVER" --connection-type Proxy -o none

echo "==> [3/6] SQL firewall rules"
# The shell running the push/consume scripts (Cloud Shell or laptop) gets its own IP.
# (No "Allow Azure services" 0.0.0.0 rule: it isn't needed, and many orgs deny it by policy.)
MY_IP="$(curl -s https://api.ipify.org || true)"
if [[ -n "$MY_IP" ]]; then
  az sql server firewall-rule create -g "$RG" -s "$SQL_SERVER" -n this-shell \
    --start-ip-address "$MY_IP" --end-ip-address "$MY_IP" -o none
  echo "    allowed this shell: ${MY_IP}"
fi
FIREWALL_MODE="ip-only"
if [[ "$OPEN_FIREWALL_FOR_FREE_EDITION" == "true" ]]; then
  echo "    !! Trying to open the SQL firewall to the internet for Free Edition (demo data only)"
  if az sql server firewall-rule create -g "$RG" -s "$SQL_SERVER" -n free-edition-demo \
       --start-ip-address 0.0.0.0 --end-ip-address 255.255.255.255 -o none 2>/dev/null; then
    FIREWALL_MODE="open"
  else
    echo "    -> Denied (most likely an Azure Policy in your org). That's fine: after notebook 01 shows"
    echo "       'Client with IP address x.x.x.x is not allowed', run ./allow_ip.sh x.x.x.x --24"
  fi
fi

echo "==> [4/6] Database ${SQL_DB} (AdventureWorksLT sample)"
DB_TIER="existing"
create_basic_db() {
  az sql db create -g "$RG" -s "$SQL_SERVER" -n "$SQL_DB" \
    --sample-name AdventureWorksLT --edition Basic \
    --backup-storage-redundancy Local --tags "${TAGS[@]}" -o none
  DB_TIER="Basic (~USD 5/month while it exists)"
}
if az sql db show -g "$RG" -s "$SQL_SERVER" -n "$SQL_DB" -o none 2>/dev/null; then
  echo "    database already exists, skipping"
elif [[ "$FREE_LIMIT" == "true" ]]; then
  if az sql db create -g "$RG" -s "$SQL_SERVER" -n "$SQL_DB" \
       --sample-name AdventureWorksLT \
       --edition GeneralPurpose --compute-model Serverless --family Gen5 --capacity 2 \
       --use-free-limit --free-limit-exhaustion-behavior AutoPause \
       --backup-storage-redundancy Local --tags "${TAGS[@]}" -o none; then
    DB_TIER="Free offer (serverless, auto-pause)"
  else
    # Some subscriptions (internal/sandbox/sponsored, or offer already used) can't use the
    # free offer and Azure returns a generic InternalServerError. Fall back to Basic.
    echo "    -> Free offer not available in this subscription. Falling back to Basic tier."
    create_basic_db
  fi
else
  create_basic_db
fi
echo "    database tier: ${DB_TIER}"

echo "==> [5/6] ADLS Gen2 storage ${STORAGE} + container ${CONTAINER}"
az storage account create -g "$RG" -n "$STORAGE" -l "$LOCATION" \
  --sku Standard_LRS --kind StorageV2 --hns true \
  --min-tls-version TLS1_2 --allow-blob-public-access false --tags "${TAGS[@]}" -o none
STORAGE_CONN="$(az storage account show-connection-string -g "$RG" -n "$STORAGE" --query connectionString -o tsv)"
az storage container create -n "$CONTAINER" --connection-string "$STORAGE_CONN" -o none

python3 "${HERE}/make_reviews.py" "${HERE}/product_reviews.csv"
az storage blob upload --connection-string "$STORAGE_CONN" -c "$CONTAINER" \
  -n reviews/product_reviews.csv -f "${HERE}/product_reviews.csv" --overwrite -o none

echo "==> [6/6] Writing ${ENV_FILE}"
# Keep Databricks values if .env already exists (re-runs must not wipe them)
DB_HOST=""; DB_TOKEN=""; DB_WH=""
if [[ -f "$ENV_FILE" ]]; then
  DB_HOST="$(grep -E '^DATABRICKS_HOST=' "$ENV_FILE" | cut -d= -f2- || true)"
  DB_TOKEN="$(grep -E '^DATABRICKS_TOKEN=' "$ENV_FILE" | cut -d= -f2- || true)"
  DB_WH="$(grep -E '^DATABRICKS_WAREHOUSE_ID=' "$ENV_FILE" | cut -d= -f2- || true)"
fi
umask 077
cat > "$ENV_FILE" <<EOF
# Generated by setup.sh on $(date -u +%Y-%m-%dT%H:%M:%SZ) — contains secrets, do not commit
RG=${RG}
LOCATION=${LOCATION}
SQL_SERVER=${SQL_SERVER}
SQL_HOST=${SQL_SERVER}.database.windows.net
SQL_DB=${SQL_DB}
SQL_USER=${SQL_USER}
SQL_PASSWORD='${SQL_PASSWORD}'
STORAGE=${STORAGE}
CONTAINER=${CONTAINER}
STORAGE_CONN='${STORAGE_CONN}'
# Fill these two in from your Free Edition workspace (see README step 2):
DATABRICKS_HOST=${DB_HOST}
DATABRICKS_TOKEN=${DB_TOKEN}
DATABRICKS_WAREHOUSE_ID=${DB_WH}
EOF

cat <<EOF

============================================================
 Azure side ready.
   SQL host : ${SQL_SERVER}.database.windows.net   db: ${SQL_DB}
   SQL user : ${SQL_USER}
   SQL pass : (in ${ENV_FILE})
   Storage  : ${STORAGE} / ${CONTAINER}/reviews/product_reviews.csv
   DB tier  : ${DB_TIER}
   Firewall : ${FIREWALL_MODE}  (ip-only => use ./allow_ip.sh <Free Edition IP> before notebook 01)
 Next: fill DATABRICKS_* in ${ENV_FILE}, then follow README step 3.
 Teardown when done:  ./teardown.sh   (deletes ${RG})
============================================================
EOF
