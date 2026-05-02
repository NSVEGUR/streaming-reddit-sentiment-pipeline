# P2 Guide — Infrastructure & DevOps (Kafka + Flink)
## Module M2 | Weight: 15% | Owner: P2
> Read `CONTRACTS.md` first. This guide only covers your piece.
> You are the backbone — every other person depends on your services being up.

---

## Your Job in One Sentence

Stand up Kafka, Flink, and all supporting services in Docker so every other team member
can run `docker-compose up` and have a working environment in under 5 minutes.

---

## What You Consume (Inputs)

Nothing from other team members — you are the foundation layer.
You depend only on public Docker images.

---

## What You Produce (Outputs)

| Output | Who uses it | What they need |
|---|---|---|
| Running Kafka broker | P1, P3, P5, P6 | `kafka:9092` inside Docker, `localhost:9094` from host |
| Kafka topics pre-created | P1, P3, P5 | Topics listed in CONTRACTS.md Section 2 |
| Running Flink cluster | P3, P5 | JobManager at `http://localhost:8081` |
| `docker-compose.yml` | Everyone | `docker-compose up` starts everything |
| `docs/endpoints.md` | Everyone | Reference card for all service URLs and ports |

---

## Step-by-Step: What to Build

### Step 1 — Kafka + Zookeeper

```yaml
# docker-compose.yml (you own and maintain this file at repo root)
version: "3.8"

services:

  zookeeper:
    image: bitnami/zookeeper:3.8
    container_name: zookeeper
    environment:
      - ALLOW_ANONYMOUS_LOGIN=yes
    ports:
      - "2181:2181"
    healthcheck:
      test: ["CMD", "zkServer.sh", "status"]
      interval: 10s
      timeout: 5s
      retries: 5

  kafka:
    image: bitnami/kafka:3.5
    container_name: kafka
    depends_on:
      zookeeper:
        condition: service_healthy
    ports:
      - "9094:9094"
    environment:
      - KAFKA_CFG_ZOOKEEPER_CONNECT=zookeeper:2181
      - KAFKA_CFG_LISTENERS=INTERNAL://:9092,EXTERNAL://:9094
      - KAFKA_CFG_ADVERTISED_LISTENERS=INTERNAL://kafka:9092,EXTERNAL://localhost:9094
      - KAFKA_CFG_LISTENER_SECURITY_PROTOCOL_MAP=INTERNAL:PLAINTEXT,EXTERNAL:PLAINTEXT
      - KAFKA_CFG_INTER_BROKER_LISTENER_NAME=INTERNAL
      - KAFKA_CFG_AUTO_CREATE_TOPICS_ENABLE=false  # we create topics explicitly
      - ALLOW_PLAINTEXT_LISTENER=yes
    healthcheck:
      test: ["CMD", "kafka-topics.sh", "--bootstrap-server", "localhost:9092", "--list"]
      interval: 15s
      timeout: 10s
      retries: 10
```

### Step 2 — Topic creation script

Create topics **automatically on startup** using an init container.
Never rely on auto-topic creation (`AUTO_CREATE_TOPICS_ENABLE=false` is intentional —
it prevents typos in topic names from silently creating wrong topics).

```yaml
  kafka-init:
    image: bitnami/kafka:3.5
    container_name: kafka-init
    depends_on:
      kafka:
        condition: service_healthy
    entrypoint: ["/bin/bash", "-c"]
    command: |
      "
      echo 'Creating Kafka topics...'
      kafka-topics.sh --bootstrap-server kafka:9092 --create --if-not-exists \
        --topic reddit.comments.raw --partitions 3 --replication-factor 1
      kafka-topics.sh --bootstrap-server kafka:9092 --create --if-not-exists \
        --topic reddit.comments.clean --partitions 3 --replication-factor 1
      kafka-topics.sh --bootstrap-server kafka:9092 --create --if-not-exists \
        --topic sentiment.keyword.requests --partitions 1 --replication-factor 1 \
        --config cleanup.policy=compact
      kafka-topics.sh --bootstrap-server kafka:9092 --create --if-not-exists \
        --topic sentiment.results --partitions 1 --replication-factor 1
      echo 'Topics created.'
      kafka-topics.sh --bootstrap-server kafka:9092 --list
      "
    restart: "no"
```

### Step 3 — Flink cluster

