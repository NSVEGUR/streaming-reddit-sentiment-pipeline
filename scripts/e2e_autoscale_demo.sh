#!/usr/bin/env bash
# Run the full pipeline with the current autoscaler and capture evidence.
#
# This script intentionally does not fix autoscaling behavior. It runs the stack
# as-is, then logs both:
#   1. the autoscaler's topic-difference view, and
#   2. Kafka's real consumer-group lag view.
#
# Usage:
#   ./scripts/e2e_autoscale_demo.sh
#   ./scripts/e2e_autoscale_demo.sh --limit 1000000 --speed 100000
#   DATASET_PATH=/data/RC_2019-04.zst ./scripts/e2e_autoscale_demo.sh --limit 10000000
#   ./scripts/e2e_autoscale_demo.sh --no-retrain
#   ./scripts/e2e_autoscale_demo.sh --bootstrap-clean-rows 10000 --retrain-every 50000

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO_ROOT"

LIMIT=500000
SPEED=100000
BUILD=1
RESET=1
MONITOR_INTERVAL=15
TOPIC_PARTITIONS=${TOPIC_PARTITIONS:-10}
DATASET_PATH="${DATASET_PATH:-/data/RC_2019-04.zst}"
RETRAIN=1
RETRAIN_EVERY=50000
BOOTSTRAP_MODEL=1
BOOTSTRAP_CLEAN_ROWS=10000
BOOTSTRAP_LIMIT=20000
BOOTSTRAP_TIMEOUT=600
TRAINING_GROUP_ID=""
LABELED_PATH=""
FRONTEND_API_URL=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --limit) LIMIT="$2"; shift 2 ;;
    --limit=*) LIMIT="${1#*=}"; shift ;;
    --speed) SPEED="$2"; shift 2 ;;
    --speed=*) SPEED="${1#*=}"; shift ;;
    --dataset) DATASET_PATH="$2"; shift 2 ;;
    --dataset=*) DATASET_PATH="${1#*=}"; shift ;;
    --monitor-interval) MONITOR_INTERVAL="$2"; shift 2 ;;
    --monitor-interval=*) MONITOR_INTERVAL="${1#*=}"; shift ;;
    --retrain-every) RETRAIN_EVERY="$2"; shift 2 ;;
    --retrain-every=*) RETRAIN_EVERY="${1#*=}"; shift ;;
    --bootstrap-clean-rows) BOOTSTRAP_CLEAN_ROWS="$2"; shift 2 ;;
    --bootstrap-clean-rows=*) BOOTSTRAP_CLEAN_ROWS="${1#*=}"; shift ;;
    --bootstrap-limit) BOOTSTRAP_LIMIT="$2"; shift 2 ;;
    --bootstrap-limit=*) BOOTSTRAP_LIMIT="${1#*=}"; shift ;;
    --bootstrap-timeout) BOOTSTRAP_TIMEOUT="$2"; shift 2 ;;
    --bootstrap-timeout=*) BOOTSTRAP_TIMEOUT="${1#*=}"; shift ;;
    --training-group-id) TRAINING_GROUP_ID="$2"; shift 2 ;;
    --training-group-id=*) TRAINING_GROUP_ID="${1#*=}"; shift ;;
    --labeled-path) LABELED_PATH="$2"; shift 2 ;;
    --labeled-path=*) LABELED_PATH="${1#*=}"; shift ;;
    --frontend-api-url) FRONTEND_API_URL="$2"; shift 2 ;;
    --frontend-api-url=*) FRONTEND_API_URL="${1#*=}"; shift ;;
    --no-bootstrap-model) BOOTSTRAP_MODEL=0; shift ;;
    --no-retrain) RETRAIN=0; shift ;;
    --no-build) BUILD=0; shift ;;
    --keep-data) RESET=0; shift ;;
    -h|--help)
      sed -n '1,32p' "$0"
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      exit 1
      ;;
  esac
done

STAMP="$(date +%Y%m%d_%H%M%S)"
RESULTS_DIR="docs/autoscale_results"
RESULTS_FILE="$RESULTS_DIR/e2e_autoscale_demo_$STAMP.log"
mkdir -p "$RESULTS_DIR"

AUTOSCALER_PID=""
MONITOR_PID=""
RETRAIN_PID=""

