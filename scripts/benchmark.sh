#!/bin/bash
LIMIT=$1

echo "========================================"
echo "BENCHMARK STARTING"
echo "  Comments:     $LIMIT"
echo "  Started at:   $(date)"
echo "========================================"

echo "[1/4] Clearing old messages from topics..."
docker compose stop preprocessing 2>/dev/null

for topic in reddit.comments.raw reddit.comments.filtered reddit.comments.clean sentiment.results; do
    docker exec kafka kafka-topics.sh --bootstrap-server localhost:9092 --delete --topic $topic 2>/dev/null
done

# consumer groups remember old offsets even after topics are recreated,
# which causes stale-offset problems - clear them too
docker exec kafka kafka-consumer-groups.sh --bootstrap-server localhost:9092 --delete --group group.preprocessing.stage1 2>/dev/null
docker exec kafka kafka-consumer-groups.sh --bootstrap-server localhost:9092 --delete --group group.preprocessing.stage2 2>/dev/null
sleep 5

docker exec kafka kafka-topics.sh --bootstrap-server localhost:9092 --create --topic reddit.comments.raw --partitions 5 --replication-factor 1
docker exec kafka kafka-topics.sh --bootstrap-server localhost:9092 --create --topic reddit.comments.filtered --partitions 5 --replication-factor 1
docker exec kafka kafka-topics.sh --bootstrap-server localhost:9092 --create --topic reddit.comments.clean --partitions 5 --replication-factor 1
docker exec kafka kafka-topics.sh --bootstrap-server localhost:9092 --create --topic sentiment.results --partitions 5 --replication-factor 1
echo "Topics and consumer groups cleared."

echo "[2/4] Starting Flink preprocessing..."
docker compose up -d preprocessing
sleep 10
echo "Flink is ready and waiting for messages..."

echo "[3/4] Starting producer NOW — parallel processing!"
START=$(date +%s)
echo "Start time: $(date)"

DATASET_PATH=/data/RC_2019-04.zst python3 data-provider/producer.py --limit $LIMIT

PRODUCER_END=$(date +%s)
PRODUCER_TIME=$((PRODUCER_END - START))
echo "Producer finished in ${PRODUCER_TIME}s"

echo "[4/4] Waiting for Flink to catch up..."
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

for topic in reddit.comments.raw reddit.comments.filtered reddit.comments.clean sentiment.results; do
    echo ""
    echo "$topic:"
    docker exec kafka kafka-run-class.sh kafka.tools.GetOffsetShell \
        --broker-list localhost:9092 \
        --topic $topic 2>/dev/null | \
        awk -F: '{printf "  Partition %s: %s messages\n", $2, $3}'
done
echo "========================================"