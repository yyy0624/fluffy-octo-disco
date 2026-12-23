#!/usr/bin/env bash
# Trust the self-signed certificate for https://47.111.206.237 on Linux
set -e
CERT="$(cd "$(dirname "$0")" && pwd)/certs/plant-atlas.crt"
[ -f "$CERT" ] || { echo "Certificate not found: $CERT" >&2; exit 1; }
sudo cp "$CERT" /usr/local/share/ca-certificates/plant-atlas.crt
sudo update-ca-certificates
echo "Done. Open https://47.111.206.237 in your browser to verify the lock icon."
