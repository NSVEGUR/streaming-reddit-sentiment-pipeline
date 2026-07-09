#!/usr/bin/env bash
# autoscale_experiment.sh — Run a controlled autoscaling experiment
# and capture ALL output to a results file for analysis.
#
# Usage:
#   ./scripts/autoscale_experiment.sh [comments]              (default 2000000)
#   REPLAY_SPEED=100000 ./scripts/autoscale_experiment.sh 500000   (unthrottled burst)

set -euo pipefail
REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO_ROOT"

LIMIT="${1:-2000000}"
STAMP=$(date +%Y%m%d_%H%M%S)
RESULTS_DIR="docs/autoscale_results"
RESULTS_FILE="$RESULTS_DIR/experiment_$STAMP.log"
mkdir -p "$RESULTS_DIR"

log() { echo "$*" | tee -a "$RESULTS_FILE"; }

log "==================================================="
log "AUTOSCALING EXPERIMENT — $(date)"
log "Comments: $LIMIT | Replay speed: ${REPLAY_SPEED:-100 (default)}"
log "==================================================="

# 1. Reset to minimum workers
sed -i 's/PARALLELISM_STAGE_2=[0-9]*/PARALLELISM_STAGE_2=3/' docker-compose.yml
log "[SETUP] PARALLELISM_STAGE_2 reset to 3"

# 2. Fresh topics so counts start from zero
log "[SETUP] Recreating topics..."
docker compose stop preprocessing >/dev/null 2>&1 || true
for t in reddit.comments.raw reddit.comments.filtered reddit.comments.clean; do
  docker exec kafka kafka-topics.sh --bootstrap-server localhost:9092 --delete --topic $t >/dev/null 2>&1 || true
done

# consumer groups keep committed offsets even after topics are recreated,
# which makes consumers resume from positions that no longer exist - delete them too
docker exec kafka kafka-consumer-groups.sh --bootstrap-server localhost:9092 --delete --group group.preprocessing.stage1 >/dev/null 2>&1 || true
docker exec kafka kafka-consumer-groups.sh --bootstrap-server localhost:9092 --delete --group group.preprocessing.stage2 >/dev/null 2>&1 || true
sleep 5

docker exec kafka kafka-topics.sh --bootstrap-server localhost:9092 --create --topic reddit.comments.raw --partitions 5 --replication-factor 1 >/dev/null
docker exec kafka kafka-topics.sh --bootstrap-server localhost:9092 --create --topic reddit.comments.filtered --partitions 5 --replication-factor 1 >/dev/null
docker exec kafka kafka-topics.sh --bootstrap-server localhost:9092 --create --topic reddit.comments.clean --partitions 5 --replication-factor 1 >/dev/null
log "[SETUP] Topics recreated (5 partitions each), consumer groups reset"

# 3. Start preprocessing at 3 workers
docker compose up -d preprocessing >/dev/null 2>&1
sleep 12
log "[SETUP] Preprocessing running with 3 workers"
log ""

# 4. Start autoscaler in LIVE mode, logging to the results file
python3 scripts/autoscaler.py >> "$RESULTS_FILE" 2>&1 &
AUTOSCALER_PID=$!
log "[RUN] Autoscaler started LIVE (pid $AUTOSCALER_PID)"

# 5. Fire the producer (REPLAY_SPEED passed through, default 100000 = burst mode)
log "[RUN] Producer starting: $LIMIT comments"
START=$(date +%s)
DATASET_PATH=/data/RC_2019-04.zst REPLAY_SPEED="${REPLAY_SPEED:-100000}" \
  python3 data-provider/producer.py --limit "$LIMIT" >> "$RESULTS_FILE" 2>&1
PROD_END=$(date +%s)
log "[RUN] Producer finished in $((PROD_END-START))s"

# 6. Wait for pipeline to drain (clean count stable 3 checks in a row)
log "[RUN] Waiting for pipeline to drain..."
PREV=0; STABLE=0
while [[ $STABLE -lt 3 ]]; do
  sleep 10
  CLEAN=$(docker exec kafka kafka-run-class.sh kafka.tools.GetOffsetShell \
    --broker-list localhost:9092 --topic reddit.comments.clean 2>/dev/null | \
    awk -F: '{s+=$3} END {print s}')
  RAW=$(docker exec kafka kafka-run-class.sh kafka.tools.GetOffsetShell \
    --broker-list localhost:9092 --topic reddit.comments.raw 2>/dev/null | \
    awk -F: '{s+=$3} END {print s}')
  log "  raw=$RAW clean=$CLEAN lag=$((RAW-CLEAN))"
  [[ "$CLEAN" == "$PREV" ]] && STABLE=$((STABLE+1)) || STABLE=0
  PREV=$CLEAN
done
END=$(date +%s)

# 7. Stop autoscaler, write summary
kill $AUTOSCALER_PID 2>/dev/null || true
log ""
log "==================================================="
log "SUMMARY"
log "  Total comments:      $LIMIT"
log "  Producer time:       $((PROD_END-START))s"
log "  Total pipeline time: $((END-START))s"
log "  Final workers:       $(grep -o 'PARALLELISM_STAGE_2=[0-9]*' docker-compose.yml)"
log "  Scale up events:     $(grep -c 'SCALE UP' "$RESULTS_FILE" || echo 0)"
log "  Scale down events:   $(grep -c 'SCALE DOWN' "$RESULTS_FILE" || echo 0)"
log "==================================================="
log "Results saved to: $RESULTS_FILE"