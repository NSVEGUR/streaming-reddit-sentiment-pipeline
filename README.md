# BD26 Topic A - Streaming Reddit Sentiment Pipeline

This repository contains a reproducible, end-to-end streaming pipeline for
tracking sentiment in Reddit comments. The final demo path is intentionally
scripted: one command starts the stack, bootstraps a model if needed, streams the
real Reddit corpus, retrains models live, serves dashboard results, and records
autoscaling evidence.

# Architecture Diagram 
![Error](image.png)
The following architecture diagram illustrates the overall system design and data flow of the project. It shows how data is ingested, processed, and communicated between Kafka, Flink, and the microservices. Everything is managed using Google Cloud Account.

## Executive Summary

The system replays compressed Reddit comments into Kafka, cleans them with Flink,
trains and hot-reloads sentiment models from the live stream, scores tracked
keywords, and serves the results through a Redis-backed dashboard.

```text
P1 producer
  -> reddit.comments.raw
P2 & P3 preprocessing
  -> reddit.comments.filtered
  -> reddit.comments.clean
P4 training and retraining
  -> models/latest
P5 inference and keyword backfill
  -> sentiment.results
P6 dashboard and API
  -> Redis-backed views and live UI
```

The main reproducible demo command is:

```bash
DATASET_PATH=/data/RC_2019-04.zst ./scripts/e2e_autoscale_demo.sh \
  --limit 500000 \
  --speed 5000 \
  --frontend-api-url http://34.32.55.238:8000
```

Use a larger limit for the final evidence run:

```bash
DATASET_PATH=/data/RC_2019-04.zst ./scripts/e2e_autoscale_demo.sh \
  --limit 10000000 \
  --speed 5000 \
  --frontend-api-url http://34.32.55.238:8000
```

## What The Demo Proves

- Real compressed Reddit data is streamed from `/data/RC_2019-04.zst`; the
  producer does not load the full corpus into memory.
- Kafka carries the stream across raw, filtered, clean, keyword request, backfill,
  and sentiment result topics.
- Flink preprocessing runs as a two-stage pipeline and emits schema-compatible
  clean comments.
- If no model exists, the E2E script bootstraps `models/latest` from the first
  clean stream rows before starting inference.
- P4 retraining keeps consuming `reddit.comments.clean`, labels usable comments,
  writes cumulative training data, and publishes successive model versions.
- P5 inference hot-reloads `models/latest`, scores active keywords, and writes
  hourly sentiment aggregates to `sentiment.results`.
- P6 dashboard/backend persists results in Redis and exposes overview, compare,
  deep-dive, stream, ops, and model views.
- The autoscaler reacts to Kafka lag by scaling preprocessing stage 2 and
  inference workers, then scaling down after the stream drains.

## Main Scripts

### `scripts/e2e_autoscale_demo.sh`

Use this for submission and final demos. It is the full system run.

It does the following:

- builds the Docker images;
- starts Kafka, Flink, Redis, Kafka UI, Redis Insight, preprocessing, inference,
  dashboard backend, and dashboard frontend;
- recreates Kafka topics for a clean evidence run unless `--keep-data` is used;
- detects or accepts the public API URL used by the frontend build;
- bootstraps a model if `models/latest` is missing;
- starts live P4 retraining;
- starts the autoscaler;
- publishes default dashboard keywords;
- streams comments from the compressed dataset;
- writes evidence logs under `docs/autoscale_results/`.

Common options:

```bash
--limit N                    Number of comments to stream. Default: 0, no limit.
--speed N                    Replay speed multiplier. Default: 1000.
--frontend-api-url URL       Public dashboard backend URL, for example http://34.x.x.x:8000.
--retrain-every N            Retrain after N new labeled comments. Default: 50000.
--bootstrap-clean-rows N     Clean rows used for bootstrap model. Default: 10000.
--bootstrap-limit N          Comments streamed during bootstrap. Default: 20000.
--no-bootstrap-model         Skip automatic model bootstrap.
--no-retrain                 Skip live retraining.
--keep-data                  Do not recreate topics.
--no-build                   Reuse existing Docker images.
```

### `scripts/e2e_autoscale_down.sh`

Use this after a demo run.

```bash
./scripts/e2e_autoscale_down.sh
```

