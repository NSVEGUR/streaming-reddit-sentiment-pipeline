# BD26 Topic A - Streaming Reddit Sentiment Pipeline

This project runs an end-to-end streaming sentiment pipeline over Reddit comments.

Pipeline:

```text
P1 producer -> reddit.comments.raw
P3 preprocessing -> reddit.comments.clean
P4 live retraining -> models/latest
P5 inference -> sentiment.results
P6 dashboard/API -> reads sentiment.results
```

The production-style run uses the real compressed corpus on the VM and trains/retrains from the Kafka stream as comments arrive. Static clean JSONL files are only for local tests and bootstrapping.

## VM Prerequisites

Run from the VM repository:

```bash
cd ~/bd26_project_w1_a
git checkout main
git pull --ff-only
```

The full Reddit corpus should exist at:

```bash
ls -lah /data/RC_2019-04.zst
```

Create the Python environment used by the producer and P4 retrainer:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip setuptools wheel
python -m pip install -r ml/training/requirements.txt
python -m pip install zstandard confluent-kafka
```

## Clean From-Scratch Streaming Run

This deletes Kafka state and starts a clean run. Use it when you want a fresh demo.

```bash
sudo docker compose down -v
rm -rf models ml/training/data/retrain_production
mkdir -p models
```

Start Kafka, Flink, Kafka UI, and preprocessing:

```bash
sudo docker compose up -d zookeeper kafka flink-jobmanager flink-taskmanager kafka-ui preprocessing
sleep 30
sudo docker compose ps
```

Do not start `ml-inference` yet if `models/latest` does not exist. The inference job needs a model registry before it can score comments.

## Start Live P4 Retraining

Open a second terminal on the VM:

```bash
cd ~/bd26_project_w1_a
source .venv/bin/activate

python -m ml.training.retrain \
  --broker localhost:9094 \
  --group-id p4.retrainer.production \
  --registry ./models \
  --labeled-path ml/training/data/retrain_production/labeled_cumulative.jsonl \
  --retrain-every 1000
```

For a longer production run, use `--retrain-every 10000`. For a short demo, `1000` creates model versions sooner. The threshold counts labeled comments, not all clean comments; neutral comments are skipped by the labeler.

Leave this process running. It consumes `reddit.comments.clean`, labels comments, appends them to the cumulative training set, and writes model versions such as `models/v1`, `models/v2`, etc.

## Start Real Corpus Producer

Open a third terminal on the VM:

```bash
cd ~/bd26_project_w1_a
source .venv/bin/activate

DATASET_PATH=/data/RC_2019-04.zst \
REPLAY_SPEED=1000 \
python data-provider/producer.py --limit 100000
```

For the full available corpus, use:

```bash
DATASET_PATH=/data/RC_2019-04.zst \
REPLAY_SPEED=1000 \
python data-provider/producer.py --limit 0
```

The producer streams the compressed file and does not load the full corpus into memory.
It filters comments to the required UTC range, groups comments with the same
`created_utc` timestamp, and replays timestamp groups in chronological order
according to `REPLAY_SPEED`.

## Monitor The Run

Open another terminal:

```bash
cd ~/bd26_project_w1_a

