#!/usr/bin/env bash
# Allow one IP (e.g. the Free Edition egress IP shown in the notebook 01 error
# "Client with IP address 'x.x.x.x' is not allowed to access the server") on the demo SQL firewall.
#   ./allow_ip.sh 3.12.34.56          # just that IP
#   ./allow_ip.sh 3.12.34.56 --24     # its /24 — RECOMMENDED: notebooks and the SQL warehouse
#                                     # egress from different IPs in the same /24 (verified)
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck disable=SC1091
source "${HERE}/.env"
IP="${1:?usage: ./allow_ip.sh <ip> [--24]}"
START="$IP"; END="$IP"
if [[ "${2:-}" == "--24" ]]; then
  START="${IP%.*}.0"; END="${IP%.*}.255"
fi
NAME="free-edition-${START//./-}"
az sql server firewall-rule create -g "$RG" -s "$SQL_SERVER" -n "$NAME" \
  --start-ip-address "$START" --end-ip-address "$END" -o none
echo "Allowed ${START} - ${END} on ${SQL_SERVER} (rule ${NAME}). Firewall changes take up to ~1 min."
