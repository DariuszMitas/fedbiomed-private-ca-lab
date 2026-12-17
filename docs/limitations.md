# Limitations and open questions

## Scope

- The lab is not a production design. The researcher, both hospitals and the CA run on one host and one Docker bridge network (`fedlab_cu-net`). The network is not `internal`, because MNIST is downloaded at run time.
- The results are for Fed-BioMed 6.5.1 and step-ca 0.30.2. Other versions were not tested.
- The provisioner password is generated locally into `secrets/password`. Hospitals, researcher and CA share one host, so the lab does not show how the CA password is kept apart from the sites in a real deployment.
- Port 50052 (peer-certificate push) is a lab service. It exists because Fed-BioMed has no RPC for "here is my new certificate". The first push for a component id binds that id to a DNS name (trust on first use). A production design would take the id from the certificate.
- Restarting a node can leave its TinyDB file truncated, because Fed-BioMed kills the node process with SIGKILL after 5 s. `repair_node_tinydb` (`scripts/host/_lib.py`) handles the "Extra data" case but not a truncated file. In two fresh-clone smoke runs on the GPU host, one failed in E3a for this reason and one passed. Re-run `make smoke` if it happens.
- The smoke run waits for 5-minute leaves to expire (E5a, E5b). Clock skew between sites was not tested.

## E6: what an approved training plan can do on a node

Fed-BioMed compares the hash of the plan source with the approved one, then runs the source with `exec()` in the node process as user `fedbiomed`. The probe plan (`researcher/e6_probe_plan.py`) is an MNIST trainer plus one method that runs `exec()` on text from `model_args["e6_snippet"]`. `model_args` is not part of the hash, so the approved source is a thin shell and the code that runs can change per run without a new approval. Two different snippets ran under one approval.

The probe reports four values from inside hospital-a, each 0 or 1, and sends no file content:

| Check | Normal network | Internal network |
|---|---|---|
| TLS private key file readable | 1 | 1 |
| Approval database writable (checked with `os.access`, not written) | 1 | 1 |
| TCP connection to pypi.org:443 | 1 | 0 |
| Code from `model_args` executed | 1 | 1 |

An internal network (only the researcher and the CA reachable) removes the outbound path. It does not protect the key or the approval database, because the plan runs as the same user as the node.

### Why this matters for self-renewing certificates

The lab renews leaves without a token: `step ca renew` needs only a valid leaf and its key. Whoever holds a copy of both can renew before each expiry and keep the hospital's identity. A short TTL makes the thief renew more often; it does not lock them out. Revocation (`step ca revoke`) ends it. The lab did not test revocation.

The probe does not copy the key anywhere. It shows that the plan code can open the key file, which is the precondition.

### Mitigations, from least to most change

1. Restrict the node network to `researcher:50051` and `ca:9000`. This is configuration and works today.
2. Review plans before approval with a static scan (`exec`, `eval`, `importlib`, `socket`, `base64`, key paths) and a diff against the last approved version.
3. Run `step ca renew` from a sidecar or another user, so the key is not readable by the training process. Add revocation to the runbook.
4. Run the training round outside the node process (another user or container, no key, no approval database, data read-only, no network). This needs a change in Fed-BioMed (`Round`).

## Open questions

- Who runs the CA across sites, and where its password lives.
- NTP: short leaves make clock drift visible quickly.
- Recovery of a hospital that stays offline longer than the leaf lifetime. The lab path is a new token and enroll (E5a).
- Certificate update inside the training channel instead of port 50052.
- A trust model with a single root across all sites (Model C) is not available in Fed-BioMed 6.5.1.
