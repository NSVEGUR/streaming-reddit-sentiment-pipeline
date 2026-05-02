# P6 Guide — Dashboard + Backend API + Cloud Deployment
## Module M6 | Weight: 20% | Owner: P6
> Read `CONTRACTS.md` first. This guide only covers your piece.
> You are the integration coordinator and the public face of the project.
> You depend on P5's output topic, but you can build 80% of this before P5 is done.

---

## Your Job in One Sentence

Build a web dashboard where a user enters two keywords and sees real-time sentiment
charts, backed by an API that reads from Kafka, all deployed to a public cloud URL.

---

## What You Consume (Inputs)

| Input | Where | Schema |
|---|---|---|
| Kafka topic `sentiment.results` | `kafka:9092` (P5's output) | **Schema C** in CONTRACTS.md |
| `docs/mock_results_producer.py` | Git repo (P5, Week 4) | Fake Schema C data for dev |

---

## What You Produce (Outputs)

| Output | Where | Who uses it |
|---|---|---|
| Web dashboard | `http://localhost:3000` (local), public URL (cloud) | Graders, demo audience |
| REST API | `http://localhost:8000` | Dashboard frontend |
| Keyword requests | Kafka topic `sentiment.keyword.requests` | P5 |
| Docker images | DockerHub (public) | Graders |
| Public URL | README.md | Graders |

---

## Step-by-Step: What to Build

### Step 1 — Backend API (FastAPI)

The backend reads from Kafka and stores results in memory (or a lightweight DB),
then exposes a simple REST API.

```python
# dashboard/backend/main.py
import json
import os
import threading
import time
from collections import defaultdict
from fastapi import FastAPI, Body, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from confluent_kafka import Consumer, Producer, KafkaError

app = FastAPI()

# Allow the frontend (different port) to call this API
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # tighten this in production
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

# In-memory store: keyword -> list of data points (sorted by window_start_utc)
_store: dict[str, list[dict]] = defaultdict(list)
_store_lock = threading.Lock()

BROKER = os.getenv("KAFKA_BROKER", "localhost:9094")
_producer = Producer({"bootstrap.servers": BROKER})


def kafka_consumer_thread():
    """Runs in background. Reads from sentiment.results and updates _store."""
    c = Consumer({
        "bootstrap.servers": BROKER,
        "group.id":          "group.dashboard",
        "auto.offset.reset": "earliest",
    })
    c.subscribe(["sentiment.results"])
    print("Kafka consumer thread started.")

    while True:
        msg = c.poll(timeout=1.0)
        if msg is None:
            continue
        if msg.error():
            if msg.error().code() == KafkaError._PARTITION_EOF:
                continue
            print(f"Kafka error: {msg.error()}")
            continue

        try:
            result = json.loads(msg.value().decode("utf-8"))
            keyword = result["keyword"]
            point = {
                "window_start_utc": result["window_start_utc"],
                "window_end_utc":   result["window_end_utc"],
                "positive_pct":     result["positive_pct"],
                "negative_pct":     result["negative_pct"],
                "total_count":      result["total_count"],
            }
            with _store_lock:
                # Upsert by keyword + window. P5 may publish improved aggregate
                # updates for the same window as more comments arrive.
                replaced = False
                for i, existing in enumerate(_store[keyword]):
                    if existing["window_start_utc"] == point["window_start_utc"]:
                        _store[keyword][i] = point
                        replaced = True
                        break
                if not replaced:
                    _store[keyword].append(point)
                _store[keyword].sort(key=lambda p: p["window_start_utc"])
        except Exception as e:
            print(f"Error processing message: {e}")


@app.on_event("startup")
def startup_event():
    t = threading.Thread(target=kafka_consumer_thread, daemon=True)
    t.start()


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/sentiment")
def get_sentiment(keyword: str, limit: int = 100):
    """
    Returns sentiment time series for a given keyword.
    Example: GET /api/sentiment?keyword=Android&limit=50
    """
    with _store_lock:
        data = _store.get(keyword, [])
        data_points = data[-limit:]  # return most recent N windows

    return {
        "keyword":     keyword,
        "data_points": data_points,
    }


@app.get("/api/keywords")
def get_known_keywords():
    """Returns all keywords that have been seen so far."""
    with _store_lock:
        return {"keywords": list(_store.keys())}


@app.post("/api/keywords")
def set_keywords(payload: dict = Body(...)):
    """Publishes the latest dashboard keyword pair for P5 to track."""
    keywords = [k.strip() for k in payload.get("keywords", []) if isinstance(k, str) and k.strip()]
    keywords = keywords[:10]
    if not keywords:
        raise HTTPException(status_code=400, detail="At least one keyword is required.")
    msg = {"keywords": keywords, "requested_at_utc": int(time.time())}
    _producer.produce(
        "sentiment.keyword.requests",
        key="active-keywords",
        value=json.dumps(msg).encode("utf-8"),
    )
    _producer.poll(0)
    return {"keywords": keywords, "published": True}
```

Run locally with:
```bash
pip install fastapi uvicorn confluent-kafka
uvicorn main:app --reload --port 8000
```

### Step 2 — Frontend (plain HTML + Chart.js prototype)

Simple single-page app. Two keyword inputs, two charts.

```html
<!-- dashboard/frontend/index.html (single file, no build step needed for prototype) -->
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <title>Sentiment Analysis Dashboard</title>
  <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
  <style>
    body { font-family: sans-serif; max-width: 1100px; margin: 40px auto; padding: 0 20px; background: #f8fafc; }
    h1 { color: #0f172a; }
    .controls { display: flex; gap: 12px; margin: 24px 0; }
    input { padding: 10px 14px; border: 1px solid #cbd5e1; border-radius: 6px; font-size: 15px; width: 200px; }
    button { padding: 10px 20px; background: #3b82f6; color: white; border: none; border-radius: 6px; cursor: pointer; font-size: 15px; }
    button:hover { background: #2563eb; }
    .charts { display: grid; grid-template-columns: 1fr 1fr; gap: 24px; margin-top: 24px; }
    .chart-card { background: white; border-radius: 10px; padding: 20px; box-shadow: 0 1px 4px rgba(0,0,0,0.08); }
    canvas { max-height: 260px; }
    .status { color: #64748b; font-size: 13px; margin-top: 8px; }
  </style>
</head>
<body>
  <h1>Reddit Sentiment Analysis</h1>
  <p>Enter two keywords to compare sentiment over time.</p>

  <div class="controls">
    <input id="kw1" type="text" value="Android" placeholder="Keyword 1">
    <input id="kw2" type="text" value="Apple" placeholder="Keyword 2">
    <button onclick="fetchAndRender()">Analyze</button>
  </div>

  <div class="charts">
    <div class="chart-card">
      <h3 id="title1">Android</h3>
      <canvas id="chart1"></canvas>
      <p class="status" id="status1">—</p>
    </div>
    <div class="chart-card">
      <h3 id="title2">Apple</h3>
      <canvas id="chart2"></canvas>
      <p class="status" id="status2">—</p>
    </div>
  </div>

  <script>
    const API = window.API_BASE_URL || `${window.location.protocol}//${window.location.hostname}:8000`;
    let chart1 = null, chart2 = null;

    function formatTs(utc) {
      return new Date(utc * 1000).toLocaleDateString("en-GB", {month:"short", day:"numeric", hour:"2-digit"});
    }

    function buildChart(canvasId, keyword, dataPoints) {
      const ctx = document.getElementById(canvasId).getContext("2d");
      const labels = dataPoints.map(d => formatTs(d.window_start_utc));
      const posData = dataPoints.map(d => d.positive_pct);
      const negData = dataPoints.map(d => d.negative_pct);
      const totalData = dataPoints.map(d => d.total_count);

      return new Chart(ctx, {
        type: "line",
        data: {
          labels,
          datasets: [
            { label: "Positive %", data: posData, borderColor: "#22c55e", backgroundColor: "rgba(34,197,94,0.1)", tension: 0.3, fill: true },
            { label: "Negative %", data: negData, borderColor: "#ef4444", backgroundColor: "rgba(239,68,68,0.1)", tension: 0.3, fill: true },
          ]
        },
        options: {
          responsive: true,
          scales: { y: { min: 0, max: 100, ticks: { callback: v => v + "%" } } },
          plugins: { legend: { position: "bottom" } }
        }
      });
    }

    async function fetchKeyword(keyword, chartIndex) {
      const res = await fetch(`${API}/api/sentiment?keyword=${encodeURIComponent(keyword)}&limit=50`);
      const data = await res.json();
      const points = data.data_points;

      document.getElementById(`title${chartIndex}`).textContent = keyword;
      document.getElementById(`status${chartIndex}`).textContent =
        points.length > 0
          ? `${points.length} time windows. Latest: ${points[points.length-1].positive_pct}% positive.`
          : "No data yet — keep the pipeline running.";

      const canvasId = `chart${chartIndex}`;
      const canvas = document.getElementById(canvasId);
      const existing = chartIndex === 1 ? chart1 : chart2;
      if (existing) existing.destroy();

      const newChart = buildChart(canvasId, keyword, points);
      if (chartIndex === 1) chart1 = newChart; else chart2 = newChart;
    }

    async function fetchAndRender() {
      const kw1 = document.getElementById("kw1").value.trim();
      const kw2 = document.getElementById("kw2").value.trim();
      if (!kw1 || !kw2) { alert("Please enter both keywords."); return; }
      await fetch(`${API}/api/keywords`, {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({keywords: [kw1, kw2]})
      });
      await Promise.all([fetchKeyword(kw1, 1), fetchKeyword(kw2, 2)]);
    }

    // Auto-refresh every 30 seconds
    fetchAndRender();
    setInterval(fetchAndRender, 30000);
  </script>
</body>
</html>
```

### Step 3 — Dockerize the backend

```dockerfile
# dashboard/backend/Dockerfile
FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
```

`requirements.txt`:
```
fastapi==0.110.0
uvicorn==0.29.0
confluent-kafka==2.3.0
```

### Step 4 — Dockerize the frontend

```dockerfile
# dashboard/frontend/Dockerfile
FROM nginx:1.25-alpine
COPY index.html /usr/share/nginx/html/index.html
EXPOSE 80
```

In `docker-compose.yml`, map the frontend container to host port 3000:

```yaml
dashboard-frontend:
  build: ./dashboard/frontend
  ports:
    - "3000:80"
```

For a polished final deployment, put the backend behind the same origin with
Nginx reverse proxying `/api` to `dashboard-backend:8000`. That removes CORS and
port-8000 browser issues. The simpler two-port setup above is fine for local
checkpoint testing.

### Step 5 — Cloud deployment

**Recommended: single VM approach (simplest for a student project)**

```bash
# On your cloud VM (e.g. GCP e2-medium, AWS t3.small, Azure B2s — all have free tier)
# 1. Install Docker + Docker Compose
curl -fsSL https://get.docker.com | sh
sudo apt-get install -y docker-compose-plugin

# 2. Clone your repo
git clone https://collaborating.tuhh.de/your-team/repo.git
cd repo

# 3. Start everything
docker compose up -d

# 4. Open firewall ports
# GCP: gcloud compute firewall-rules create allow-web --allow tcp:3000,8000
# AWS: Edit security group to allow inbound 3000, 8000
# Azure: Network Security Group rule for ports 3000, 8000

# 5. Your public URL
curl http://<VM_EXTERNAL_IP>:3000
```

**Add to README:**
```markdown
## Cloud Deployment

Public URL: http://<YOUR_IP>:3000

Backend API: http://<YOUR_IP>:8000/api/health

To pull and run:
docker pull <your-dockerhub-username>/dashboard-backend:latest
docker pull <your-dockerhub-username>/dashboard-frontend:latest
docker compose up -d
```

Do not expose Kafka or the Flink UI publicly unless a tutor explicitly asks for it.
They should stay private to the VM/network.

### Step 6 — Push Docker images to DockerHub

```bash
# Build and push (each team member pushes their own service)
docker build -t <your-dockerhub-user>/dashboard-backend:latest ./dashboard/backend
docker push <your-dockerhub-user>/dashboard-backend:latest

docker build -t <your-dockerhub-user>/dashboard-frontend:latest ./dashboard/frontend
docker push <your-dockerhub-user>/dashboard-frontend:latest

# Tag with version too
docker tag <your-dockerhub-user>/dashboard-backend:latest \
           <your-dockerhub-user>/dashboard-backend:v1
docker push <your-dockerhub-user>/dashboard-backend:v1

docker tag <your-dockerhub-user>/dashboard-frontend:latest \
           <your-dockerhub-user>/dashboard-frontend:v1
docker push <your-dockerhub-user>/dashboard-frontend:v1
```

---

## Integration Points — Read This Carefully

### Week 1–2: You don't need anyone yet

Start with the frontend + backend against the mock producer.
You can build and test 80% of this without talking to P3, P4, or P5.

```bash
# Get mock data flowing immediately
python docs/mock_results_producer.py  # P5 commits this in Week 4
# In the meantime, write your own mock:
python -c "
from confluent_kafka import Producer
import json
p = Producer({'bootstrap.servers': 'localhost:9094'})
p.produce('sentiment.keyword.requests', key='active-keywords',
          value=json.dumps({'keywords': ['Android', 'Apple'], 'requested_at_utc': 1554076800}).encode())
for i in range(20):
    p.produce('sentiment.results', value=json.dumps({
        'keyword': 'Android', 'window_start_utc': 1554076800 + i*3600,
        'window_end_utc': 1554080400 + i*3600,
        'positive_count': 70, 'negative_count': 30, 'total_count': 100,
        'positive_pct': 70.0, 'negative_pct': 30.0, 'model_version': 'mock'
    }).encode())
p.flush()
print('done')
"
```

### Your handoff dependency from P5

P5 commits `mock_results_producer.py` in Week 4. Until then, use your own inline mock above.
When P5's real Flink inference operator is running (Week 6), switch your backend
to point at the real `sentiment.results` topic. No code changes needed — it's the same topic.

### Integration Checkpoint 3 (end of Week 7)

With all 6 people: full cloud pipeline running. Open the dashboard at the public URL.
Type "Android" and "Apple". Charts must update with real data.

---

## Your Weekly Deliverables

| Week | What to have working |
|---|---|
| 1 | Stack decided (FastAPI + plain HTML or React). Repo skeleton committed. |
| 2 | Backend API running locally against mock data. `/api/sentiment` returns data. |
| 3 | Frontend showing two charts against mock data. Auto-refresh every 30s. |
| 5 | Backend + frontend Dockerized. Runs via `docker-compose up`. |
| 7 | Cloud VM provisioned. Full stack deployed. Public URL live. Checkpoint 3 passed. |
| 8 | DockerHub images pushed (public). README has pull commands and URL. |
| 9 | 24h uptime confirmed. Presentation demo rehearsed. |

---

## Common Pitfalls

- **CORS errors** will block your browser from calling the API. The `CORSMiddleware`
  in the backend fixes this — don't remove it.
- **Kafka inside Docker vs outside:** The backend container uses `kafka:9092`
  (Docker internal). If you run the backend locally (not in Docker), use `localhost:9094`.
  Use the `KAFKA_BROKER` environment variable to switch.
- **"No data yet" on the dashboard:** This just means the `sentiment.results` topic
  is empty. Run the mock producer to verify the pipeline is working before blaming P5.
- **Cloud VM stops when you close the terminal.** Use `docker compose up -d` (detached)
  or run inside a `tmux` session.
- **DockerHub images must be public** for graders to pull them. Set visibility to
  "Public" in DockerHub settings, not just push them.