log() {
  echo "$*" | tee -a "$RESULTS_FILE"
}

run_logged() {
  log ""
  log "$ $*"
  "$@" 2>&1 | tee -a "$RESULTS_FILE"
}

detect_public_ip() {
  if [[ -n "${VM_IP:-}" ]]; then
    echo "$VM_IP"
    return
  fi

  # GCP metadata server is the preferred source when running on the VM.
  local ip
  ip=$(curl -sf --connect-timeout 2     "http://metadata.google.internal/computeMetadata/v1/instance/network-interfaces/0/access-configs/0/externalIp"     -H "Metadata-Flavor: Google" 2>/dev/null) && { echo "$ip"; return; }

  # Fallback for cases where metadata is temporarily unavailable.
  ip=$(curl -sf --connect-timeout 5 "https://ifconfig.me" 2>/dev/null) && { echo "$ip"; return; }

  echo "ERROR: Could not detect VM public IP. Pass --frontend-api-url http://<VM_IP>:8000 or set VM_IP=<VM_IP>." >&2
  return 1
}

topic_total() {
  local topic="$1"
  docker exec kafka kafka-run-class.sh kafka.tools.GetOffsetShell \
    --broker-list localhost:9092 \
    --topic "$topic" 2>/dev/null |
    awk -F: '{sum += $3} END {print sum + 0}'
}

group_lag() {
  local group="$1"
  local output
  output="$(
    docker exec kafka kafka-consumer-groups.sh \
      --bootstrap-server localhost:9092 \
      --describe \
      --group "$group" 2>/dev/null || true
  )"
  awk '
      NR > 1 && $1 !~ /^$/ && $6 ~ /^[0-9-]+$/ {
        if ($6 > 0) sum += $6
      }
      END {print sum + 0}
    ' <<< "$output"
}

group_seen() {
  local group="$1"
  docker exec kafka kafka-consumer-groups.sh \
    --bootstrap-server localhost:9092 \
    --list 2>/dev/null |
    awk -v g="$group" '$0 == g {found=1} END {exit found ? 0 : 1}'
}

current_workers() {
  local env_name="$1"
  grep -Eo "${env_name}=[0-9]+" docker-compose.yml | tail -1 | cut -d= -f2
}

python_bin() {
  if [[ -x ".venv/bin/python" ]]; then
    echo ".venv/bin/python"
  else
    echo "python3"
  fi
}

latest_model_version() {
  if [[ -L "models/latest" || -e "models/latest" ]]; then
    readlink models/latest 2>/dev/null || basename "$(realpath models/latest 2>/dev/null)" 2>/dev/null || echo "present"
  else
    echo "none"
  fi
}

ensure_writable_dir() {
  local path="$1"
  mkdir -p "$path"
  if [[ ! -w "$path" ]]; then
    log "[setup] $path is not writable by $(id -un); repairing ownership."
    sudo chown -R "$(id -u):$(id -g)" "$path"
  fi
}

model_exists() {
  [[ -L "models/latest" || -e "models/latest" ]]
}

collect_clean_rows() {
  local output_path="$1"
  local target_rows="$2"
  local timeout_seconds="$3"
  local group_id="bootstrap.model.$STAMP"

  ensure_writable_dir "$(dirname "$output_path")"
  PYTHONUNBUFFERED=1 "$(python_bin)" - "$output_path" "$target_rows" "$timeout_seconds" "$group_id" <<'PY'
import json
import sys
import time

from confluent_kafka import Consumer

output_path = sys.argv[1]
target_rows = int(sys.argv[2])
timeout_seconds = int(sys.argv[3])
group_id = sys.argv[4]

consumer = Consumer({
    "bootstrap.servers": "localhost:9094",
    "group.id": group_id,
    "auto.offset.reset": "earliest",
    "enable.auto.commit": False,
})
consumer.subscribe(["reddit.comments.clean"])

deadline = time.time() + timeout_seconds
written = 0
last_message = time.time()

with open(output_path, "w", encoding="utf-8") as target:
    while written < target_rows and time.time() < deadline:
        msg = consumer.poll(1.0)
        if msg is None:
            if written and time.time() - last_message > 30:
                break
            continue
        if msg.error():
            continue
        last_message = time.time()
        try:
            clean = json.loads(msg.value().decode("utf-8"))
        except Exception:
            continue
        target.write(json.dumps(clean, ensure_ascii=False) + "\n")
        written += 1

consumer.close()
print(written)
PY
}

