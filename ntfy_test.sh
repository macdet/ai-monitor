#!/usr/bin/env bash
cd "$(dirname "$0")"
set -a
source .env
set +a
curl -H "Authorization: Bearer $NTFY_TOKEN" \
     -d "Test von ai-monitor" \
     "$NTFY_URL/$NTFY_TOPIC"
