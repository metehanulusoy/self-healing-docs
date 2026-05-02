# ADR-002: Flat-file JSON embedding index, not ChromaDB

**Status:** Accepted

## Context

The Action needs to:

1. Embed every code symbol and doc section.
2. Find the top-K nearest doc sections for each changed symbol on every PR.

Two storage shapes:

1. ChromaDB (or another vector DB) inside the Action runner.
2. A single JSON file checked into the repo (or under `.healdocs/`), with linear cosine top-K at query time.

## Decision

Single JSON file. Linear scan with NumPy at query time.

## Consequences

**Why this is right at the spec's scale:**

- **Cold-start savings.** Bootstrapping ChromaDB inside a Docker action adds ~3–5 seconds to every run plus the cost of the embedded SQLite file. For 10K-LOC repos that's 30–50% of the entire latency budget.
- **Linear scan is fast enough.** A 10K-LOC repo emits maybe 1–3K symbol+section rows. Cosine top-K over a few thousand rows on NumPy is sub-millisecond on commodity hardware. We do not need ANN.
- **Incremental update is cheap.** Each row stores a content hash. We re-embed only rows whose text changed. The Action documents that as "warm cache → < 30 s overhead per PR."
- **Easy to inspect.** The JSON is human-readable. Engineers can `cat .healdocs/index.json | jq '.entries[] | select(.kind=="section") | .extra'` to see what's been indexed without bringing up a database.
- **Easy to ship.** No additional Docker layers or per-platform binaries.

**Trade-offs:**

- The file grows roughly proportional to (symbols + sections) × embedding dimension. At our 1536-dim embedding model, 1000 rows is ~6 MB. A repo with 50K+ rows would push this past 200 MB; we document a migration to ChromaDB at that scale.
- Concurrent writes are not safe. We never write the index from two processes; the Action runs once per PR and rewrites the whole file at the end.
- If users delete the file, the next run does a full rebuild. That's a feature: it's the simplest possible "re-embed everything" knob.

## Alternatives considered

- **ChromaDB.** Right at scale, wrong at v0. The migration path is straightforward: replace `EmbeddingIndex` with a `ChromaIndex` that exposes the same `upsert/search/delete/all_of_kind` interface.
- **`pgvector` against a hosted Postgres.** Right when there's already a Postgres in the org's infrastructure. We don't want to require one.
- **Skip the index, embed-on-demand every PR.** Cheap to implement; expensive at LLM-call billing once you have more than a handful of files.

## Revisit if

- A user reports `index.json` larger than ~50 MB.
- Concurrent runners need to share a writable index.
- We add a "search across all repos in an org" feature that needs ANN.
