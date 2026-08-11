# accelerator-rag

Drag-and-drop your own readings into a Discord Activity, then ask questions that
are answered only from what you uploaded, with a page citation on every claim.

This is the de-branded capability from the NYU Student Accelerator, rebuilt
around user-supplied material instead of an institution's LMS sync.

## The ingest pipeline

```
receive ─▶ extract ─▶ assess ─┬─▶ chunk ─▶ embed ─▶ index ─▶ verify ─┬─▶ commit
   │                          │              ▲                        │
   └─(already ingested)──────▶│              └────── refine ◀─────────┘
                              └─(unreadable)─────────▶ fail
```

`verify` is the reason this is a graph and not a script. After indexing, it asks
the local model to write probe questions from passages it can see, puts each one
back through retrieval, and measures whether the source passage comes back. A
document that indexes but cannot be retrieved is otherwise a silent failure: the
upload looks fine and every later answer is hollow. When the score falls short,
`refine` tightens the chunk window, widens the overlap, and the document goes
round again within a fixed attempt budget.

`assess` catches the other common silent failure, a scanned PDF with no text
layer, and says so plainly instead of indexing noise.

Answering is its own small graph with a refusal gate: retrieve, drop passages
past a distance threshold, and decline outright rather than reasoning from
general knowledge when nothing relevant survives.

## Guarantees

| Property | How |
| --- | --- |
| Idempotent | `doc_id` is the sha256 of the file's bytes. Re-uploading converges; re-ingesting replaces that document's chunks rather than appending. |
| Isolated | `tenant_id` comes from Discord's `/users/@me` server-side, never from the request body. `store.py` refuses any operation with a blank tenant and filters every query. |
| Resumable | Each node writes its position to `acc_jobs`. |
| Observable | `/health`, per-job rows, and a rebuilt `acc_catalog` on every commit. |
| Modular | Extraction is a MIME registry, embedding is an interface with two backends, and `store.py` is the only module that touches the lakehouse. |

## Storage

Tenant `Accelerator` in the one lakehouse, created with explicit consent:

```
/mnt/projects/Deathstar-Lakehouse/lance/Accelerator/
  acc_documents   one row per uploaded file
  acc_chunks      retrievable passages + 2048-dim vectors
  acc_jobs        ingest progress
  acc_catalog     catalog-first navigation, same schema as re_catalog
```

Embeddings are `voyage-3-large` at 2048 dimensions, matching the dim the
Apostles lakehouse migration settled on. The local `qwen3-embedding-8b` (4096d,
:8002) is the alternative and is selectable with `ACC_EMBED_BACKEND=local`, but
the 4090 is fully committed to serving `qwen3-30b`, so loading it would evict
the model that answers the questions. Answer generation stays on the GPU.

## Running it

```
cp .env.example .env      # fill in DISCORD_CLIENT_ID / SECRET
./run.sh                  # service + tunnel, prints the URL mapping target
```

Paste the printed host into Developer Portal → Activities → URL Mappings, root
`/`. The quick-tunnel URL changes on every restart, so that is a per-session
step; a named tunnel would fix it if this outlives the demo.

For production, `ops/accelerator-rag.service`.

## Box-specific gotchas

- **cloudflared needs `--protocol http2`.** QUIC/UDP is blocked here; the
  default transport registers and then dies without ever serving. `run.sh`
  passes it.
- **`curl` from this box to a fresh `*.trycloudflare.com` fails.**
  systemd-resolved returns NXDOMAIN for new subdomains. That is not a broken
  tunnel. Check with `dig @1.1.1.1` then `curl --resolve`.
- **Port 3001 is taken** by the `spain-tax-falkor` container, which is why this
  service sits on 8151.
- **Every client fetch inside the iframe needs the `/.proxy` prefix**, which
  Discord strips before the request arrives. `ui/src/main.js` adds it only when
  the page is served from `discordsays.com`, so the same bundle works in a plain
  browser for local testing.

## Verifying it

```
set -a; . ~/.config/hivemind/voyage.env; set +a
.venv/bin/python tests/e2e_ingest_ask.py <file> "<question>"
```

Exercises ingest, idempotency on re-upload, a grounded answer with citations,
the refusal gate on an off-corpus question, and tenant isolation.
