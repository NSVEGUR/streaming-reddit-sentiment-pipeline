#!/bin/bash
LIMIT=$1

echo "========================================"
echo "BENCHMARK STARTING"
echo "  Comments:     $LIMIT"
echo "  Started at:   $(date)"
echo "========================================"

echo "[1/3] Starting Flink preprocessing..."
docker compose up -d preprocessing
sleep 10
echo "Flink is ready and waiting for messages..."

echo "[2/3] Starting producer NOW — parallel processing!"
START=$(date +%s)
echo "Start time: $(date)"

DATASET_PATH=/data/RC_2019-04.zst python3 data-provider/producer.py --limit $LIMIT

PRODUCER_END=$(date +%s)
PRODUCER_TIME=$((PRODUCER_END - START))
echo "Producer finished in ${PRODUCER_TIME}s"

echo "[3/3] Waiting for Flink to catch up..."
PREV_COUNT=0
STABLE=0

while [ $STABLE -lt 3 ]; do
    sleep 5
    RAW_COUNT=$(docker exec kafka kafka-run-class.sh kafka.tools.GetOffsetShell \
        --broker-list localhost:9092 \
        --topic reddit.comments.raw 2>/dev/null | \
        awk -F: '{sum += $3} END {print sum}')
    FILTERED_COUNT=$(docker exec kafka kafka-run-class.sh kafka.tools.GetOffsetShell \
        --broker-list localhost:9092 \
        --topic reddit.comments.filtered 2>/dev/null | \
        awk -F: '{sum += $3} END {print sum}')
    CLEAN_COUNT=$(docker exec kafka kafka-run-class.sh kafka.tools.GetOffsetShell \
        --broker-list localhost:9092 \
        --topic reddit.comments.clean 2>/dev/null | \
        awk -F: '{sum += $3} END {print sum}')
    echo "  Raw: $RAW_COUNT | Filtered: $FILTERED_COUNT | Cleaned: $CLEAN_COUNT | Remaining: $((RAW_COUNT - CLEAN_COUNT))"
    if [ "$CLEAN_COUNT" == "$PREV_COUNT" ]; then
        STABLE=$((STABLE + 1))
    else
        STABLE=0
    fi
    PREV_COUNT=$CLEAN_COUNT
done

END=$(date +%s)
TOTAL_TIME=$((END - START))
THROUGHPUT=$((LIMIT / TOTAL_TIME))
LAG=$((TOTAL_TIME - PRODUCER_TIME))

echo ""
echo "========================================"
echo "BENCHMARK RESULTS"
echo "  Comments sent:        $LIMIT"
echo "  Comments filtered:    $FILTERED_COUNT"
echo "  Comments cleaned:     $CLEAN_COUNT"
echo "  Producer time:        ${PRODUCER_TIME}s"
echo "  Total pipeline time:  ${TOTAL_TIME}s"
echo "  Flink lag:            ${LAG}s"
echo "  Throughput:           ${THROUGHPUT} msg/s"
echo "  Finished at:          $(date)"
echo "========================================"

echo ""
echo "========================================"
echo "PARTITION BREAKDOWN"
echo "========================================"

echo ""
echo "reddit.comments.raw:"
docker exec kafka kafka-run-class.sh kafka.tools.GetOffsetShell \
    --broker-list localhost:9092 \
    --topic reddit.comments.raw 2>/dev/null | \
    awk -F: '{printf "  Partition %s: %s messages\n", $2, $3}'

echo ""
echo "reddit.comments.filtered:"
docker exec kafka kafka-run-class.sh kafka.tools.GetOffsetShell \
    --broker-list localhost:9092 \
    --topic reddit.comments.filtered 2>/dev/null | \
    awk -F: '{printf "  Partition %s: %s messages\n", $2, $3}'

echo ""
echo "reddit.comments.clean:"
docker exec kafka kafka-run-class.sh kafka.tools.GetOffsetShell \
    --broker-list localhost:9092 \
    --topic reddit.comments.clean 2>/dev/null | \
    awk -F: '{printf "  Partition %s: %s messages\n", $2, $3}'

echo ""
echo "sentiment.results:"
docker exec kafka kafka-run-class.sh kafka.tools.GetOffsetShell \
    --broker-list localhost:9092 \
    --topic sentiment.results 2>/dev/null | \
    awk -F: '{printf "  Partition %s: %s messages\n", $2, $3}'
echo "========================================"

mkdir -p docs/benchmark_results
echo "$LIMIT,$FILTERED_COUNT,$CLEAN_COUNT,$PRODUCER_TIME,$TOTAL_TIME,$THROUGHPUT,$(date)" \
    >> docs/benchmark_results/results.csv
echo "Results saved to docs/benchmark_results/results.csv"