```yaml
  flink-jobmanager:
    image: flink:1.18-scala_2.12-java11
    container_name: flink-jobmanager
    ports:
      - "8081:8081"
    command: jobmanager
    environment:
      - |
        FLINK_PROPERTIES=
        jobmanager.rpc.address: flink-jobmanager
        taskmanager.numberOfTaskSlots: 4
    healthcheck:
      test: ["CMD", "curl", "-f", "http://localhost:8081/overview"]
      interval: 15s
      timeout: 10s
      retries: 10

  flink-taskmanager:
    image: flink:1.18-scala_2.12-java11
    container_name: flink-taskmanager
    depends_on:
      flink-jobmanager:
        condition: service_healthy
    command: taskmanager
    environment:
      - |
        FLINK_PROPERTIES=
        jobmanager.rpc.address: flink-jobmanager
        taskmanager.numberOfTaskSlots: 4
```

### Step 4 — Shared model volume

P4 writes models here; P5 reads from here.

```yaml
  # Add to the bottom of docker-compose.yml
volumes:
  model-registry:
    driver: local

# Then mount this volume in ml-trainer and ml-inference services:
# volumes:
#   - model-registry:/models
```

### Step 5 — Stub service entries (placeholders for other team members)

Add these to `docker-compose.yml` as commented-out stubs. Each person fills in
their own service when ready.

```yaml
  # --- P1 fills this in ---
  # data-provider:
  #   build: ./data-provider
  #   environment:
  #     - KAFKA_BROKER=kafka:9092
  #     - REPLAY_SPEED=10.0
  #     - DATASET_PATH=/data/RC_2019-04.zst
  #   volumes:
  #     - /path/to/dataset:/data
  #   depends_on:
  #     kafka-init:
  #       condition: service_completed_successfully

  # --- P3 fills this in ---
  # preprocessing:
  #   build: ./preprocessing
  #   environment:
  #     - KAFKA_BROKER=kafka:9092

  # --- P4 fills this in ---
  # ml-trainer:
  #   build: ./ml/training
  #   environment:
  #     - MODEL_REGISTRY_PATH=/models
  #   volumes:
  #     - model-registry:/models

  # --- P5 fills this in ---
  # ml-inference:
  #   build: ./ml/inference
  #   environment:
  #     - KAFKA_BROKER=kafka:9092
  #     - MODEL_REGISTRY_PATH=/models
  #   volumes:
  #     - model-registry:/models

  # --- P6 fills this in ---
  # dashboard-backend:
  #   build: ./dashboard/backend
  #   ports:
  #     - "8000:8000"
  #   environment:
  #     - KAFKA_BROKER=kafka:9092
  # dashboard-frontend:
  #   build: ./dashboard/frontend
  #   ports:
  #     - "3000:3000"
```

### Step 6 — Helper scripts

Create `scripts/` directory with these files:

```bash
# scripts/setup.sh — run once after cloning the repo
#!/bin/bash
echo "Starting infrastructure..."
docker-compose up -d zookeeper kafka kafka-init flink-jobmanager flink-taskmanager
echo "Waiting for Kafka to be ready..."
sleep 20
echo "Verifying topics..."
docker exec kafka kafka-topics.sh --bootstrap-server localhost:9092 --list
echo "Flink UI: http://localhost:8081"
echo "Kafka from host: localhost:9094"
echo "Kafka inside Docker: kafka:9092"
```

```bash
# scripts/teardown.sh — clean stop
#!/bin/bash
docker-compose down -v
echo "All services stopped and volumes removed."
```

```bash
# scripts/health_check.sh — run before every integration session
#!/bin/bash
echo "=== Kafka Topics ==="
docker exec kafka kafka-topics.sh --bootstrap-server localhost:9092 --list

echo "=== Flink Overview ==="
curl -s http://localhost:8081/overview | python3 -m json.tool

echo "=== Message counts ==="
docker exec kafka kafka-run-class.sh kafka.tools.GetOffsetShell \
  --broker-list localhost:9092 --topic reddit.comments.raw
docker exec kafka kafka-run-class.sh kafka.tools.GetOffsetShell \
  --broker-list localhost:9092 --topic reddit.comments.clean
docker exec kafka kafka-run-class.sh kafka.tools.GetOffsetShell \
  --broker-list localhost:9092 --topic sentiment.keyword.requests
docker exec kafka kafka-run-class.sh kafka.tools.GetOffsetShell \
  --broker-list localhost:9092 --topic sentiment.results
```