By default it:

- stops helper processes such as the autoscaler and retrainer;
- flushes Redis dashboard/cache state;
- stops the Docker Compose stack.

Variants:

```bash
./scripts/e2e_autoscale_down.sh --keep-redis
./scripts/e2e_autoscale_down.sh --wipe
```

`--keep-redis` preserves dashboard state. `--wipe` also removes Docker volumes.

### `scripts/benchmark.sh`

Use this only for a quick P1/P3 preprocessing benchmark.

```bash
./scripts/benchmark.sh 100000
```

It resets raw/filter/clean/result topics, streams N comments, waits for
preprocessing to stabilize, and prints raw, filtered, clean, partition, and
throughput counts. It is useful for checking producer and preprocessing speed,
but it is not the final E2E demo because it does not cover model bootstrap,
retraining, inference, dashboard behavior, or autoscaling evidence.

## Docker Images

Prebuilt custom service images are available on Docker Hub. These images were
built from commit `60a1602`.

Recommended submission tags:

```bash
docker pull reaper2403/bd26-preprocessing:submission
docker pull reaper2403/bd26-ml-inference:submission
docker pull reaper2403/bd26-dashboard-backend:submission
docker pull reaper2403/bd26-dashboard-frontend:submission
```

Commit-pinned tags:

```bash
docker pull reaper2403/bd26-preprocessing:60a1602
docker pull reaper2403/bd26-ml-inference:60a1602
docker pull reaper2403/bd26-dashboard-backend:60a1602
docker pull reaper2403/bd26-dashboard-frontend:60a1602
```

Infrastructure services such as Kafka, Zookeeper, Flink, Redis, Redis Insight,
and Kafka UI use public upstream images referenced directly in
`docker-compose.yml`. The Docker Hub images do not include the Reddit dataset;
the VM still needs `/data/RC_2019-04.zst` for the full demo.

## Reproducible Demo Run

From the VM repository:

```bash
cd ~/bd26_project_w1_a
git switch main
git pull --ff-only origin main
chmod +x scripts/e2e_autoscale_demo.sh scripts/e2e_autoscale_down.sh scripts/benchmark.sh
```

Verify the real corpus exists:

```bash
ls -lah /data/RC_2019-04.zst
```

Run the full demo:

```bash
DATASET_PATH=/data/RC_2019-04.zst ./scripts/e2e_autoscale_demo.sh \
  --limit 500000 \
  --speed 5000 \
  --frontend-api-url http://34.32.55.238:8000
```

For the final evidence run, use a larger limit:

```bash
DATASET_PATH=/data/RC_2019-04.zst ./scripts/e2e_autoscale_demo.sh \
  --limit 10000000 \
  --speed 5000 \
  --frontend-api-url http://34.32.55.238:8000
```

Dashboard and supporting UIs:

```text
Current VM static IP: 34.32.55.238

Dashboard frontend: http://34.32.55.238:3000
Dashboard API docs: http://34.32.55.238:8000/docs
Kafka UI:           http://34.32.55.238:8080
Flink UI:           http://34.32.55.238:8081
Redis Insight:      http://34.32.55.238:5540
```

These URLs are reachable only while the GCP VM is running and the Docker Compose
stack is up.

Stop the stack after inspection:

```bash
./scripts/e2e_autoscale_down.sh
```

## Evidence And Submission Artifacts

The E2E script writes run logs to:

```text
docs/autoscale_results/
```

For submission, upload the best autoscaling evidence log to GitLab, for example:

```text
docs/autoscale_results/e2e_autoscale_demo_<timestamp>.log
```

The log should show:

- bootstrap model creation if the registry was empty;
- retraining progress such as `latest_model=bootstrap-v1`, `v1`, `v2`, etc.;
- labeled row growth;
- `SCALE UP` and `SCALE DOWN` events;
- Kafka topic totals;
- true Kafka consumer-group lag;
- final zero-lag drain state.

Generated model artifacts live under:

```text
models/
```

The active model is:

```text
models/latest
```

For submission, upload the best generated model version and its metadata to
GitLab if required, for example:

```text
models/v5/model.pkl
models/v5/vectorizer.pkl
models/v5/metadata.json
models/latest
```

