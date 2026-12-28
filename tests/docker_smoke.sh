#!/usr/bin/env bash
# Build and launch the actual release image on a non-default port.
set -euo pipefail
name=civicops-release-smoke
origin=http://127.0.0.1:18080
tmp="$(mktemp -d)"
cleanup() {
    docker rm -f "$name" >/dev/null 2>&1 || true
    rm -rf "$tmp"
}
trap cleanup EXIT
docker build -t civicops-release-smoke .
docker run -d --name "$name" -p 127.0.0.1:18080:18080 \
    -e PORT=18080 -e CIVIC_DISPOSABLE_DEMO=1 -e CIVIC_SECURE_COOKIE=1 \
    -e CIVIC_PUBLIC_ORIGIN=https://demo.example.test -e CIVIC_DB=/tmp/civic-demo.db \
    -e CIVIC_ADMIN_PASSWORD=fictional-admin-release-test \
    -e 'CIVIC_STAFF_ACCOUNTS={"parks-clerk":{"password":"fictional-staff-release-test","department":"parks"}}' \
    civicops-release-smoke >/dev/null
ready=0
for attempt in $(seq 1 30); do
    if curl --max-time 2 -fsS "$origin/api/health" > "$tmp/health.json" 2>/dev/null; then
        ready=1
        break
    fi
    sleep 1
done
if [ "$ready" != 1 ]; then
    docker logs "$name"
    exit 1
fi
python -c 'import json,sys; assert json.load(sys.stdin)["database"]=="ok"' < "$tmp/health.json"
curl -fsS "$origin/api/requests" -H 'Content-Type: application/json' \
    -d '{"category":"parks","description":"Fictional damaged playground"}' > "$tmp/receipt.json"
rid="$(python -c 'import json,sys; print(json.load(sys.stdin)["id"])' < "$tmp/receipt.json")"
curl -fsS "$origin/api/requests/$rid" > "$tmp/tracked.json"
python -c 'import json,sys; assert json.load(sys.stdin)["status"]=="Submitted"' < "$tmp/tracked.json"
curl -fsS -D "$tmp/login.headers" -o /dev/null "$origin/api/admin/login" \
    -H 'Origin: https://demo.example.test' -H 'Content-Type: application/json' \
    -d '{"password":"fictional-admin-release-test"}'
grep -Ei '^set-cookie:.*httponly' "$tmp/login.headers" >/dev/null
grep -Ei '^set-cookie:.*secure' "$tmp/login.headers" >/dev/null
docker exec "$name" python site_probe.py --origin http://127.0.0.1:18080 --db /tmp/civic-demo.db
if docker logs "$name" 2>&1 | grep -Fq -- "$rid"; then
    echo "Private tracking reference appeared in application container logs." >&2
    exit 1
fi
echo "Docker release smoke passed: non-default port, fictional report and receipt, secure cookie attributes, HTTP probes and no raw tracking reference in application logs."
