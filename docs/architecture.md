# Architecture

```mermaid
flowchart LR
  subgraph stack [compose project fedlab_cu]
    ca[fedlab_cu-ca]
    res[fedlab_cu-researcher]
    ha[fedlab_cu-hospital-a]
    hb[fedlab_cu-hospital-b]
    net[fedlab_cu-net]
  end
  ha -->|50051 gRPC| res
  hb -->|50051 gRPC| res
  ha <-->|50052 peer-cert| res
  hb <-->|50052 peer-cert| res
  ha -->|9000| ca
  hb -->|9000| ca
  res -->|9000| ca
```

## Contact renew sequence (T/2, port 50052)

The path a host runner takes on `FEDLAB_CONTACT_RENEW=1 python3 scripts/host/run_short_train.py`. Code: `scripts/host/_lib.py` (`short_train`, `restart_nodes`), `scripts/10_contact_renew/` (`contact_renew_preflight.py`, `cert_push.py`, `cert_ingest_server.py`).

```mermaid
sequenceDiagram
    autonumber
    participant H as Host runner<br/>run_short_train.py
    participant R as researcher container<br/>preflight, push, ingest 50052
    participant CA as step-ca<br/>ca.lab port 9000
    participant N as hospital-a, hospital-b<br/>preflight, push, ingest 50052

    H->>R: docker exec contact_renew_preflight.py
    alt leaf age ≥ T/2 and leaf still valid
        R->>CA: step ca renew, mTLS with the current leaf, no token
        CA-->>R: new leaf with the same lifetime
        R->>R: certificate replace, then sync_tls_chain
    else leaf age below T/2
        Note over R: no renew, push the current leaf
    end
    R->>N: POST /v1/peer-cert with component_id and PEM, HTTPS mTLS
    N->>N: check chain to lab root, PEM equals TLS client cert, id bound to DNS name
    N->>N: certificate register --upsert
    N-->>R: 200, or 403 when a check fails

    H->>N: docker exec contact_renew_preflight.py, A then B
    alt leaf age ≥ T/2 and leaf still valid
        N->>CA: step ca renew, mTLS with the current leaf
        CA-->>N: new leaf
        N->>N: certificate replace, then sync_tls_chain
    end
    N->>R: POST /v1/peer-cert with component_id and PEM
    R->>R: same checks, then certificate register --upsert
    R-->>N: 200

    H->>N: restart node process, fedbiomed node stop and start
    Note over N: node reloads its own leaf and the registered peer certificates

    H->>R: docker exec run_mnist.py with FEDLAB_CONTACT_RENEW=0
    R->>R: new Experiment starts the gRPC server on 50051
    N->>R: node connects to researcher.lab port 50051, new mTLS session
    R->>N: TRAIN request over the node's stream
    N-->>R: model update
```

Notes:
- Nothing renews on its own inside a container. `FEDLAB_DISABLE_RENEW_DAEMON=1` keeps `step ca renew --daemon` off, so renew happens only when a runner calls the preflight.
- `run_mnist.py` started by hand with `FEDLAB_CONTACT_RENEW=1` runs the preflight only in the researcher container, before each hospital's Experiment. The nodes are renewed only by the host runners.
- The node is the gRPC client: it opens the connection to `researcher.lab:50051`, and the researcher sends TRAIN over that stream. Certificates are checked only at the TLS handshake. In E2c an open session kept training after expiry, and a new connection after expiry failed with `certificate has expired`.
- After expiry `step ca renew` is refused. The cold path is: new one-time token, `enroll.py`, `certificate replace`, then the same push (E2b, E5a, E5b).

## Services

| Service | Image | Volume | Notes |
|---|---|---|---|
| ca | `smallstep/step-ca:0.30.2` | `fedlab_cu-ca` | provisioner password only here |
| researcher | `fedlab_cu/researcher:6.5.1` | `fedlab_cu-researcher` | Jupyter `127.0.0.1:18484`; gRPC `:50051`; peer-cert ingest `:50052` (when contact renew on) |
| hospital-a | `fedlab_cu/node:6.5.1` | `fedlab_cu-hospital-a` | own STEPPATH; GUI `127.0.0.1:18485`; `:50052` |
| hospital-b | `fedlab_cu/node:6.5.1` | `fedlab_cu-hospital-b` | own STEPPATH; GUI `127.0.0.1:18486`; `:50052` |

## Ports (internal vs host)

| Port | Where | Role |
|---|---|---|
| 50051 | `fedlab_cu-net` only | Fed-BioMed training gRPC (mTLS) |
| 50052 | `fedlab_cu-net` only | Lab contact-renew: HTTPS mTLS `POST /v1/peer-cert` (public leaf PEM → peer `certificate register`). Same leaf CRT/KEY as gRPC; trust = step-ca root. Not a second CA. Posted PEM must equal the client TLS cert; component id is bound to the client DNS name on first use. See README disclosure. |
| 9000 | `fedlab_cu-net` only | step-ca |
| 18484–18486 | `127.0.0.1` on host | Jupyter / Node GUIs |

## Network

- Single bridge `fedlab_cu-net`, not `internal: true` (the MNIST download needs egress).
- Aliases: `researcher.lab`, `ca.lab`, `hospital-a.lab`, `hospital-b.lab`.
- Hospitals share the bridge (isolation out of scope for this lab).

## Labels

Every service, network, and volume: `lab=fedbiomed-ca`.