`metadata.json` is the primary model evidence file. It records the model version,
training time, train/test sample counts, accuracy, precision, recall, F1, class
counts, confusion matrix, embedding type, and notes.

## P1-P6 Responsibilities

### P1 - Stream Producer

P1 reads `/data/RC_2019-04.zst`, filters the assignment time window, preserves
timestamp ordering, and writes comments to:

```text
reddit.comments.raw
```

Implementation:

```text
data-provider/producer.py
```

The producer supports limited demo runs and large replay runs:

```bash
DATASET_PATH=/data/RC_2019-04.zst REPLAY_SPEED=5000 \
  python3 data-provider/producer.py --limit 500000
```

### P2 - Kafka And Stream Contracts

P2 defines the Kafka backbone and operational contract used by all stages:

```text
reddit.comments.raw
reddit.comments.filtered
reddit.comments.clean
sentiment.keyword.requests
sentiment.backfill.requests
sentiment.results
```

The E2E script recreates these topics for clean evidence runs. The dashboard and
inference components use the same topics during normal operation.

### P3 - Two-Stage Preprocessing

P3 transforms raw Reddit comments into schema-compatible clean comments.

Output topics:

```text
reddit.comments.filtered
reddit.comments.clean
```

Implementation:

```text
preprocessing/flink_job.py
preprocessing/cleaner.py
preprocessing/bot_patterns.txt
preprocessing/contractions_en.txt
preprocessing/stopwords_en.txt
```

The preprocessing path handles filtering, language handling, bot/noise removal,
normalization, tokenization, and schema validation before downstream training
and inference consume the data.

### P4 - Training, Bootstrap, And Live Retraining

P4 creates the model registry used by inference.

If the registry is empty, the E2E script bootstraps a model from the first clean
stream rows:

```text
models/bootstrap-v1
models/latest -> bootstrap-v1
```

Then live retraining consumes `reddit.comments.clean`, labels usable comments
with VADER, skips neutral/invalid rows, appends cumulative training data, and
writes newer model versions:

```text
ml/training/data/retrain_e2e_<timestamp>/labeled_cumulative.jsonl
models/v1
models/v2
...
models/latest
```

Implementation:

```text
ml/training/label_data.py
ml/training/train.py
ml/training/retrain.py
```

### P5 - Inference, Hot Reload, And Backfill

P5 loads `models/latest`, scores clean comments against tracked keywords, and
writes hourly aggregates to:

```text
sentiment.results
```

Implementation:

```text
ml/inference/flink_inference.py
ml/inference/backfill_job.py
ml/inference/scoring.py
ml/inference/embeddings.py
```

Important behavior:

- inference hot-reloads the latest model version;
- dynamic keywords are read from `sentiment.keyword.requests`;
- newly added keywords can trigger a bounded historical scan through
  `sentiment.backfill.requests`;
- backfill writes to the same `sentiment.results` topic as the live path.

### P6 - Dashboard, API, And Redis

P6 serves the pipeline through a FastAPI backend, Redis-backed state, and a
Next.js dashboard.

Implementation:

```text
dashboard/backend/
dashboard/frontend/
```

The dashboard supports overview, comparison, keyword deep-dives, stream/ops
views, model monitoring, keyword management, and backfill status. The frontend
must be built against the public backend URL; the E2E script handles this with:

```bash
--frontend-api-url http://34.32.55.238:8000
```

## Autoscaling Behavior

The autoscaler monitors Kafka lag and updates Docker Compose worker settings.
During the E2E run, it records both the apparent topic-difference view and the
true Kafka consumer-group lag view.

Key evidence lines look like:

```text
SCALE UP preprocess-stage2: 10 -> 14
SCALE UP ml-inference: 5 -> 7
SCALE DOWN ml-inference: 9 -> 7
kafka_group_lag stage1=0 stage2=0 inference=0 dashboard=0 training=0
retraining status=running retrain_every=50000 labeled_rows=250000 latest_model=v5
```

To inspect a completed run:

```bash
grep -E "SCALE UP|SCALE DOWN|Applying|recreated|kafka_group_lag|retraining status|SUMMARY" \
  docs/autoscale_results/e2e_autoscale_demo_<timestamp>.log
```

