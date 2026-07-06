# Sentiment Analysis Inference

The inference works in two modes right now:

- **Mode 1**: keywords are static and read from environment variables (Apple, Android)
- **Mode 2**: keywords are consumed from `sentiment.keyword.requests` Kafka topic

This setting can be controlled by KEYWORD_MODE environment variable (STATIC or DYNAMIC).

In order to test the system with keywords from _sentiment.keyword.requests_, you should run next commands:

1. **Command that prints out messages in `sentiment.results` Kafka topic**

```sh
docker exec -it kafka kafka-console-consumer.sh --bootstrap-server localhost:9092 --topic sentiment.results --from-beginning --property print.key=true
```

2. **Command that allows to publish new keywords**

```sh
docker exec -it kafka kafka-console-producer.sh --bootstrap-server localhost:9092 --topic sentiment.keyword.requests
```

After running this command, one can enter a text like this:

```json
{ "keywords": ["Microsoft", "Google"], "requested_at_utc": 1781900164 }
```

```json
{ "keywords": ["car", "cat"], "requested_at_utc": 1781900164 }
```

3. **Command to run the whole pipeline**

```sh
./scripts/benchmark.sh 5000
```

4. **Command to smoke test the P4 model handoff**

```sh
python -m ml.inference.smoke_model_registry \
  --registry ./models \
  --sample-file docs/sample_clean_1000.jsonl \
  --keywords Android,Apple
```

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `KAFKA_BROKER` | `localhost:9094` | Kafka bootstrap server. Inside Docker: `kafka:9092`. |
| `MODEL_REGISTRY_PATH` | `/models` | Path to model registry directory (written by P4). |
| `WINDOW_SECONDS` | `3600` | Aggregation window size in seconds. |
| `KEYWORDS` | `Android,Apple` | Comma-separated fallback keyword list, used in `STATIC` mode. |
| `KEYWORD_MODE` | `STATIC` | `STATIC` = always score `KEYWORDS`. `DYNAMIC` = read the live keyword set from `sentiment.keyword.requests`. |
| `HOT_RELOAD_SECONDS` | `5` | Poll interval for checking `MODEL_REGISTRY_PATH/latest/metadata.json` for a new model version. |
| `DASHBOARD_BACKEND_URL` | `http://dashboard-backend:8000` | Target for the backfill-completion HTTP callback (see Backfill section below). |

## Backfill

When the dashboard adds a keyword with no existing sentiment history, ml-inference runs a
one-time bounded historical scan instead of leaving it empty until new comments arrive:

1. A background thread (`_backfill_listener` in `flink_inference.py`) consumes
   `sentiment.backfill.requests` (consumer group `ml-inference-backfill-trigger`, `auto.offset.reset=earliest`
   so no request published before this thread starts polling is ever silently dropped).
2. For each request, it spawns `ml/inference/backfill_job.py --keyword <kw>` as a subprocess —
   this runs as a plain local execution in the same container (no `flink run`, matching the main
   job's own embedded-MiniCluster model), with `PYFLINK_GATEWAY_DISABLED` explicitly overridden to
   `"false"` in the child's environment (the parent job's own Python-UDF env otherwise leaks in via
   `subprocess.run()`'s default env inheritance and blocks the child from launching its own gateway).
3. `backfill_job.py` runs a **bounded** `KafkaSource` on `reddit.comments.clean` (earliest → the
   current end offset at start time — `.set_bounded(KafkaOffsetsInitializer.latest())`), scores
   matches for that one keyword via `SingleKeywordScoreFunction`, and aggregates through the same
   `WindowAggregateFunction` the live path uses, writing to the same `sentiment.results` topic.
   Each run uses its own consumer group `group.backfill.{keyword}` so it never shares or steals
   offsets from any other job.
4. When the subprocess finishes (or fails), the listener makes a direct HTTP `POST` to
   `${DASHBOARD_BACKEND_URL}/api/backfill-status` with `{"keyword": ..., "status": "done"|"failed"}`.
   This is a direct callback, not a Kafka topic — status is a point-to-point signal to
   dashboard-backend, not something other consumers need to see.

## Health Endpoint

`ml-inference` serves a liveness probe on port 8091 (mirrors `preprocessing`'s pattern on 8090):
started as a background daemon thread (`HTTPServer(("0.0.0.0", 8091), _HealthHandler).serve_forever`)
inside `main()`. Expected response: `{"status": "ok"}`.

## Consumer Group IDs

- `group.inference` — main clean-comments scoring source
- `group.inference.keywords` — keyword-broadcast source
- `ml-inference-backfill-trigger` — backfill request listener
- `group.backfill.{keyword}` — one per bounded backfill job (dynamic, e.g. `group.backfill.android`)

## Checkpointing & Restart Behavior

Checkpointing is enabled at a 10-second interval. Both Kafka sources (the main clean-comments
source and the keyword-broadcast source) use
`KafkaOffsetsInitializer.committed_offsets(KafkaOffsetResetStrategy.EARLIEST)` rather than plain
`earliest()` — `earliest()` only governs where a *brand-new* job starts and never consults Kafka's
committed consumer-group offset, and checkpoint storage here is `'jobmanager'` (in-process heap,
wiped on every container restart/recreate), so committed Kafka offsets are the only durable resume
mechanism this embedded, non-HA job has. A container restart resumes from the last committed
offset instead of replaying the whole topic.
