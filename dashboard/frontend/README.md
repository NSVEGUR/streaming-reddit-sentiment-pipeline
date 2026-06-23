# Dashboard Frontend

Next.js 16 frontend for the Reddit Sentiment Analysis Dashboard. Six screens covering real-time sentiment trends, keyword comparison, deep-dive analytics, live stream, pipeline monitoring, and model registry.

## Tech Stack

- **Next.js 16** (App Router, standalone output for Docker)
- **React 19** + **TypeScript**
- **TanStack Query v5** — polling data fetching from backend REST API
- **Recharts 3** — line charts, area charts, bar charts
- **shadcn/ui** + **Tailwind CSS v4** — component library and styling
- **pnpm 11** + **Node.js 22** — package manager and runtime

## Screens

| Route | Screen | What it shows |
|-------|--------|---------------|
| `/` | Overview | KPI strip (avg sentiment, total comments, active keywords), watchlist table, top/bottom movers |
| `/compare` | Compare | Multi-keyword sentiment line chart with time range selector (1h → 30d) |
| `/keyword/[kw]` | Deep-dive | Single keyword: sentiment time series, volume bars, stacked positive/negative area |
| `/stream` | Live Stream | Latest sentiment windows polling in near-real-time |
| `/ops` | Ops | Pipeline service health banner, Kafka topics table |
| `/models` | Model Registry | Model version table with accuracy bars, A/B comparison lines |

## Project Structure

```
dashboard/frontend/
├── app/
│   ├── layout.tsx          # Root layout: sidebar + PipelineHealthBanner
│   ├── page.tsx            # Screen 01 — Overview
│   ├── compare/page.tsx    # Screen 02 — Compare
│   ├── keyword/[kw]/       # Screen 03 — Deep-dive (dynamic route)
│   ├── stream/page.tsx     # Screen 04 — Live Stream
│   ├── ops/page.tsx        # Screen 05 — Ops
│   └── models/page.tsx     # Screen 06 — Model Registry
├── components/
│   ├── dashboard/          # Feature components (charts, tables, panels)
│   └── ui/                 # shadcn/ui primitives (button, card, badge, etc.)
├── hooks/
│   └── use-queries.ts      # All TanStack Query hooks (one per API endpoint)
├── lib/
│   ├── api.ts              # Fetch functions — reads NEXT_PUBLIC_API_URL
│   └── types.ts            # TypeScript types matching backend response shapes
├── Dockerfile
├── next.config.ts          # output: "standalone" for Docker
└── .env.production         # Default NEXT_PUBLIC_API_URL for production builds
```

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `NEXT_PUBLIC_API_URL` | `http://localhost:8000` | Backend API base URL. Baked into the JS bundle at **build time**. Must be accessible from the user's browser. |

> This variable is embedded at build time — you cannot change it at runtime without rebuilding. For Docker, pass it as a build arg (see below).

## Running Locally

### Prerequisites

```bash
# Install pnpm (if not already installed)
npm install -g pnpm
# or: corepack enable && corepack prepare pnpm@latest --activate
```

### Development server

```bash
cd dashboard/frontend
pnpm install
pnpm dev
```

Open `http://localhost:3000`. The frontend points to `http://localhost:8000` by default, so start the backend first (see `dashboard/backend/README.md`).

**Quick start with mock data (no Kafka needed):**

```bash
# Terminal 1 — backend
cd dashboard/backend && USE_MOCK=true uvicorn app.main:app --reload --port 8000

# Terminal 2 — frontend
cd dashboard/frontend && pnpm dev
```

All 6 screens populate immediately with 30 days of mock data.

### Against a different backend URL

```bash
NEXT_PUBLIC_API_URL=http://192.168.1.100:8000 pnpm dev
```

Note: `NEXT_PUBLIC_API_URL` in `.env.production` only applies to `pnpm build`, not `pnpm dev`. For dev, pass it inline or via `.env.local`.

## Building for Production

```bash
pnpm build
pnpm start    # serves the built app locally
```

The build writes a self-contained bundle to `.next/standalone/` (used by the Dockerfile).

## Docker

```bash
# Build (default: backend at localhost:8000)
docker build -t dashboard-frontend .

# Build pointing to a specific backend (e.g. VM deployment)
docker build \
  --build-arg NEXT_PUBLIC_API_URL=http://192.168.1.100:8000 \
  -t dashboard-frontend .

# Run
docker run -p 3000:3000 dashboard-frontend
```

In the full stack, use `docker compose up dashboard-frontend` from the repo root — the service is already wired in `docker-compose.yml` with `NEXT_PUBLIC_API_URL=http://localhost:8000`.

> For VM deployment: rebuild the image with `--build-arg NEXT_PUBLIC_API_URL=http://<VM_IP>:8000` so the browser fetches from the correct host.

## Data Flow

```
Browser → TanStack Query (polling) → NEXT_PUBLIC_API_URL/api/* → FastAPI backend
```

All API calls are client-side (browser fetches). The backend URL must be reachable from the user's machine, not just from inside a container. Polling intervals vary by screen — overview polls every 30s, stream polls every 5s.

## Linting

```bash
pnpm lint
```
