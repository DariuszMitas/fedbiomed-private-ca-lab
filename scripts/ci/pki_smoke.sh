#!/usr/bin/env bash
# This file is part of the fedlab_cu lab (not Fed-BioMed upstream).
# SPDX-License-Identifier: Apache-2.0
#
# PKI smoke without Fed-BioMed (CI job "pki"; also runs on a lab host).
# Uses the same step-ca image and auto-init settings as compose.yaml, in a
# throwaway container. Checks:
#   1. step-ca initialises itself on an empty volume
#   2. a one-time token gives a leaf with the configured lifetime
#   3. the same token cannot be used twice
#   4. step ca renew works while the leaf is valid (new serial, no token)
#   5. step ca renew is refused after the leaf expired
# Leaves live 1 minute here so expiry fits in a CI job (the lab uses 15m).
set -euo pipefail

IMAGE="smallstep/step-ca:${STEP_CA_IMAGE_TAG:-0.30.2}"
NAME="${PKI_SMOKE_CONTAINER:-fedlab_ci-ca}"
LEAF_DURATION="1m"

cleanup() { docker rm -f -v "$NAME" >/dev/null 2>&1 || true; }
trap cleanup EXIT
cleanup

ok() { echo "ok: $*"; }
fail() { echo "FAIL: $*" >&2; exit 1; }
in_ca() { docker exec -u step "$NAME" "$@"; }
wait_health() {
  for _ in $(seq 1 60); do
    if in_ca step ca health 2>/dev/null | grep -q '^ok'; then return 0; fi
    sleep 2
  done
  docker logs --tail 40 "$NAME" >&2
  fail "step-ca did not become healthy"
}
leaf_field() {  # field (jq path) of /tmp/leaf.crt inside the CA container
  in_ca sh -c "step certificate inspect /tmp/leaf.crt --format json | jq -r '$1'"
}
seconds_left() {
  echo $(( $(date -d "$(leaf_field .validity.end)" +%s) - $(date +%s) ))
}

echo "--- 1. start $IMAGE with an empty volume (DOCKER_STEPCA_INIT_*)"
docker run -d --name "$NAME" --label lab=fedbiomed-ca \
  -e DOCKER_STEPCA_INIT_NAME=fedlab-ci-ca \
  -e DOCKER_STEPCA_INIT_DNS_NAMES=localhost \
  -e DOCKER_STEPCA_INIT_PROVISIONER_NAME=admin \
  -e DOCKER_STEPCA_INIT_PASSWORD="$(openssl rand -base64 24)" \
  "$IMAGE" >/dev/null
wait_health
ok "step-ca initialised itself; root fingerprint $(in_ca step certificate fingerprint /home/step/certs/root_ca.crt)"

echo "--- set leaf lifetime to $LEAF_DURATION and restart the CA"
in_ca sh -c "tmp=\$(mktemp) && jq '.authority.claims = {\"minTLSCertDuration\": \"$LEAF_DURATION\", \"maxTLSCertDuration\": \"$LEAF_DURATION\", \"defaultTLSCertDuration\": \"$LEAF_DURATION\"}' /home/step/config/ca.json > \"\$tmp\" && mv \"\$tmp\" /home/step/config/ca.json"
docker restart "$NAME" >/dev/null
wait_health

echo "--- 2. enroll with a one-time token"
TOKEN=$(in_ca step ca token ci-node.lab --provisioner admin \
  --provisioner-password-file /home/step/secrets/password 2>/dev/null)
in_ca step ca certificate ci-node.lab /tmp/leaf.crt /tmp/leaf.key --token "$TOKEN" >/dev/null 2>&1 \
  || fail "enroll with a fresh token"
left=$(seconds_left)
[ "$left" -ge 30 ] && [ "$left" -le 70 ] || fail "leaf lifetime ${left}s, expected about 60s"
ok "leaf issued for ci-node.lab, ${left}s left"

echo "--- 3. reuse the same token"
if in_ca step ca certificate ci-node.lab /tmp/again.crt /tmp/again.key --token "$TOKEN" >/dev/null 2>&1; then
  fail "the CA accepted a used token"
fi
ok "used token refused"

echo "--- 4. renew while the leaf is valid (mTLS with the current leaf, no token)"
serial_before=$(leaf_field .serial_number)
in_ca step ca renew --force /tmp/leaf.crt /tmp/leaf.key >/dev/null 2>&1 || fail "renew of a valid leaf"
serial_after=$(leaf_field .serial_number)
[ "$serial_before" != "$serial_after" ] || fail "renew kept the same serial"
left=$(seconds_left)
ok "renewed: new serial, ${left}s left"

echo "--- 5. renew after expiry"
wait_s=$(( left + 5 ))
echo "waiting ${wait_s}s for the leaf to expire"
sleep "$wait_s"
if out=$(in_ca step ca renew --force /tmp/leaf.crt /tmp/leaf.key 2>&1); then
  fail "renew of an expired leaf succeeded"
fi
ok "renew after expiry refused: $(echo "$out" | grep -vE 'STEPDEBUG|^$' | head -1)"

echo "PKI SMOKE OK"
