#!/usr/bin/env bash
# Trust the self-signed certificate for https://47.111.206.237 on macOS
set -e
CERT="$(cd "$(dirname "$0")" && pwd)/certs/plant-atlas.crt"
[ -f "$CERT" ] || { echo "Certificate not found: $CERT" >&2; exit 1; }
sudo security add-trusted-cert -d -r trustRoot -k /Library/Keychains/System.keychain "$CERT"
echo "Done. Open https://47.111.206.237 in Safari/Chrome to verify the lock icon."