watch -n 10 '
echo "RAW"; sudo docker exec kafka kafka-run-class.sh kafka.tools.GetOffsetShell --broker-list localhost:9092 --topic reddit.comments.raw;
echo;
echo "FILTERED"; sudo docker exec kafka kafka-run-class.sh kafka.tools.GetOffsetShell --broker-list localhost:9092 --topic reddit.comments.filtered;
echo;
echo "CLEAN"; sudo docker exec kafka kafka-run-class.sh kafka.tools.GetOffsetShell --broker-list localhost:9092 --topic reddit.comments.clean;
echo;
echo "RESULTS"; sudo docker exec kafka kafka-run-class.sh kafka.tools.GetOffsetShell --broker-list localhost:9092 --topic sentiment.results;
echo;
echo "MODEL"; ls -lah models 2>/dev/null; readlink models/latest 2>/dev/null; cat models/latest/metadata.json 2>/dev/null | grep -E "version|training_samples|accuracy|f1|notes"
'
```

Success signals:

- `reddit.comments.raw` increases when P1 is streaming.
- `reddit.comments.clean` increases when P3 preprocessing is working.
- `models/vN` directories appear when P4 retraining is working.
- `models/latest/metadata.json` shows the latest model version, training sample count, accuracy, and notes.
- `sentiment.results` increases when P5 inference is working.

## Start Inference After First Model

When `models/latest` exists, start inference:

```bash
sudo docker compose up -d ml-inference
sleep 20
```

The trainer writes `models/latest` as a relative symlink, for example `latest -> v28`, so Docker can resolve it inside `/models`.

Verify that the container can see the model:

```bash
sudo docker exec ml-inference ls -lah /models/latest
sudo docker exec ml-inference cat /models/latest/metadata.json
```

If `models/latest` points to an absolute `/home/...` path from an older run, repair it once:

```bash
latest_target=$(basename "$(readlink models/latest)")
rm -f models/latest
ln -s "$latest_target" models/latest
sudo docker compose up -d --force-recreate ml-inference
```

## Keywords And Results

`ml-inference` can run in two modes:

- `KEYWORD_MODE=STATIC`: uses `KEYWORDS` from `docker-compose.yml`.
- `KEYWORD_MODE=DYNAMIC`: waits for keyword requests on `sentiment.keyword.requests`.

For a simple E2E demo, use static mode:

```bash
sed -i.bak 's/KEYWORD_MODE=DYNAMIC/KEYWORD_MODE=STATIC/' docker-compose.yml
grep -n 'KEYWORDS\|KEYWORD_MODE' docker-compose.yml
```

If using dynamic mode, start `ml-inference` first and then publish keywords:

```bash
echo '{"keywords":["Android","Apple"],"requested_at_utc":1782284300}' | \
sudo docker exec -i kafka kafka-console-producer.sh \
  --bootstrap-server localhost:9092 \
  --topic sentiment.keyword.requests
```

To inspect inference output:

```bash
sudo docker exec kafka kafka-console-consumer.sh \
  --bootstrap-server localhost:9092 \
  --topic sentiment.results \
  --from-beginning \
  --property print.key=true \
  --timeout-ms 5000
```

Expected output has Kafka keys like:

```text
Android|1554076800
Apple|1554076800
```

and JSON values containing:

- `keyword`
- `window_start_utc`
- `window_end_utc`
- positive/negative counts and percentages
- `model_version`
- context fields such as `subreddit`, `original_body`, `created_utc`, and `language`

## Adding a Keyword via Backfill

When the dashboard adds a keyword that has no existing sentiment history, the pipeline
runs a one-time historical scan instead of leaving it empty until new comments arrive:

```text
dashboard  --POST /api/keywords-->  dashboard-backend
dashboard-backend  --publish-->  sentiment.backfill.requests
ml-inference (_backfill_listener thread)  --spawns subprocess-->  backfill_job.py --keyword <kw>
backfill_job.py  --bounded scan of reddit.comments.clean-->  sentiment.results  (same topic the live path writes to)
ml-inference  --on completion, direct HTTP POST-->  dashboard-backend: /api/backfill-status
dashboard-backend  --persists to Redis-->  surfaced as "backfill_status" on GET /api/keywords
```

Notes:

- The backfill job is *bounded* — it scans from the earliest offset to whatever the current
  end offset is at the moment it starts, then terminates on its own. It does not need a
  restart-strategy or checkpointing since it's a one-shot job, not a long-running stream.
- Status (`"running"`, `"done"`, `"failed"`) is reported directly over HTTP, not through Kafka —
  it's a point-to-point signal to dashboard-backend, not something other consumers need to see.
- A keyword whose backfill scan finds zero real matches correctly resolves to `"done"` with zero
  data, rather than staying `"running"` forever — status comes from an explicit completion signal,
  not from inferring "still running" out of an absence of data.
- This is separate from the live multi-keyword broadcast scoring path (`KEYWORD_MODE=DYNAMIC`,
  above) — the backfill only covers history up to the moment it started; the live path keeps
  scoring new incoming comments against the keyword going forward.

## Dashboard

Start the dashboard services after Kafka is up:

```bash
sudo docker compose up -d dashboard-backend dashboard-frontend
```

URLs:

- Kafka UI: `http://VM_IP:8080`
- Flink UI: `http://VM_IP:8081`
- Dashboard backend: `http://VM_IP:8000`
- Dashboard frontend: `http://VM_IP:3000`

If running locally on the VM itself, replace `VM_IP` with `localhost`.

## Docker Resource Requirements

