# Host runners — how to reproduce the experiments

One script = one deliberate step. You compose them in the order below.  
`_lib.py` is a library only — **do not run it by itself**.

Logs land in: `docs/reports/artifacts/`.

---

## Story order: what each step answers

| Step | Question |
|---|---|
| **E1** | Does federation work on ordinary long-lived Fed-BioMed certs + mutual TLS? |
| **E2** | Does the same work when certs come from **our private CA**, but only for **15 minutes**? |
| **E2b** | When the cert has **already expired**: can we recover with a **new invite (token) + new cert**, without magic? |
| **E2c** | If training is **already running** and the on-disk cert expires mid-job — does the session die or survive? |
| **E2d** | After renewing the cert on disk: does the **next** train pick up the new cert **without** recreating the researcher? |
| **E3a** | Can we renew at **half life** (~7–8 min), push the public key to peers over the network, and train immediately? |
| **E5a** | Hospital B was offline longer than the leaf lived — how does it come back? |
| **E5b** | All certs died at once — how do we rebuild the whole cluster? |
| **E6** | What can an **approved** training plan do on the node that runs it, and what does a closed network change? |

E4 is **out of scope** for this lab. E6 here is the training-plan probe, added after the first write-up (the specification's original E6, a root-trust probe, was not done).

---

## Before you start (once per clone)

Run every command from the repository root (the directory `git clone` created). The scripts find the lab directory from their own path.

```bash
python3 scripts/host/start_lab.py
```

`start_lab.py` generates a random provisioner password into `secrets/password` (gitignored) on its first run, then builds and starts the containers. The host scripts read that file; no `export` is needed. To use your own value, set `FEDLAB_PROV_PASSWORD` before the first `start_lab.py`. On an empty `fedlab_cu-ca` volume, step-ca initializes itself. The script sets the leaf lifetime to 15 minutes and prints the root CA fingerprint.

| What | Value | Why |
|---|---|---|
| Provisioner | `admin`, password in `secrets/password` | minting one-time CA tokens |
| CA key password | same file | step-ca start |
| Root CA fingerprint | printed by `start_lab.py`; new for every fresh CA volume | trust the CA at enroll |

The host scripts read the fingerprint from the CA container. Set `FINGERPRINT=…` to pass the out-of-band value explicitly instead.

GPU: used automatically when `nvidia-smi` works and Docker has the `nvidia` runtime. Without a GPU, short trains run on CPU, capped at 100 batches per round. Force the choice with `FEDLAB_GPU=1` or `FEDLAB_GPU=0`.

---

## Shared steps (used by many experiments)

Always first: repository root + password (section above).

| Plain English | Command |
|---|---|
| Wipe researcher and hospital disks (CA stays) | `RESET_LAB_I_MEAN_IT=1 python3 scripts/host/reset_lab_baseline.py` |
| **How long certs still live** (R / A / B) | `python3 scripts/host/show_cert_ttl.py` |
| Set hospital display names (Hospital A / B) | `python3 scripts/host/set_node_names.py` |
| Send training plan for approval | `python3 scripts/host/request_training_plan.py` |
| Approve plan quickly (script) | `python3 scripts/host/approve_training_plan.py` |
| Or approve in the browser | GUI `http://127.0.0.1:18485` and `:18486` |
| Short MNIST train | `FEDLAB_CONTACT_RENEW=0` or `1` + `python3 scripts/host/run_short_train.py` |

### How long is the cert still valid? (also during E2c)

You can run this in a **second terminal** during a long train — it only reads dates:

```bash
python3 scripts/host/show_cert_ttl.py
```

Or manually (researcher):

```bash
docker exec -u fedbiomed fedlab_cu-researcher \
  openssl x509 -in /fbm-researcher/pki/me.crt -noout -dates
```

Hospital A / B — same command, container `fedlab_cu-hospital-a` or `-b`, path `/fbm-node/pki/me.crt`.

Without an approved plan, training **will not start**. After a volume reset, send and approve the plan again.

---

## E1 — first “plain” Fed-BioMed (long-lived certs)

**Why:** Show that we can connect the researcher to two hospitals on **built-in** FBM certificates, with mutual TLS, and run a short train. Baseline — still **without** the short-lived CA.

**Flow:** reset (optional) → set certs and mTLS → send plan → approve → train.

```bash

RESET_LAB_I_MEAN_IT=1 python3 scripts/host/reset_lab_baseline.py
python3 scripts/host/exp_e1_native_mtls.py
python3 scripts/host/request_training_plan.py
python3 scripts/host/approve_training_plan.py
FEDLAB_CONTACT_RENEW=0 python3 scripts/host/run_short_train.py
```

---

## E2 — same setup, but certs from our CA (live 15 minutes)

**Why:** After E1, federation works. Now swap to **step-ca** short-lived leaves (15 min) and check that training still succeeds.

**Flow:** live stack after E1 → mint CA tokens → install new certs → distribute public keys → restart nodes → (plan if needed) → train.

```bash

python3 scripts/host/exp_e2_ca_enroll.py
# plan only if missing / after reset:
# python3 scripts/host/request_training_plan.py
# python3 scripts/host/approve_training_plan.py
FEDLAB_CONTACT_RENEW=1 python3 scripts/host/run_short_train.py
```

---

## E2b — cert already dead: cold return (new token)

**Why:** After E2, short leaves work while fresh. E2b asks: when the cert **expired**, is `renew` no longer enough, and do we need a **new token + new cert** (cold start), then a short train again.

**Flow:** after E2 (or when leaves are dead) → new tokens → new certs → recreate containers → push keys → restart nodes → train.

```bash

python3 scripts/host/exp_e2b_cold_enroll.py
FEDLAB_CONTACT_RENEW=1 python3 scripts/host/run_short_train.py
```

If the plan disappeared after recreate: `request_training_plan.py` + `approve_training_plan.py` before train.

---

## E2c — long train across the cert expiry moment

**Why:** After E2/E2b we have working short leaves. E2c **deliberately does not renew**. Start a long GPU train (default 32 epochs × 8 rounds, about 18 min per hospital on an RTX 4090) and watch what happens at expiry. Start it right after fresh leaves (for example after `exp_e2b_cold_enroll.py` + plan approval), so A crosses the 15-minute expiry mid-job. If the script prints `E2c WARNING: training finished before the first leaf expired`, the GPU was too fast: re-run with fresh leaves and a larger `E2C_EPOCHS`.

**What we saw (important):** training is **all of hospital A, then all of B** (two separate Experiments). The A session **can survive** cert expiry during A’s rounds. Starting B then opens **new** TLS — with an already dead cert it fails (`certificate has expired`), and the researcher often **hangs** on `Sending request TRAIN`. So “one hospital survives”, not the full A→B run.

**Flow:** fresh leaves → long job **without** renew (`FEDLAB_SKIP_CONTACT_RENEW=1`).

```bash
python3 scripts/host/exp_e2b_cold_enroll.py      # fresh 15-minute leaves
python3 scripts/host/request_training_plan.py
python3 scripts/host/approve_training_plan.py
python3 scripts/host/exp_e2c_mid_expiry.py
# in parallel: python3 scripts/host/show_cert_ttl.py
```

When B hangs on `Sending request TRAIN`, the researcher would wait forever. The script stops the job after 5 minutes without output (`E2C_STALL_MIN`) and kills the leftover `run_mnist.py` in the researcher. It ends with one line:

| Last line | Meaning | Exit code |
|---|---|---|
| `E2c RESULT: AS EXPECTED: …` | A finished after expiry, B got no answer | 0 |
| `E2c RESULT: INCONCLUSIVE …` | A finished before expiry; re-run with fresh leaves, larger `E2C_EPOCHS` | 2 |
| `E2c RESULT: DIFFERENT …` / `FAILED …` | B also finished, or A did not finish | 1 |

The whole run takes about 25 minutes.

GPU only: the script stops with an error on a machine without a GPU, because a CPU run would take hours. E2c is optional and not part of the smoke run. In normal training (not E2c) the script renews the cert **before each** hospital — that is why.

---

## E2d — we renewed on disk; does the next job use it?

**Why:** E2c said something about an in-flight session. E2d asks differently: the cert is **still alive**, we `renew` + replace on disk, we do **not** recreate the researcher container, and we run the **next** short train — is the new cert used?

**Flow:** live leaves → renew on disk + push + restart nodes (researcher stays) → train.

```bash
python3 scripts/host/exp_e2d_next_job.py
FEDLAB_CONTACT_RENEW=1 python3 scripts/host/run_short_train.py
```

---

## E3a — renew at “half life” + train

**Why:** Instead of waiting for death (E2b) or measuring mid-job (E2c), renew at about **half** TTL (~7–8 min of 15), push the new public cert to hospitals over HTTPS, and train immediately. This is the “renew at contact” model.

**Flow:** wait until half life → renew + push to peers → train.

```bash
python3 scripts/host/exp_e3a_contact_t2.py
# Renew is inside exp_e3a (R+A+B). Train without renewing again:
FEDLAB_CONTACT_RENEW=0 python3 scripts/host/run_short_train.py
```

---

## E5a — hospital B was offline too long

**Why:** After E2/E3a we know how to renew while the cert is alive. E5a: B is **offline** longer than TTL → `renew` on B **must** fail → recover with a token for B only → train the whole setup again.

**Note:** while B is offline, R and A stay online and renew whenever they pass half-life (B keeps its old `notAfter`). So they are still valid when B comes back, and `push` after B enroll works.

```bash
python3 scripts/host/exp_e5a_offline_b.py
# B was recreated — re-approve the plan:
python3 scripts/host/request_training_plan.py
python3 scripts/host/approve_training_plan.py
FEDLAB_CONTACT_RENEW=1 python3 scripts/host/run_short_train.py
```

---

## E5b — everything expired at once

**Why:** Worst case: researcher + A + B all have dead certs. Show full recovery: `renew` fails → new tokens for everyone → new certs → push → train.

```bash
python3 scripts/host/exp_e5b_cold_all.py
FEDLAB_CONTACT_RENEW=1 python3 scripts/host/run_short_train.py
```

---

## E6 — what an approved training plan can do on the node

**Why:** Fed-BioMed checks the hash of the plan source against the node's approved plans, then runs that source with `exec()` inside the node process. The probe plan (`researcher/e6_probe_plan.py`) reports four 0/1 checks from inside hospital-a: the node's TLS private key is readable, the node database (where approvals live) is writable, the internet is reachable, and code taken from `model_args` ran. That code is not part of the approved source, so the hash does not cover it.

Run 1 is on the normal network. Then hospital-a is moved to an internal Docker network where only the researcher and the CA are reachable, and run 2 sends different code in `model_args` under the same approval. At the end the script always puts hospital-a back on `fedlab_cu-net`, removes the extra network and deletes the probe plan from the node databases.

```bash
python3 scripts/host/exp_e6_plan_probe.py
# if it says the leaves expired:
python3 scripts/host/exp_e2b_cold_enroll.py && python3 scripts/host/exp_e6_plan_probe.py
```

Result line:

| Line | Exit | Meaning |
|---|---|---|
| `E6 RESULT: AS EXPECTED: …` | 0 | run 1: key 1, db 1, internet 1; run 2: key 1, db 1, internet 0; each run reports its own `args_code` |
| `E6 RESULT: DIFFERENT: …` | 1 | a check differs; see the summary table above the line |
| `E6 RESULT: FAILED: …` or `ERROR: …` | 1 | a run gave no probe report, or a step failed |

The probe reports only 0/1 values and the `args_code` string; no key, file content or data leaves the node.

---

## Fast smoke (same order, unattended)

Chain: E1→E2→E2b→E2d→E3a→E5a→E5b (**E2c skipped** — long mid-expiry).  
`FEDLAB_FAST=1`: temporary CA leaf **5 min** (then back to **15 min**), shorter post-expiry waits. Ends with `smoke: finished E1→E2→E2b→E2d→E3a→E5a→E5b (E2c skipped)`. Measured from a fresh clone: 21.5 min with a GPU, 35 min on CPU.

```bash
SMOKE_RESET=1 FEDLAB_FAST=1 python3 scripts/host/run_all_smoke.py
```

---

## Script index

| Script | Plain English |
|---|---|
| `start_lab.py` | Build, start, CA init + 15 min leaves, print fingerprint |
| `reset_lab_baseline.py` | Wipe R/A/B disks; CA stays |
| `request_training_plan.py` | Send plan to hospitals (awaits approve) |
| `approve_training_plan.py` | Approve plan via script (instead of GUI) |
| `run_short_train.py` | Short train |
| `exp_e1_native_mtls.py` | E1: native certs + mTLS |
| `exp_e2_ca_enroll.py` | E2: first CA-issued certs |
| `exp_e2b_cold_enroll.py` | E2b: new certs after expiry |
| `exp_e2c_mid_expiry.py` | E2c: long train across expiry |
| `exp_e2d_next_job.py` | E2d: renew on disk, no researcher recreate |
| `exp_e3a_contact_t2.py` | E3a: renew at half life |
| `exp_e5a_offline_b.py` | E5a: hospital B recovery |
| `exp_e5b_cold_all.py` | E5b: full cluster recovery |
| `exp_e6_plan_probe.py` | E6: what an approved plan can do on a node; closed network |
| `show_cert_ttl.py` | Seconds/minutes left on R/A/B certs |
| `set_node_names.py` | Display names: Hospital A / Hospital B (not NODE_uuid) |
| `mint_tokens.py` | CA tokens only (debug) |
| `run_all_smoke.py` | Automated smoke chain |
| `_lib.py` | Shared code — do not run |
