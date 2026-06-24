# Dashboard Frontend

Next.js 16 frontend for the Reddit Sentiment Analysis Dashboard. Six screens covering real-time sentiment trends, keyword comparison, deep-dive analytics, live stream, pipeline monitoring, and model registry.

## Tech Stack

- **Next.js 16** (App Router, standalone output for Docker)
- **React 19** + **TypeScript**
- **TanStack Query v5** — polling data fetching from backend REST API
- **Recharts 3** — line charts, area charts, bar charts, pie charts
- **shadcn/ui** + **Tailwind CSS v4** — component library and styling
- **pnpm 11** + **Node.js 22** — package manager and runtime

## Screens

| Route | Screen | What it shows |
|-------|--------|---------------|
| `/` | Overview | KPI strip, watchlist table (click any row to deep-dive), top/bottom movers, keyword manager |
| `/compare` | Compare | Multi-keyword sentiment chart, time range selector, pos/neg composition, comment volume, top subreddits, avg pipeline lag |
| `/keyword/[kw]` | Deep-dive | 30-day timeline, sentiment donut, language distribution, sample comments, subreddit pie chart. Switch keyword via pill chips at top. |
| `/stream` | Live Stream | Recent windows polling every 5s, subreddit badges, comment body previews, recent comments feed, avg pipeline lag |
| `/ops` | Ops | Pipeline service health (Kafka + Flink + dashboard), Kafka topics table, Flink jobs list, alert rules |
| `/models` | Model Registry | Version table with accuracy bars, confusion matrix (2×2 grid), drift index per keyword |

## Project Structure

```
dashboard/frontend/
├── app/
│   ├── layout.tsx              # Root layout: sidebar + PipelineHealthBanner
│   ├── page.tsx                # Screen 01 — Overview
│   ├── compare/page.tsx        # Screen 02 — Compare
│   ├── keyword/[name]/page.tsx # Screen 03 — Deep-dive (dynamic route, keyword switcher built-in)
│   ├── stream/page.tsx         # Screen 04 — Live Stream
│   ├── ops/page.tsx            # Screen 05 — Ops
│   └── models/page.tsx         # Screen 06 — Model Registry
├── components/
│   ├── dashboard/
│   │   ├── AppSidebar.tsx      # Sidebar with Deep-dive nav entry
│   │   ├── PipelineHealthBanner.tsx
│   │   ├── WatchlistTable.tsx  # Clickable rows with ChevronRight hint
│   │   ├── KpiStrip.tsx
│   │   ├── SentimentLineChart.tsx
│   │   ├── StackedAreaChart.tsx
│   │   └── VolumeBarChart.tsx
│   └── ui/                     # shadcn/ui primitives
├── hooks/use-queries.ts        # All TanStack Query hooks
├── lib/
│   ├── api.ts                  # Fetch functions
│   └── types.ts                # TypeScript types matching backend shapes
├── Dockerfile
├── next.config.ts              # output: "standalone"
└── pnpm-workspace.yaml         # allowBuilds for native deps (pnpm 11 requirement)
```

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `NEXT_PUBLIC_API_URL` | `http://localhost:8000` | Backend API base URL. **Baked into the JS bundle at build time.** Must be accessible from the user's browser — use VM IP for cloud deployment. |

## Running Locally

### Prerequisites

```bash
# Install pnpm (if not already installed)
npm install -g pnpm
```

### Development server

```bash
cd dashboard/frontend
pnpm install
pnpm dev
```

Open `http://localhost:3000`. Start the backend first (see `dashboard/backend/README.md`).

**Quick start with mock data (no Kafka needed):**

```bash
# Terminal 1 — backend
cd dashboard/backend && USE_MOCK=true uvicorn app.main:app --reload --port 8000

# Terminal 2 — frontend
cd dashboard/frontend && pnpm dev
```

All 6 screens populate with 30 days of mock data including subreddit, language, and latency fields.

### Navigating the dashboard

- **Overview** → click any keyword row to open Deep-dive for that keyword
- **Deep-dive** → use the keyword pill chips in the top-right to switch between keywords without going back
- **Compare** → keyword pills at top, time range tabs (1h/6h/24h/7d/30d), CSV export
- **Sidebar** → "Deep-dive" nav item links directly to the first keyword

### Against a different backend URL

```bash
NEXT_PUBLIC_API_URL=http://192.168.1.100:8000 pnpm dev
```

## Building for Production

```bash
pnpm build
pnpm start
```

## Docker

```bash
# Build (default: backend at localhost:8000)
docker build -t dashboard-frontend .

# Build pointing to a specific backend (required for VM deployment)
docker build \
  --build-arg NEXT_PUBLIC_API_URL=http://<VM_IP>:8000 \
  -t dashboard-frontend .

# Run
docker run -p 3000:3000 dashboard-frontend
```

In the full stack, use `docker compose up dashboard-frontend` from the repo root. For VM deployment, rebuild with the VM IP as shown above.

> `NEXT_PUBLIC_API_URL` is baked at build time — you **must** rebuild the image when the backend IP changes.

## Data Flow

```
Browser → TanStack Query (polling) → NEXT_PUBLIC_API_URL/api/* → FastAPI backend
```

All API calls are client-side (browser fetches). Polling intervals: overview/compare/models 30s, ops/flink 15s, stream 5s, drift 60s.

## Linting

```bash
pnpm lint
```
