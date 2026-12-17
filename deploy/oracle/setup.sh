#!/usr/bin/env bash
# TransportOS server setup for an Ubuntu 22.04/24.04 VM (written for Oracle Cloud Always Free, ARM or x86).
#
# Usage (run on the server as the default "ubuntu" user):
#   curl -fsSL https://raw.githubusercontent.com/GuneshYeole07/TransportOS/main/deploy/oracle/setup.sh -o setup.sh
#   bash setup.sh --demo                                   # open on http://SERVER_IP:3000 with demo data
#   bash setup.sh --demo --tunnel-token TOKEN --url https://transportos.example.com   # HTTPS via Cloudflare Tunnel
#
# Safe to run again: it pulls the latest code and rebuilds. Demo data is loaded only on the first run
# (or when you pass --reseed, which WIPES all data).
set -euo pipefail

REPO="https://github.com/GuneshYeole07/TransportOS.git"
DIR="/opt/transportos"
DEMO=0; RESEED=0; TOKEN=""; URL=""
while [ $# -gt 0 ]; do
  case "$1" in
    --demo) DEMO=1 ;;
    --reseed) RESEED=1 ;;
    --tunnel-token) TOKEN="$2"; shift ;;
    --url) URL="$2"; shift ;;
    *) echo "Unknown option: $1"; exit 1 ;;
  esac
  shift
done

say() { printf '\n\033[1;34m==> %s\033[0m\n' "$*"; }
rand() { openssl rand -hex "$1"; }

say "Installing Docker (if missing)"
if ! command -v docker >/dev/null 2>&1; then
  curl -fsSL https://get.docker.com | sudo sh
  sudo usermod -aG docker "$USER"
fi
DOCKER="sudo docker"

say "Adding 2 GB swap (helps the first build on small servers)"
if ! swapon --show | grep -q /swapfile; then
  sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile >/dev/null && sudo swapon /swapfile
  grep -q '/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi

say "Getting the code into $DIR"
if [ -d "$DIR/.git" ]; then
  sudo git -C "$DIR" pull --ff-only
else
  sudo git clone --depth 1 "$REPO" "$DIR"
fi
sudo chown -R "$USER" "$DIR"
cd "$DIR"

FIRST_RUN=0
if [ ! -f .env ]; then
  FIRST_RUN=1
  say "Creating secrets (.env files are never committed)"
  PUBLIC_IP=$(curl -fsS https://api.ipify.org || hostname -I | awk '{print $1}')
  [ -n "$URL" ] || URL="http://${PUBLIC_IP}:3000"
  cat > .env <<EOF
POSTGRES_PASSWORD=$(rand 24)
CLOUDFLARE_TUNNEL_TOKEN=${TOKEN}
WEB_BIND=$([ -n "$TOKEN" ] && echo 127.0.0.1 || echo 0.0.0.0)
API_BIND=127.0.0.1
EOF
  cat > backend/.env <<EOF
TOS_ENV=production
TOS_SECRET_KEY=$(rand 48)
TOS_PUBLIC_BASE_URL=${URL}
TOS_COOKIE_SECURE=$(case "$URL" in https://*) echo true ;; *) echo false ;; esac)
EOF
  chmod 600 .env backend/.env
fi

if ! grep -q '^CLOUDFLARE_TUNNEL_TOKEN=.\+' .env; then
  say "Opening port 3000 in the server firewall (Oracle Ubuntu images block it by default)"
  if ! sudo iptables -C INPUT -p tcp --dport 3000 -j ACCEPT 2>/dev/null; then
    sudo iptables -I INPUT 6 -p tcp --dport 3000 -m state --state NEW -j ACCEPT
    sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -q iptables-persistent >/dev/null
    sudo netfilter-persistent save >/dev/null
  fi
fi

PROFILE=""
grep -q '^CLOUDFLARE_TUNNEL_TOKEN=.\+' .env && PROFILE="--profile tunnel"

say "Building and starting (first build takes 5-15 minutes)"
$DOCKER compose $PROFILE up -d --build

say "Waiting for the API to become healthy"
for i in $(seq 1 60); do
  if curl -fsS http://127.0.0.1:8000/healthz >/dev/null 2>&1; then break; fi
  sleep 5
done
curl -fsS http://127.0.0.1:8000/healthz >/dev/null || { echo "API did not start. Check: sudo docker compose logs api"; exit 1; }

if { [ "$DEMO" = 1 ] && [ "$FIRST_RUN" = 1 ]; } || [ "$RESEED" = 1 ]; then
  say "Loading fictional demo data"
  $DOCKER compose exec -T api python -m app.seed | tail -15
fi

URL=$(grep '^TOS_PUBLIC_BASE_URL=' backend/.env | cut -d= -f2-)
say "Done. Open: ${URL}"
echo "Logs:     cd $DIR && sudo docker compose logs -f"
echo "Update:   bash setup.sh   (pulls latest code and rebuilds)"