Current caveat: scaling is implemented by recreating Docker Compose services.
That is visible and useful for the demo, but it is not a production-grade
exactly-once scaling mechanism. Recreates can cause repeated processing in some
topics, so the final evidence should be interpreted as autoscaling and recovery
behavior rather than a strict exactly-once benchmark.

## Quick Checks

Container status:

```bash
docker compose ps
```

Topic totals:

```bash
for t in reddit.comments.raw reddit.comments.filtered reddit.comments.clean sentiment.results; do
  c=$(docker exec kafka kafka-run-class.sh kafka.tools.GetOffsetShell \
    --broker-list localhost:9092 --topic "$t" 2>/dev/null | awk -F: '{s+=$3} END {print s+0}')
  echo "$t: $c"
done
```

Consumer group lag:

```bash
for g in group.preprocessing.stage1 group.preprocessing.stage2 group.inference; do
  echo "== $g =="
  docker exec kafka kafka-consumer-groups.sh \
    --bootstrap-server localhost:9092 \
    --describe \
    --group "$g"
done
```

Model metadata:

```bash
ls -lah models
readlink models/latest
cat models/latest/metadata.json
```

Dashboard backend:

```bash
curl http://localhost:8000/docs
curl http://localhost:8000/api/overview
```

Redis cleanup:

```bash
docker exec redis redis-cli FLUSHALL
```

## Common Issues

### Dashboard says backend unreachable

The frontend was likely built against the wrong API URL. Rebuild with the public
backend URL:

```bash
NEXT_PUBLIC_API_URL=http://34.32.55.238:8000 docker compose build dashboard-frontend
docker compose up -d --force-recreate dashboard-frontend
```

The E2E script does this automatically when `--frontend-api-url` is passed.

### `No latest model found in /models`

Inference was started before a model registry existed. The E2E script now handles
this by bootstrapping a model before starting `ml-inference`.

If running manually, train a model first:

```bash
python3 -m ml.training.label_data \
  --input docs/sample_clean_random_10K.jsonl \
  --output ml/training/data/labeled_10k.jsonl

python3 -m ml.training.train \
  --input ml/training/data/labeled_10k.jsonl \
  --registry ./models \
  --version manual-v1 \
  --max-features 10000
```

### Permission denied under `models/`

Docker may create mounted directories as root. Repair ownership:

```bash
sudo chown -R "$USER:$USER" models ml/training/data docs/autoscale_results
```

The E2E script also repairs these directories before it writes bootstrap models
or evidence logs.

### `sentiment.results` stays at zero

Check these in order:

```bash
docker logs ml-inference --tail=120
docker exec ml-inference env | grep -E 'KEYWORDS|KEYWORD_MODE|MODEL|KAFKA'
docker exec kafka kafka-console-consumer.sh \
  --bootstrap-server localhost:9092 \
  --topic sentiment.keyword.requests \
  --from-beginning \
  --timeout-ms 5000
```

If `KEYWORD_MODE=DYNAMIC`, inference needs a keyword broadcast before it can
score comments. The E2E script publishes default keywords automatically.

### Dashboard looks frozen

First check if new results are actually arriving:

```bash
docker exec kafka kafka-run-class.sh kafka.tools.GetOffsetShell \
  --broker-list localhost:9092 \
  --topic sentiment.results
```

If offsets do not change and consumer lags are zero, the stream has finished and
the dashboard is showing the final stored state. If Redis contains stale state
from a previous run, clear it:

```bash
docker exec redis redis-cli FLUSHALL
docker compose restart dashboard-backend dashboard-frontend
```

## Local Tests

Run focused Python tests:

```bash
python3 -m pytest preprocessing/test_cleaner.py ml/training/tests ml/inference/tests
```

Validate Docker Compose:

```bash
docker compose config
```

## Submission Checklist

- `main` branch is pulled on the VM.
- `/data/RC_2019-04.zst` exists.
- `scripts/e2e_autoscale_demo.sh` completes without crashing.
- Dashboard is reachable at `http://34.32.55.238:3000` while the VM is running.
- `sentiment.results` is non-zero.
- `models/latest/metadata.json` exists.
- The best model version is uploaded if required.
- The best autoscaling evidence log is uploaded under `docs/autoscale_results/`.
- Final log shows scale-up/scale-down behavior and zero consumer-group lag after drain.
