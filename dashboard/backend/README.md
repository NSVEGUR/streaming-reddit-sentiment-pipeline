# Dashboard Backend

FastAPI backend for the Reddit Sentiment Analysis Dashboard. Serves aggregated sentiment data to the frontend via REST, consumes Schema C messages from Kafka in production, and publishes keyword requests (Schema D) when the user changes the tracked keyword set.

## Tech Stack

- **Python 3.12** + **FastAPI** (ASGI via uvicorn)
- **confluent-kafka** for Kafka consumer/producer (requires `librdkafka` system library)
- **uv** for dependency management
- **pydantic-settings** for environment-based configuration

## Project Structure

```
dashboard/backend/
├── app/
│   ├── main.py          # FastAPI app, CORS, lifespan (startup/shutdown)
│   ├── config.py        # Settings from env vars (USE_MOCK, KAFKA_BROKER, etc.)
│   ├── store.py         # Thread-safe in-memory data store (shared by consumer + mock)
│   ├── routers/
│   │   ├── sentiment.py # GET /api/sentiment, /api/sentiment/compare, /api/overview
│   │   ├── keywords.py  # GET/POST /api/keywords
│   │   ├── pipeline.py  # GET /api/pipeline/status, /api/kafka/topics
│   │   └── models.py    # GET /api/health, /api/models
│   ├── kafka/
│   │   ├── consumer.py  # Daemon thread — reads sentiment.results → store
│   │   └── producer.py  # Publishes keyword list → sentiment.keyword.requests
│   └── mock/
│       ├── data.py      # 30-day deterministic mock data (720 windows × 6 keywords)
│       └── producer.py  # CLI script to pump mock Schema C messages to real Kafka
├── Dockerfile
└── pyproject.toml
```

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `USE_MOCK` | `true` | `true` = mock data, no Kafka needed. `false` = live Kafka consumer. |
| `KAFKA_BROKER` | `localhost:9094` | Kafka bootstrap server. Inside Docker: `kafka:9092`. |
| `KAFKA_CONSUMER_GROUP` | `group.dashboard` | Kafka consumer group ID. |
| `MODEL_REGISTRY_PATH` | `/models` | Path to model registry directory (written by P4). |
| `WINDOW_SECONDS` | `3600` | Aggregation window size in seconds. |

## Running Locally

### Prerequisites

```bash
# Install uv (if not already installed)
curl -LsSf https://astral.sh/uv/install.sh | sh

# Install librdkafka (required for confluent-kafka, only needed in production mode)
brew install librdkafka        # macOS
# apt-get install librdkafka-dev  # Debian/Ubuntu
```

### Mock mode (no Kafka required)

```bash
cd dashboard/backend
uv sync
USE_MOCK=true uvicorn app.main:app --reload --port 8000
```

The server seeds 30 days of mock data at startup. All endpoints respond immediately.

### Production mode (real Kafka)

Requires Kafka running at `localhost:9094` (use `docker compose up zookeeper kafka -d` from repo root).

```bash
USE_MOCK=false KAFKA_BROKER=localhost:9094 uvicorn app.main:app --reload --port 8000
```

The Kafka consumer starts as a daemon thread. If the broker is unreachable within 8 seconds it automatically falls back to mock data.

### Testing the Kafka path with mock data

Use the built-in producer script to pump Schema C messages to a real Kafka topic without needing P5/Flink:

```bash
# All 6 keywords at 5 messages/second (easy to watch in browser)
python -m app.mock.producer --broker localhost:9094 --speed 5

# Subset of keywords, faster
python -m app.mock.producer --keywords Android Apple --speed 50
```

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/api/health` | Liveness probe — returns `{"status": "ok"}` |
| `GET` | `/api/overview` | Global KPIs: avg sentiment, total comments, movers |
| `GET` | `/api/keywords` | All tracked keywords with latest stats |
| `POST` | `/api/keywords` | Update keyword set; publishes Schema D in production |
| `GET` | `/api/sentiment?keyword=X` | Time series for one keyword |
| `GET` | `/api/sentiment/compare?kw=X&kw=Y` | Multi-keyword comparison |
| `GET` | `/api/pipeline/status` | Health status of all pipeline services |
| `GET` | `/api/kafka/topics` | Kafka topic metrics (partitions, lag, rate) |
| `GET` | `/api/models` | Model version list from registry |

Interactive docs available at `http://localhost:8000/docs` when running.

## Model Registry

In production mode the backend reads `$MODEL_REGISTRY_PATH/*/metadata.json` (written by P4's training script). Each version directory looks like:

```
models/
└── v1/
    ├── metadata.json   # version, accuracy, f1, trained_at_utc, etc.
    ├── model.pkl
    └── vectorizer.pkl
```

To test Screen 06 (Model Registry) against real data without Docker:

```bash
mkdir -p /tmp/models/v1
echo '{"version":"v1","trained_at_utc":1554076800,"training_samples":8000,"accuracy":0.84,"f1":0.82,"embedding":"tfidf","notes":"Test"}' \
  > /tmp/models/v1/metadata.json
MODEL_REGISTRY_PATH=/tmp/models USE_MOCK=false uvicorn app.main:app --reload
```

## Docker

```bash
# Build
docker build -t dashboard-backend .

# Run (mock mode)
docker run -p 8000:8000 -e USE_MOCK=true dashboard-backend

# Run (production mode, Kafka in Docker network)
docker run -p 8000:8000 \
  -e USE_MOCK=false \
  -e KAFKA_BROKER=kafka:9092 \
  -e MODEL_REGISTRY_PATH=/models \
  -v ./models:/models \
  --network bd26_project_w1_a_default \
  dashboard-backend
```

In the full stack, use `docker compose up dashboard-backend` from the repo root — the service is already wired in `docker-compose.yml`.

## Kafka Topics

| Topic | Direction | Schema |
|-------|-----------|--------|
| `sentiment.results` | **consumed** | Schema C — windowed sentiment aggregates per keyword |
| `sentiment.keyword.requests` | **produced** | Schema D — active keyword list from user |

Schema C message shape (per `CONTRACTS.md §5`):

```json
{
  "keyword": "Android",
  "window_start_utc": 1554076800,
  "window_end_utc": 1554080400,
  "positive_count": 212,
  "negative_count": 88,
  "total_count": 300,
  "positive_pct": 70.7,
  "negative_pct": 29.3,
  "model_version": "v1"
}
```