Docker Desktop's VM defaults to roughly 7.75GB of memory shared across *all* containers, not
just the one you're watching. This is tight enough to matter at real scale:

- During a 20-25M comment run, `ml-inference`'s Flink keyed-state (per-keyword, per-window
  running counters) grew to ~2.7GB (35% of the whole VM) as more keyword/window combinations
  accumulated, and contributed to Kafka being OOM-killed once. It auto-restarted cleanly with
  **no data loss** thanks to the checkpoint/offset-resume fix below — but if you're planning a
  large local run, increase Docker Desktop's memory allocation (Settings → Resources) first to
  avoid this entirely.
- Separately, Docker's own virtual disk (distinct from the host machine's disk) can fill up
  from repeated image rebuilds — dangling image layers and build cache accumulate fast during
  active development. If Kafka starts logging `IOException: No space left on device`, check
  `docker system df` and clear it with `docker image prune -f && docker builder prune -f` —
  this only removes unused build artifacts, not your Kafka/Redis data volumes.

## Useful Checks

Container status:

```bash
sudo docker compose ps
```

Flink jobs:

```bash
curl -s http://localhost:8081/jobs | python3 -m json.tool
```

Kafka consumer groups:

```bash
sudo docker exec kafka kafka-consumer-groups.sh \
  --bootstrap-server localhost:9092 \
  --list
```

Inference logs:

```bash
sudo docker exec ml-inference bash -lc '
tail -n 250 /opt/flink/log/*python*.log 2>/dev/null | grep -Ei "Loaded model|Inference error|Traceback|ERROR|RUNNING|kafka" | tail -120
'
```

Preprocessing logs:

```bash
sudo docker logs --tail=120 preprocessing
```

## Common Issues

### `No latest model found in /models`

Inference was started before P4 created `models/latest`, or the symlink is absolute. Wait for P4 retraining to create a model, then fix the symlink:

```bash
latest_target=$(basename "$(readlink models/latest)")
rm -f models/latest
ln -s "$latest_target" models/latest
sudo docker compose up -d --force-recreate ml-inference
```

### `sentiment.results` stays at zero

Check:

```bash
sudo docker exec ml-inference env | grep -E 'KEYWORDS|KEYWORD_MODE|MODEL|KAFKA'
```

If `KEYWORD_MODE=DYNAMIC`, publish keyword requests after `ml-inference` starts. For a simple demo, use `KEYWORD_MODE=STATIC`.

Also remember that inference matches keywords in `original_body`, not only in `subreddit`.

### Preprocessing cannot find Kafka connector JAR

The preprocessing job expects:

```text
file:///opt/flink/lib/flink-sql-connector-kafka-1.17.0.jar
```

If logs mention `/jars/flink-sql-connector-kafka-1.17.0.jar`, update `preprocessing/flink_job.py` and rebuild preprocessing.

### Duplicate results

If you reset consumer offsets and rerun inference, `sentiment.results` may contain duplicate aggregate updates. For a clean demo, start with:

```bash
sudo docker compose down -v
```

### Restarted mid-run — did I lose data or get duplicates?

Both `preprocessing` and `ml-inference` now resume from Kafka's own committed consumer-group
offset (`KafkaOffsetsInitializer.committed_offsets(...)`) rather than always replaying from the
beginning. Preprocessing checkpoints every 30 seconds by default, while inference checkpoints
every 10 seconds. A restart of either container — or of `kafka` itself
(e.g. an OOM-kill under heavy load, auto-recovered by Docker's restart policy) — resumes from
where it left off instead of reprocessing the whole topic. Verify with:

```bash
sudo docker exec kafka kafka-consumer-groups.sh --bootstrap-server localhost:9092 \
  --describe --group group.preprocessing.stage1
```

`CURRENT-OFFSET` should already be close to `LOG-END-OFFSET` right after a restart, not reset to 0.
`docker compose down -v` (a full wipe) is now only needed for a genuinely fresh demo run, not for
routine restart recovery.

### ml-inference shows "unknown" on the Ops page

Fixed — `ml-inference` now serves a real health check on port 8091 (previously the handler class
existed but was never bound to an `HTTPServer`, so nothing was listening). If it still shows
"unknown", the container itself likely hasn't finished starting up yet (model load + JVM startup
takes a little time).

## Local Tests

Run focused P4/P5 tests:

```bash
python -m pytest ml/training/tests ml/inference/tests
```

Validate compose:

```bash
docker compose config
```
