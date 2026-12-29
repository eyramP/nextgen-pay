#!/bin/bash
# Opens the web app to phones on the same Wi-Fi. make down or make build closes it.
# Finds this computer's address, or takes it: make phone ip=192.168.1.20
set -euo pipefail
cd "$(dirname "$0")"

# This computer's own addresses on private networks
addresses() {
  if [ "$(uname)" = Darwin ]; then
    # Only Wi-Fi and cable, because the default route can be a VPN
    for port in $(ifconfig -l | tr ' ' '\n' | grep '^en'); do
      ipconfig getifaddr "$port" || true
    done
  else
    hostname -I | tr ' ' '\n'
  fi | grep -E '^(10|192\.168|172\.(1[6-9]|2[0-9]|3[01]))\.' || true
}

found=$(addresses)
export PHONE_IP=${1:-${found%%$'\n'*}}
# Checked first, because Docker stops the web app before it notices a wrong address
if [ -z "$PHONE_IP" ] || ! grep -qxF "$PHONE_IP" <<<"$found"; then
  echo "This computer's Wi-Fi address isn't '$PHONE_IP'. Found: ${found:-none, so connect to the Wi-Fi}" >&2
  exit 1
fi

docker compose -f local.yml -f phone.yml up -d
echo "Waiting for the app…"
for _ in $(seq 60); do
  if curl -s -o /dev/null -m 5 "http://$PHONE_IP:3000/login"; then
    echo
    echo "Open on a phone on the same Wi-Fi:  http://$PHONE_IP:3000"
    echo "Anyone on this Wi-Fi can open it. Close it with: make down"
    exit
  fi
  sleep 1
done
echo "The app didn't start. See: make logs" >&2
exit 1
