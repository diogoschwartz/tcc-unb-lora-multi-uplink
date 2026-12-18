#!/usr/bin/env bash
set -euo pipefail

RADIOCONDA_BIN="${RADIOCONDA_BIN:-$HOME/radioconda/bin}"
export PATH="$RADIOCONDA_BIN:$PATH"

uris=(
  "ip:192.168.2.1"
  "ip:pluto.local"
)

echo "== Network interfaces with IPv4 =="
ifconfig | awk '
  /^[a-z0-9]+:/ { iface=$1; sub(":", "", iface) }
  /status:/ { status=$2 }
  /inet / { print iface, $2, "status=" status }
'

echo
echo "== IIO discovery =="
"$RADIOCONDA_BIN/iio_info" -s || true

echo
echo "== Direct URI tests =="
for uri in "${uris[@]}"; do
  echo "-- $uri"
  if "$RADIOCONDA_BIN/iio_info" -u "$uri" >/tmp/pluto_iio_check.out 2>/tmp/pluto_iio_check.err; then
    echo "OK: use pluto_uri = '$uri'"
    head -20 /tmp/pluto_iio_check.out
    exit 0
  fi
  cat /tmp/pluto_iio_check.err
done

echo
echo "No Pluto IIO context found. Check cable, power, network service/IP, and Pluto URI."
