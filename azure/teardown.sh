#!/usr/bin/env bash
# Deletes the whole demo resource group created by setup.sh.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck disable=SC1091
source "${HERE}/.env"
echo "About to DELETE resource group ${RG} (SQL server, database, storage account)."
read -r -p "Type the resource group name to confirm: " ans
[[ "$ans" == "$RG" ]] || { echo "Aborted."; exit 1; }
az group delete -n "$RG" --yes --no-wait
echo "Deletion started for ${RG}. Also drop the Databricks side with notebooks/99_cleanup.sql."