bootstrap_model_if_needed() {
  if [[ "$BOOTSTRAP_MODEL" -ne 1 ]]; then
    log "[bootstrap] Model bootstrap disabled."
    return 0
  fi

  if model_exists; then
    log "[bootstrap] Existing models/latest found: $(latest_model_version)."
    return 0
  fi

  log "[bootstrap] No models/latest found."
  log "[bootstrap] Training a bootstrap model from the first $BOOTSTRAP_CLEAN_ROWS clean stream rows."
  log "[bootstrap] Installing training dependencies if needed."
  "$(python_bin)" -m pip install -r ml/training/requirements.txt 2>&1 | tee -a "$RESULTS_FILE"

  log "[bootstrap] Starting preprocessing only, then streaming $BOOTSTRAP_LIMIT comments to create clean training data."
  run_logged docker compose up -d preprocessing
  sleep 10

  local clean_bootstrap_path="ml/training/data/bootstrap_clean_$STAMP.jsonl"
  local labeled_bootstrap_path="ml/training/data/bootstrap_labeled_$STAMP.jsonl"
  local collector_log="$RESULTS_DIR/bootstrap_clean_collector_$STAMP.log"

  collect_clean_rows "$clean_bootstrap_path" "$BOOTSTRAP_CLEAN_ROWS" "$BOOTSTRAP_TIMEOUT" \
    > "$collector_log" 2>&1 &
  local collector_pid="$!"

  DATASET_PATH="$DATASET_PATH" KAFKA_BROKER=localhost:9094 REPLAY_SPEED="$SPEED" \
    python3 data-provider/producer.py --limit "$BOOTSTRAP_LIMIT" 2>&1 | tee -a "$RESULTS_FILE"

  wait "$collector_pid" || true

  local collected
  collected="$(tail -1 "$collector_log" 2>/dev/null | tr -dc '0-9')"
  collected="${collected:-0}"
  log "[bootstrap] Collected $collected clean rows for bootstrap training."

  if [[ "$collected" -lt "$BOOTSTRAP_CLEAN_ROWS" ]]; then
    log "[bootstrap] Expected $BOOTSTRAP_CLEAN_ROWS rows but got $collected."
    log "[bootstrap] Increase --bootstrap-limit or --bootstrap-timeout and rerun."
    return 1
  fi

  log "[bootstrap] Labeling bootstrap clean rows."
  run_logged "$(python_bin)" -m ml.training.label_data \
    --input "$clean_bootstrap_path" \
    --output "$labeled_bootstrap_path"

  log "[bootstrap] Training bootstrap model version bootstrap-v1."
  run_logged "$(python_bin)" -m ml.training.train \
    --input "$labeled_bootstrap_path" \
    --registry ./models \
    --version bootstrap-v1 \
    --max-features 10000 \
    --notes "Auto-bootstrap model from first $BOOTSTRAP_CLEAN_ROWS clean stream rows."

  log "[bootstrap] Bootstrap model ready: $(latest_model_version)."
}

wait_for_kafka() {
  log "[setup] Waiting for Kafka..."
  for _ in $(seq 1 40); do
    if docker exec kafka kafka-topics.sh --bootstrap-server localhost:9092 --list >/dev/null 2>&1; then
      log "[setup] Kafka is ready."
      return 0
    fi
    sleep 3
  done
  log "[setup] Kafka did not become ready in time."
  return 1
}

create_topic() {
  local topic="$1"
  local partitions="$2"
  docker exec kafka kafka-topics.sh \
    --bootstrap-server localhost:9092 \
    --create \
    --if-not-exists \
    --topic "$topic" \
    --partitions "$partitions" \
    --replication-factor 1 >/dev/null
}

