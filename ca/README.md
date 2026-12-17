# step-ca templates

No private keys, passwords or live one-time tokens in git. The provisioner and CA key password is a random value that `scripts/host/start_lab.py` writes to `secrets/password` (gitignored) on first start.

Runtime data lives in the Docker volume `fedlab_cu-ca` (`/home/step` in `fedlab_cu-ca`).

On an empty volume the step-ca image initializes the CA itself from the `DOCKER_STEPCA_INIT_*` values in `compose.yaml` (the password comes from `secrets/password`). `scripts/host/start_lab.py` then sets the TLS leaf lifetime to 15 minutes in `/home/step/config/ca.json` inside that volume. The first CA of the Stage 5 run was initialized by hand (see `docs/reports/stage-5-e2.md`).
