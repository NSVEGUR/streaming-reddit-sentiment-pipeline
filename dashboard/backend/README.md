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
│   ├── redis_client.py  # Keyword groups, backfill status/requested-at persistence
│   ├── routers/
│   │   ├── sentiment.py # GET /api/sentiment, /api/sentiment/compare, /api/overview
│   │   ├── keywords.py  # GET/POST /api/keywords, POST /api/backfill-status
│   │   ├── pipeline.py  # GET /api/pipeline/status, /api/kafka/topics, /api/flink/jobs, /api/alerts
│   │   └── models.py    # GET /api/health, /api/models, /api/models/drift
│   ├── kafka/
│   │   ├── consumer.py  # Daemon thread - reads sentiment.results → store
│   │   └── producer.py  # Publishes keyword list → sentiment.keyword.requests; publishes new-keyword scans → sentiment.backfill.requests
│   └── mock/
│       ├── data.py      # 30-day deterministic mock data (720 windows × 6 keywords)
│       └── producer.py  # CLI script to pump mock Schema C messages to real Kafka
├── Dockerfile
└── pyproject.toml
```

## Environment Variables

| Variable               | Default                  | Description                                                                                                                                                                          |
| ---------------------- | ------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `USE_MOCK`             | `true`                   | `true` = mock data, no Kafka needed. `false` = live Kafka consumer.                                                                                                                  |
| `KAFKA_BROKER`         | `localhost:9094`         | Kafka bootstrap server. Inside Docker: `kafka:9092`.                                                                                                                                 |
| `KAFKA_CONSUMER_GROUP` | `group.dashboard`        | Kafka consumer group ID.                                                                                                                                                             |
| `MODEL_REGISTRY_PATH`  | `/models`                | Path to model registry directory (written by P4).                                                                                                                                    |
| `WINDOW_SECONDS`       | `3600`                   | Aggregation window size in seconds.                                                                                                                                                  |
| `REDIS_URL`            | `redis://localhost:6379` | Redis connection string. Persists active keywords, keyword groups, sentiment data history, and backfill request/status (production mode only; falls back gracefully if unreachable). |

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

The server seeds 30 days of mock data at startup. All endpoints respond immediately with realistic data including subreddit, language, and processing latency fields.

### Production mode (real Kafka)

Requires Kafka running at `localhost:9094` (use `docker compose up zookeeper kafka -d` from repo root).

```bash
USE_MOCK=false KAFKA_BROKER=localhost:9094 MODEL_REGISTRY_PATH=../../models \
  uvicorn app.main:app --reload --port 8000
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

| Method | Path                               | Description                                                                                                          |
| ------ | ---------------------------------- | -------------------------------------------------------------------------------------------------------------------- |
| `GET`  | `/api/health`                      | Liveness probe - returns `{"status": "ok"}`                                                                          |
| `GET`  | `/api/overview`                    | Global KPIs: avg sentiment, total comments, movers                                                                   |
| `GET`  | `/api/keywords`                    | All tracked keywords with latest stats, including `backfill_status` (`"running"\|"done"\|"failed"\|null`)            |
| `POST` | `/api/keywords`                    | Update keyword set; publishes Schema D in production; triggers a backfill scan for any keyword with no existing data |
| `POST` | `/api/backfill-status`             | Internal callback from ml-inference reporting a finished/failed backfill job - not for frontend use                  |
| `GET`  | `/api/sentiment?keyword=X`         | Time series for one keyword (includes subreddit, language, latency)                                                  |
| `GET`  | `/api/sentiment/compare?kw=X&kw=Y` | Multi-keyword comparison with optional `range`                                                                       |
| `GET`  | `/api/pipeline/status`             | Health status of all pipeline services (HTTP + Kafka AdminClient probe)                                              |
| `GET`  | `/api/kafka/topics`                | Kafka topic metrics (partitions, lag, rate)                                                                          |
| `GET`  | `/api/flink/jobs`                  | Flink job list (proxies jobmanager:8081 in production)                                                               |
| `GET`  | `/api/alerts`                      | Threshold-based sentiment alerts (warn < 55%, critical < 40%)                                                        |
| `GET`  | `/api/models`                      | Model version list with accuracy, f1, confusion matrix                                                               |
| `GET`  | `/api/models/drift`                | Drift index - std deviation of positive_pct per keyword over 7d                                                      |

Interactive docs available at `http://localhost:8000/docs` when running.

`backfill_status` on `GET /api/keywords` is computed from Redis (`redis_client.py`) plus a
request-timestamp timeout fallback - a keyword is reported `"failed"` if no completion signal
arrives within `_BACKFILL_TIMEOUT_SECONDS` (3600s) of the request, so a crashed ml-inference
container doesn't leave a keyword stuck showing `"running"` forever.

## Schema C Fields Stored

The consumer stores all Schema C optional context fields from P5:

| Field                   | Type          | Description                                                 |
| ----------------------- | ------------- | ----------------------------------------------------------- |
| `subreddit`             | `str \| null` | Source subreddit of the triggering comment                  |
| `original_body`         | `str \| null` | Text of the comment that triggered this window update       |
| `language`              | `str \| null` | Language detected by P3 (`"en"`, `"de"`, `"unknown"`, etc.) |
| `processing_latency_ms` | `int`         | Computed at receive time: `now - window_end_utc` in ms      |

### Display Smoothing

`store.py`'s `get_all_keywords_summary()`/`get_overview()` compute the displayed "positive %" by
blending backward across consecutive windows (summing `positive_count`/`negative_count`) until the
combined sample reaches `_MIN_SAMPLE_FOR_DISPLAY = 20`, rather than trusting a single window's own
raw percentage. A window with only 1-3 matching comments (common for low-volume keywords right
after an hourly window boundary ticks over) can otherwise read exactly 0%/50%/100% by chance,
unrelated to the keyword's actual sentiment.

## Model Registry

In production mode the backend reads `$MODEL_REGISTRY_PATH/*/metadata.json` (written by P4's training script). Current trained models:

```
models/
├── v1/   accuracy=0.776  trained on 10K sample  (4.6K labeled)
├── v2/   accuracy=0.840  trained on 50K sample  (23K labeled)  ← latest
└── latest → v2
```

To retrain a new version from sample data:

```bash
python ml/training/label_data.py --input docs/sample_clean_random_50K.jsonl --output ml/training/data/labeled.jsonl
PYTHONPATH=. python ml/training/train.py --input ml/training/data/labeled.jsonl --registry ./models --version v3 --notes "..."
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

In the full stack, use `docker compose up dashboard-backend` from the repo root.

## Kafka Topics

| Topic                         | Direction    | Schema                                                                                            |
| ----------------------------- | ------------ | ------------------------------------------------------------------------------------------------- |
| `sentiment.results`           | **consumed** | Schema C - windowed sentiment aggregates per keyword                                              |
| `sentiment.keyword.requests`  | **produced** | Schema D - active keyword list from user                                                          |
| `sentiment.backfill.requests` | **produced** | Triggers ml-inference's bounded historical scan for a newly-tracked keyword with no existing data |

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
  "model_version": "v2",
  "subreddit": "r/Android",
  "original_body": "This phone is amazing",
  "language": "en",
  "created_utc": 1554076800
}
```