reset_topics_and_groups() {
  log "[setup] Resetting topics and consumer groups..."

  docker compose stop preprocessing ml-inference dashboard-backend >/dev/null 2>&1 || true

  for group in \
    group.preprocessing.stage1 \
    group.preprocessing.stage2 \
    group.inference \
    group.inference.keywords \
    group.dashboard \
    "${TRAINING_GROUP_ID:-p4.retrainer.e2e.$STAMP}" \
    ml-inference-backfill-trigger; do
    docker exec kafka kafka-consumer-groups.sh \
      --bootstrap-server localhost:9092 \
      --delete \
      --group "$group" >/dev/null 2>&1 || true
  done

  for topic in \
    reddit.comments.raw \
    reddit.comments.filtered \
    reddit.comments.clean \
    sentiment.keyword.requests \
    sentiment.results \
    sentiment.backfill.requests; do
    docker exec kafka kafka-topics.sh \
      --bootstrap-server localhost:9092 \
      --delete \
      --topic "$topic" >/dev/null 2>&1 || true
  done

  sleep 5

  create_topic reddit.comments.raw "$TOPIC_PARTITIONS"
  create_topic reddit.comments.filtered "$TOPIC_PARTITIONS"
  create_topic reddit.comments.clean "$TOPIC_PARTITIONS"
  create_topic sentiment.keyword.requests 1
  create_topic sentiment.results 5
  create_topic sentiment.backfill.requests 1

  log "[setup] Topics recreated."
}

monitor_loop() {
  while true; do
    local raw filtered clean results apparent_stage2_lag apparent_inference_lag
    local stage1_lag stage2_lag inference_lag dashboard_lag clean_ratio stage2_workers inference_workers
    local training_lag latest_model labeled_rows retrain_alive

    raw="$(topic_total reddit.comments.raw)"
    filtered="$(topic_total reddit.comments.filtered)"
    clean="$(topic_total reddit.comments.clean)"
    results="$(topic_total sentiment.results)"

    apparent_stage2_lag=$((filtered - clean))
    apparent_inference_lag=$((clean - results))

    stage1_lag=0
    stage2_lag=0
    inference_lag=0
    dashboard_lag=0
    training_lag=0
    group_seen group.preprocessing.stage1 && stage1_lag="$(group_lag group.preprocessing.stage1)"
    group_seen group.preprocessing.stage2 && stage2_lag="$(group_lag group.preprocessing.stage2)"
    group_seen group.inference && inference_lag="$(group_lag group.inference)"
    group_seen group.dashboard && dashboard_lag="$(group_lag group.dashboard)"
    group_seen "${TRAINING_GROUP_ID:-p4.retrainer.e2e.$STAMP}" && training_lag="$(group_lag "${TRAINING_GROUP_ID:-p4.retrainer.e2e.$STAMP}")"

    stage2_workers="$(current_workers PARALLELISM_STAGE_2 || true)"
    inference_workers="$(current_workers INFERENCE_PARALLELISM || true)"
    latest_model="$(latest_model_version)"
    labeled_rows=0
    [[ -n "${LABELED_PATH:-}" && -f "$LABELED_PATH" ]] && labeled_rows="$(wc -l < "$LABELED_PATH" | tr -d ' ')"
    retrain_alive="off"
    [[ -n "$RETRAIN_PID" ]] && kill -0 "$RETRAIN_PID" >/dev/null 2>&1 && retrain_alive="running"

    if [[ "$raw" -gt 0 ]]; then
      clean_ratio="$(awk -v c="$clean" -v r="$raw" 'BEGIN {printf "%.2f", (c / r) * 100}')"
    else
      clean_ratio="0.00"
    fi

    {
      echo ""
      echo "----- monitor $(date -u '+%Y-%m-%d %H:%M:%S UTC') -----"
      echo "topic_totals raw=$raw filtered=$filtered clean=$clean results=$results clean/raw=${clean_ratio}%"
      echo "autoscaler_view apparent_stage2_lag=filtered-clean=$apparent_stage2_lag apparent_inference_lag=clean-results=$apparent_inference_lag"
      echo "kafka_group_lag stage1=$stage1_lag stage2=$stage2_lag inference=$inference_lag dashboard=$dashboard_lag training=$training_lag"
      echo "workers PARALLELISM_STAGE_2=${stage2_workers:-unknown} INFERENCE_PARALLELISM=${inference_workers:-unknown}"
      echo "retraining status=$retrain_alive retrain_every=$RETRAIN_EVERY labeled_rows=$labeled_rows latest_model=$latest_model"
    } | tee -a "$RESULTS_FILE"

    sleep "$MONITOR_INTERVAL"
  done
}

