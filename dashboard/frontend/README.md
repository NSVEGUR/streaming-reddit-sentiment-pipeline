# Dashboard Frontend

Next.js 16 frontend for the Reddit Sentiment Analysis Dashboard. Four views covering a
live overview, multi-keyword comparison, per-keyword deep-dive, and a unified system view
(pipeline health, model registry, live comment stream).

## Tech Stack

- **Next.js 16** (App Router, standalone output for Docker)
- **React 19** + **TypeScript**
- **TanStack Query v5** - polling data fetching from the backend REST API
- **Recharts 3** - line, area, bar, pie, and donut charts
- **shadcn/ui** + **Tailwind CSS v4** - component library and styling
- **pnpm** + **Node.js 22** - package manager and runtime

## Screens

| Route             | Screen    | What it shows                                                                                                                                                                                                         |
| ----------------- | --------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `/`               | Overview  | KPI strip, watchlist table (click a row to deep-dive), keyword-group leaderboard, keyword & group manager                                                                                                             |
| `/compare`        | Compare   | Multi-keyword sentiment line chart, time range tabs (1h/6h/24h/7d/30d), group-highlight, pos/neg composition, comment volume, top subreddits, avg pipeline lag, 24h top gainer/loser cards                            |
| `/keyword/[name]` | Deep-dive | 30-day timeline, sentiment donut, time-of-day pattern, language distribution, sample comments, subreddit breakdown. Switch keyword via pill chips without leaving the page.                                           |
| `/system`         | System    | Tabbed view (`?tab=`) - **Ops**: pipeline service health, Kafka topics, Flink jobs, alert rules. **Models**: version table with accuracy/F1, confusion matrix, drift index. **Stream**: live comment feed (~5s poll). |

## Project Structure

```
dashboard/frontend/
├── app/
│   ├── layout.tsx              # Root layout: sidebar + PipelineHealthBanner
│   ├── page.tsx                # Overview
│   ├── compare/page.tsx        # Compare
│   ├── keyword/[name]/page.tsx # Deep-dive (dynamic route)
│   └── system/page.tsx         # System (Ops / Models / Stream tabs)
├── components/
│   ├── dashboard/
│   │   ├── app-sidebar.tsx         # Nav: Overview, Compare, Deep-dive, System
│   │   ├── pipeline-health-banner.tsx
│   │   ├── kpi-strip.tsx
│   │   ├── watchlist-table.tsx     # Clickable rows with backfill-status badge
│   │   ├── group-leaderboard.tsx   # Per-group sentiment gradient + drill-in
│   │   ├── keyword-manager.tsx     # Dialog (desktop) / Drawer (mobile) - add/remove keywords & groups
│   │   ├── sentiment-line-chart.tsx
│   │   ├── stacked-area-chart.tsx
│   │   ├── volume-bar-chart.tsx
│   │   ├── system-ops-tab.tsx
│   │   ├── system-models-tab.tsx
│   │   ├── system-stream-tab.tsx
│   │   └── placeholder-section.tsx # Disabled-state placeholder for gated features
│   └── ui/                     # shadcn/ui primitives
├── hooks/
│   ├── use-queries.ts          # All TanStack Query hooks (polling intervals below)
│   └── use-mobile.ts           # Responsive breakpoint hook (Dialog ↔ Drawer)
├── lib/
│   ├── api.ts                  # Fetch functions
│   ├── types.ts                # TypeScript types matching backend response shapes
│   ├── chart-colors.ts         # Sentiment/categorical color scales, color-theme aware
│   └── hooks/use-color-theme.ts
├── Dockerfile
├── next.config.ts              # output: "standalone"
└── pnpm-workspace.yaml         # allowBuilds for native deps (sharp, msw, unrs-resolver)
```

## Environment Variables

| Variable              | Default                 | Description                                                                                                                                                |
| --------------------- | ----------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `NEXT_PUBLIC_API_URL` | `http://localhost:8000` | Backend API base URL. **Baked into the JS bundle at build time.** Must be reachable from the user's browser - use the VM's public IP for cloud deployment. |

## Running Locally

### Prerequisites

```bash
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
# Terminal 1 - backend
cd dashboard/backend && USE_MOCK=true uvicorn app.main:app --reload --port 8000

# Terminal 2 - frontend
cd dashboard/frontend && pnpm dev
```

All views populate with 30 days of mock data across 6 default keywords in 6 default groups.

### Navigating the dashboard

- **Overview** → click any watchlist row to open Deep-dive for that keyword
- **Deep-dive** → keyword pill chips at the top switch keywords without navigating away
- **Compare** → keyword pills, time range tabs, group-highlight dropdown, CSV export
- **System** → tab state lives in the URL (`/system?tab=ops|models|stream`)
- **Keyboard shortcuts** (from Overview): `c` Compare, `o` System/Ops, `m` System/Models, `s` System/Stream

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

In the full stack, use `docker compose up dashboard-frontend` from the repo root. For VM
deployment, rebuild with the VM IP as shown above.

> `NEXT_PUBLIC_API_URL` is baked in at build time - you **must** rebuild the image whenever
> the backend's address changes.

## Data Flow

```
Browser → TanStack Query (polling) → NEXT_PUBLIC_API_URL/api/* → FastAPI backend
```

All API calls are client-side (browser fetches). Polling intervals: overview / keywords /
sentiment / compare / Flink jobs / alerts 30s, pipeline status / Kafka topics 15s, models /
drift 60s, live stream 5s.

## Linting

```bash
pnpm lint
```
