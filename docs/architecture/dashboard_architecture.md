# Dashboard Architecture

Covers the dashboard backend/frontend and the Redis persistence layer (P6).

## 1. Request & Data Flow

```mermaid
flowchart LR
    classDef kafka fill:#fde3cf,stroke:#e08e45,color:#000;
    classDef backend fill:#cfe2fd,stroke:#4a7fd6,color:#000;
    classDef store fill:#d7f5df,stroke:#3fa860,color:#000;
    classDef redis fill:#f3d9fa,stroke:#a24fc4,color:#000;
    classDef frontend fill:#cfe2fd,stroke:#4a7fd6,color:#000;
    classDef client fill:#eaeaea,stroke:#888,color:#000;

    RES["Kafka<br/>sentiment.results"]:::kafka
    KWREQ["Kafka<br/>sentiment.keyword.requests"]:::kafka
    BFREQ["Kafka<br/>sentiment.backfill.requests"]:::kafka

    CONSUMER["Kafka consumer thread<br/>consumer.py"]:::backend
    STORE["In-memory store<br/>store.py (_data, _active_keywords)"]:::store
    API["FastAPI routers<br/>sentiment / keywords / pipeline / models"]:::backend
    REDIS[("Redis<br/>keywords, groups,<br/>sentiment history,<br/>backfill status")]:::redis

    RES --> CONSUMER --> STORE
    STORE -. save_point .-> REDIS
    STORE --> API

    FE["Next.js frontend<br/>/ /compare /keyword/[name] /system"]:::frontend
    BROWSER["Browser (TanStack Query polling<br/>5s-60s per view)"]:::client

    API -- REST /api/* --> FE --> BROWSER
    FE -- "POST /api/keywords" --> API
    API -- publish_keywords --> KWREQ
    API -- "new keyword, no history yet" --> BFREQ
    API -. save_keywords / save_groups .-> REDIS

    BFSTATUS["ml-inference backfill job<br/>POST /api/backfill-status"]:::backend
    BFREQ --> BFSTATUS --> API
    API -. save_backfill_status .-> REDIS
```

- **In-memory first, Redis second**: every write lands in `store.py`'s in-memory dict
  immediately (so the API is never blocked on Redis), then mirrored to Redis
  fire-and-forget. If Redis is unreachable, `redis_client.py` logs a warning and every
  `save_*`/`load_*` call becomes a no-op - the app degrades to the plain in-memory
  baseline from `P6_guide.md` instead of crashing.
- **`sentiment.backfill.requests`** is only published for a keyword that has _no_ existing
  series and isn't already `"running"`/`"done"` - re-adding a keyword that already has
  history doesn't re-trigger a scan.

## 2. Restart Recovery (why Redis exists)

Without persistence, restarting `dashboard-backend` would wipe all tracked keywords,
groups, and sentiment history - every deploy or crash would reset the dashboard to empty.
`main.py`'s `lifespan` hook restores state from Redis before the API starts serving:

```mermaid
sequenceDiagram
    participant M as main.py (lifespan, startup)
    participant R as Redis
    participant S as store.py (in-memory)
    participant K as Kafka

    M->>R: connect()
    alt Redis reachable
        M->>R: load_all_data()
        R-->>M: {keyword: [windows...]}
        M->>S: bulk_load(restored_data)
        M->>R: load_groups()
        R-->>M: groups (or None -> seed DEFAULT_KEYWORD_GROUPS)
        M->>R: load_keywords()
        R-->>M: active keywords (or None -> seed ALL_DEFAULT_KEYWORDS)
    else Redis unreachable
        Note over M,R: connect() catches the exception,<br/>logs a warning, all load_*() return None/{}
        Note over M,S: falls back to ALL_DEFAULT_KEYWORDS,<br/>starts empty (in-memory-only baseline)
    end
    M->>S: set_active_keywords(keywords)
    M->>K: publish_keywords(keywords)
    M->>K: consumer.start() (daemon thread)
```

Every subsequent sentiment window (`store.upsert`), keyword-set change
(`POST /api/keywords`), and backfill status update writes through to Redis the same way,
so the next restart resumes from exactly where it left off instead of replaying this
recovery with empty state.

## 3. Keyword Backfill (dashboard side)

The dashboard only _triggers and tracks_ backfill; the scan itself runs in `ml-inference`
(see root `README.md` → "Adding a Keyword via Backfill" for the full pipeline-side flow).

```mermaid
sequenceDiagram
    participant U as Browser
    participant B as dashboard-backend
    participant R as Redis
    participant K as Kafka
    participant I as ml-inference

    U->>B: POST /api/keywords {keywords: [...new kw]}
    B->>B: no existing series for new kw
    B->>K: publish sentiment.backfill.requests
    B->>R: save_backfill_requested_at(kw, now)
    Note over U,B: GET /api/keywords -> backfill_status: "running"
    K->>I: backfill request
    I->>I: backfill_job.py bounded scan of reddit.comments.clean
    I->>K: results -> sentiment.results (same topic as live path)
    I->>B: POST /api/backfill-status {kw, "done"|"failed"}
    B->>R: save_backfill_status(kw, status)
    Note over U,B: GET /api/keywords -> backfill_status: "done"
```

A request that gets no completion signal within `_BACKFILL_TIMEOUT_SECONDS` (3600s) is
reported as `"failed"` from the timestamp alone, so a crashed `ml-inference` container
never leaves a keyword stuck showing `"running"` forever.