cleanup_background() {
  if [[ -n "$AUTOSCALER_PID" ]]; then
    kill "$AUTOSCALER_PID" >/dev/null 2>&1 || true
  fi
  if [[ -n "$MONITOR_PID" ]]; then
    kill "$MONITOR_PID" >/dev/null 2>&1 || true
  fi
  if [[ -n "$RETRAIN_PID" ]]; then
    kill "$RETRAIN_PID" >/dev/null 2>&1 || true
  fi
}

on_interrupt() {
  log ""
  log "[interrupt] Stopping monitor/autoscaler. Docker services are left running."
  cleanup_background
  log "[interrupt] Evidence log: $RESULTS_FILE"
  exit 130
}

trap on_interrupt INT TERM
trap cleanup_background EXIT

if [[ ! -f "$DATASET_PATH" ]]; then
  echo "Dataset not found: $DATASET_PATH" >&2
  echo "Set DATASET_PATH=/path/to/RC_2019-04.zst or pass --dataset." >&2
  exit 1
fi

log "==================================================="
log "E2E AUTOSCALE DEMO"
log "Started:        $(date)"
log "Repo:           $REPO_ROOT"
log "Limit:          $LIMIT"
log "Replay speed:   $SPEED"
log "Dataset:        $DATASET_PATH"
log "Reset data:     $RESET"
log "Build images:   $BUILD"
log "Retraining:     $RETRAIN"
log "Retrain every:  $RETRAIN_EVERY labeled comments"
log "Bootstrap model:$BOOTSTRAP_MODEL"
log "Bootstrap rows: $BOOTSTRAP_CLEAN_ROWS clean comments"
log "Bootstrap limit:$BOOTSTRAP_LIMIT streamed comments"
log "Evidence file:  $RESULTS_FILE"
log "==================================================="

TRAINING_GROUP_ID="${TRAINING_GROUP_ID:-p4.retrainer.e2e.$STAMP}"
LABELED_PATH="${LABELED_PATH:-ml/training/data/retrain_e2e_$STAMP/labeled_cumulative.jsonl}"
VM_IP="$(detect_public_ip)"
FRONTEND_API_URL="${FRONTEND_API_URL:-http://$VM_IP:8000}"
export NEXT_PUBLIC_API_URL="$FRONTEND_API_URL"
ensure_writable_dir "$(dirname "$LABELED_PATH")"
ensure_writable_dir models
ensure_writable_dir "$RESULTS_DIR"

if [[ "$BUILD" -eq 1 ]]; then
  log "[setup] Building frontend for API URL: $FRONTEND_API_URL"
  log "[setup] The API URL is baked into the Next.js bundle, so frontend is rebuilt without cache."
  run_logged docker compose build --no-cache --build-arg "NEXT_PUBLIC_API_URL=$FRONTEND_API_URL" dashboard-frontend
  run_logged docker compose build dashboard-backend preprocessing ml-inference
fi

log "[setup] Starting base services..."
run_logged docker compose up -d zookeeper kafka flink-jobmanager flink-taskmanager redis redis-insight kafka-ui
wait_for_kafka

if [[ "$RESET" -eq 1 ]]; then
  reset_topics_and_groups
fi

bootstrap_model_if_needed

log "[setup] Starting pipeline services..."
run_logged docker compose up -d preprocessing ml-inference dashboard-backend dashboard-frontend
log "[setup] Force-recreating dashboard frontend so it uses the freshly built API URL."
run_logged docker compose up -d --force-recreate dashboard-frontend

sleep 20

if [[ "$RETRAIN" -eq 1 ]]; then
  PYTHON_BIN="$(python_bin)"
  log "[run] Starting live P4 retraining loop..."
  log "[run] Retraining command uses group_id=$TRAINING_GROUP_ID labeled_path=$LABELED_PATH retrain_every=$RETRAIN_EVERY"
  PYTHONUNBUFFERED=1 "$PYTHON_BIN" -m ml.training.retrain \
    --broker localhost:9094 \
    --group-id "$TRAINING_GROUP_ID" \
    --labeled-path "$LABELED_PATH" \
    --registry ./models \
    --retrain-every "$RETRAIN_EVERY" \
    2>&1 | tee -a "$RESULTS_FILE" &
  RETRAIN_PID="$!"
  log "[run] Retraining PID: $RETRAIN_PID"
