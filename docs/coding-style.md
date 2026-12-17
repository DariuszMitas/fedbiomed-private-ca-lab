# Coding style (shelf life)

This lab’s Python aims for a long **shelf life**: a reader who was not in the
original chat should still understand *why* a script exists and how it runs.

## Sources we follow

1. **Fed-BioMed 6.5.1 package style** (verified in `fedbiomed/researcher:6.5.1`):
   - `SPDX-License-Identifier: Apache-2.0`;
   - module docstring, then imports, then functions;
   - `Args:` / `Returns:` where useful;
   - `# noqa` is rare upstream (~6 hits in `site-packages/fedbiomed`). We do not
     copy it as a habit.
2. **Sergen Cansiz, “Sustainable Code…”** (Medium, 2023): PEP 8, docstrings,
   typing, clear names, pinned deps, explicit license. Verbose teaching comments
   are welcome in this lab.

## Lab rules

- One happy path. In-container scripts: **no silent defaults** for certificate
  and role paths (`setdefault`, alternate CLI retries, inbox↔outbox guessing).
  Missing config → exit with a clear message. Host runners (`scripts/host/`)
  keep lab defaults (lab dir, container names, CA fingerprint) so they run
  without extra env.
- Certificate / role paths live only in `compose.yaml` and Dockerfile `ENV`.
- Lab logic = `scripts/*.py`, `docker/start_with_renewal.py`, `researcher/run_mnist.py`.
- Inherit stdio for child processes (no `/proc/1/fd/*`).
- License: Apache-2.0 (`LICENSE`).

## Verified Docker ENTRYPOINT (Fed-BioMed 6.5.1)

```text
Entrypoint=["/usr/bin/tini","--"]
Cmd=["/entrypoint-base.sh"]   # our images replace Cmd only
```

`docker image inspect` on tags 6.5.1: **tini is ENTRYPOINT** (not a guess).
