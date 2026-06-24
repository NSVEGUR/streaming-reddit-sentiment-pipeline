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
git checkout integration/final-team-merge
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

## Monitor The Run

Open another terminal:

```bash
cd ~/bd26_project_w1_a

watch -n 10 '
echo "RAW"; sudo docker exec kafka kafka-run-class.sh kafka.tools.GetOffsetShell --broker-list localhost:9092 --topic reddit.comments.raw;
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

## Local Tests

Run focused P4/P5 tests:

```bash
python -m pytest ml/training/tests ml/inference/tests
```

Validate compose:

```bash
docker compose config
```
