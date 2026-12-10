#!/usr/bin/env bash
# Keeps `flyctl proxy` to the Fly database open on localhost:<port>. Run by
# launchd (scripts/launchd/com.politmus.fly-db-proxy.plist, installed with
# scripts/install_mac_mini_jobs.sh), which starts it again whenever it exits.
#
# It signs in with FLY_DB_PROXY_TOKEN from the repo's .env when that's set: a
# deploy token limited to the database app, so the proxy doesn't stop working
# when someone's `fly auth login` session expires. Without it, flyctl falls
# back to that login.
#
#   fly tokens create deploy -a politmus-db-2 -n mac-mini-db-proxy -x 8760h
#
# The token is read fresh on every start, so after changing it in .env run
# `launchctl kickstart -k gui/$(id -u)/com.politmus.fly-db-proxy`.
#
#   ./scripts/fly_db_proxy.sh [local port]    default 5432

set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
DB_APP=politmus-db-2
PORT="${1:-5432}"

# Only this one line is read from .env, and it's never run as shell. Quotes
# around the value are dropped; the token itself contains spaces and commas.
token=
if [ -f "$REPO_ROOT/.env" ]; then
    token=$(grep -E '^FLY_DB_PROXY_TOKEN=' "$REPO_ROOT/.env" | tail -1 | cut -d= -f2-)
    token=${token#\"}; token=${token%\"}
    token=${token#\'}; token=${token%\'}
fi

if [ -n "$token" ]; then
    export FLY_API_TOKEN="$token"
    echo "$(date '+%F %T') proxy to $DB_APP on port $PORT, signed in with FLY_DB_PROXY_TOKEN"
else
    unset FLY_API_TOKEN
    echo "$(date '+%F %T') proxy to $DB_APP on port $PORT, signed in with fly auth login (FLY_DB_PROXY_TOKEN isn't set in .env)"
fi
exec flyctl proxy "$PORT:5432" -a "$DB_APP"