---

## Integration Points — Read This Carefully

### Week 1: Your first and most critical task
Get Kafka and Flink running locally and **verify with a hello-world test** before
telling anyone else the environment is ready.

```python
# test_connectivity.py — run this yourself to confirm everything works
from confluent_kafka import Producer, Consumer

# Test producer
p = Producer({"bootstrap.servers": "localhost:9094"})
p.produce("reddit.comments.raw", key=b"test", value=b'{"test": true}')
p.flush()
print("Producer: OK")

# Test consumer
c = Consumer({
    "bootstrap.servers": "localhost:9094",
    "group.id":          "test-group",
    "auto.offset.reset": "earliest"
})
c.subscribe(["reddit.comments.raw"])
msg = c.poll(timeout=5.0)
if msg and not msg.error():
    print(f"Consumer: OK — received: {msg.value()}")
else:
    print("Consumer: no message received (may be OK if topic is empty)")
c.close()
```

### Your handoffs to other members

**→ P1 (Week 1):** Tell P1 the Kafka broker is ready. Share `scripts/setup.sh`.
Confirm P1 can produce a test message from their machine.

**→ P3 (Week 2):** Tell P3 how to submit a Flink job. Document this in `docs/endpoints.md`.

**→ Everyone (Week 1):** Commit `docker-compose.yml` with at least Kafka + Flink stubs.
This is the single most important commit of the whole project for unblocking others.

### Flink job submission (document this for P3 and P5)

```bash
# How P3 and P5 submit their Flink jobs
# First, copy the JAR/Python file into the Flink container, then:
docker exec flink-jobmanager flink run \
  --jobmanager localhost:8081 \
  /path/to/job.jar

# Or via Flink REST API (easier for Python jobs):
curl -X POST http://localhost:8081/jars/upload \
  -H "Expect:" \
  -F "jarfile=@/path/to/job.jar"
```

---

## docs/endpoints.md (you write this)

```markdown
# Service Endpoints

| Service | Local URL | Docker-internal URL |
|---|---|---|
| Kafka | localhost:9094 | kafka:9092 |
| Flink UI | http://localhost:8081 | http://flink-jobmanager:8081 |
| Dashboard | http://localhost:3000 | http://dashboard-frontend:3000 |
| Backend API | http://localhost:8000 | http://dashboard-backend:8000 |

## Kafka Topics
- reddit.comments.raw — 3 partitions
- reddit.comments.clean — 3 partitions
- sentiment.keyword.requests — 1 partition, compacted
- sentiment.results — 1 partition

## Useful commands
docker exec kafka kafka-console-consumer \
  --bootstrap-server localhost:9092 \
  --topic reddit.comments.raw \
  --from-beginning \
  --max-messages 5
```

---

## Your Weekly Deliverables

| Week | What to have working |
|---|---|
| 1 | `docker-compose.yml` with Kafka + Flink committed. `scripts/setup.sh` working. Topics created. `docs/endpoints.md` written. |
| 2 | Hello-world Flink job reading from Kafka works. All team members can run setup.sh. |
| 3 | `scripts/health_check.sh` working. Checkpoint 1 supported. |
| 5 | All service stubs in docker-compose filled in by respective owners. Full stack runs with `docker-compose up`. |
| 6–8 | Cloud deployment: migrate docker-compose to cloud VM or Kubernetes. Public URL live. |

---

## Common Pitfalls

- **Kafka advertised listener is the #1 source of pain.** Inside Docker, services
  must use `kafka:9092`. From your laptop, use `localhost:9094`. If you mix these up,
  producers will connect but messages won't route correctly.
- **Topic auto-creation causes silent bugs.** Keep `AUTO_CREATE_TOPICS_ENABLE=false`.
  If someone gets a "topic not found" error, they should come to you, not create it themselves.
- **Flink and Python:** Flink is a Java tool. For Python (PyFlink), P3 and P5 need
  `apache-flink` pip package. Coordinate with them on the Flink version — must match
  exactly between the Docker image and the pip package.
- **Volume persistence:** The model registry volume must persist between container
  restarts. Use a named volume (not a bind mount) so it survives `docker-compose restart`.