else
  log "[run] Live P4 retraining disabled."
fi

log "[run] Starting evidence monitor..."
monitor_loop &
MONITOR_PID="$!"

log "[run] Starting autoscaler with current repo logic..."
python3 scripts/autoscaler.py 2>&1 | tee -a "$RESULTS_FILE" &
AUTOSCALER_PID="$!"
log "[run] Autoscaler PID: $AUTOSCALER_PID"

log "[run] Publishing default dashboard keywords..."
docker exec kafka bash -lc \
  "echo '{\"keywords\":[\"Android\",\"Apple\",\"Google\",\"Samsung\",\"iPhone\",\"Linux\"],\"requested_at_utc\":$(date +%s)}' | kafka-console-producer.sh --bootstrap-server localhost:9092 --topic sentiment.keyword.requests --property parse.key=false" \
  >/dev/null 2>&1 || true

log "[run] Streaming $LIMIT comments at ${SPEED}x replay..."
START_TS="$(date +%s)"
DATASET_PATH="$DATASET_PATH" KAFKA_BROKER=localhost:9094 REPLAY_SPEED="$SPEED" \
  python3 data-provider/producer.py --limit "$LIMIT" 2>&1 | tee -a "$RESULTS_FILE"
PRODUCER_DONE_TS="$(date +%s)"
log "[run] Producer finished after $((PRODUCER_DONE_TS - START_TS))s."

log "[run] Waiting for Kafka consumer-group lags to settle."
log "[run] This is where a mismatch can become visible: topic-difference lag may remain high while real group lag reaches zero."

STABLE=0
for _ in $(seq 1 240); do
  stage1_lag="$(group_lag group.preprocessing.stage1)"
  stage2_lag="$(group_lag group.preprocessing.stage2)"
  inference_lag="$(group_lag group.inference)"
  dashboard_lag="$(group_lag group.dashboard)"
  training_lag=0
  group_seen "$TRAINING_GROUP_ID" && training_lag="$(group_lag "$TRAINING_GROUP_ID")"
  total_lag=$((stage1_lag + stage2_lag + inference_lag + dashboard_lag + training_lag))

  if [[ "$total_lag" -eq 0 ]]; then
    STABLE=$((STABLE + 1))
  else
    STABLE=0
  fi

  if [[ "$STABLE" -ge 3 ]]; then
    log "[run] Consumer-group lag has been zero for 3 checks."
    break
  fi

  sleep "$MONITOR_INTERVAL"
done

raw="$(topic_total reddit.comments.raw)"
filtered="$(topic_total reddit.comments.filtered)"
clean="$(topic_total reddit.comments.clean)"
results="$(topic_total sentiment.results)"
apparent_stage2_lag=$((filtered - clean))
stage2_lag="$(group_lag group.preprocessing.stage2)"
training_lag=0
group_seen "$TRAINING_GROUP_ID" && training_lag="$(group_lag "$TRAINING_GROUP_ID")"

log ""
log "==================================================="
log "E2E AUTOSCALE DEMO SUMMARY"
log "Finished:                      $(date)"
log "Raw topic total:               $raw"
log "Filtered topic total:          $filtered"
log "Clean topic total:             $clean"
log "Results topic total:           $results"
log "Apparent stage2 lag:           $apparent_stage2_lag  (filtered - clean)"
log "Actual stage2 consumer lag:    $stage2_lag"
log "Actual training consumer lag:  $training_lag"
log "Labeled training file:         $LABELED_PATH"
log "Latest model target:           $(latest_model_version)"
log "Final PARALLELISM_STAGE_2:     $(current_workers PARALLELISM_STAGE_2 || echo unknown)"
log "Final INFERENCE_PARALLELISM:   $(current_workers INFERENCE_PARALLELISM || echo unknown)"
log "Evidence file:                 $RESULTS_FILE"
log "==================================================="

cleanup_background
AUTOSCALER_PID=""
MONITOR_PID=""

log ""
log "Services are still running for inspection."
log "Dashboard: http://$(detect_public_ip):3000"
log "API docs:  http://$(detect_public_ip):8000/docs"
log "Stop later with: ./scripts/e2e_autoscale_down.sh"
