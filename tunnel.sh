#!/usr/bin/env bash
# Publishes the running Quiz App on a public URL using Cloudflare Tunnel.
#
#   1. Start the app first:  ./start.sh
#   2. Then in a second terminal:  ./tunnel.sh
#
# cloudflared is a single downloaded binary, not a package install:
#   https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/
#
# QUICK TUNNEL (random *.trycloudflare.com address, no account needed):
PORT="${1:-8000}"
if ! command -v cloudflared >/dev/null 2>&1; then
  echo "cloudflared not found. Download it from:"
  echo "  https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/"
  exit 1
fi
echo "Opening a public tunnel to http://localhost:$PORT ..."
cloudflared tunnel --url "http://localhost:$PORT"

# NAMED TUNNEL on your own domain (run these once, then use the block below instead):
#   cloudflared tunnel login
#   cloudflared tunnel create quizapp
#   cloudflared tunnel route dns quizapp quiz.yourdomain.com
#   cloudflared tunnel run --url http://localhost:8000 quizapp
