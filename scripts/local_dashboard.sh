#!/usr/bin/env bash
# local_dashboard.sh — Local development & full-Docker runner
#
# MODES:
#   Infra-only (dev mode):  Kafka+Flink in Docker, backend+frontend run locally
#   Full Docker:            Everything in Docker (production-like)
#
# COMMANDS:
#   start              Start infra only (Kafka, Flink, preprocessing, ml-inference)
#   start-all          Start everything in Docker including dashboard backend+frontend
#   stop               Stop containers, KEEP Kafka data
#   reset              Wipe ALL data + restart infra fresh (full clean slate)
#   backend            Run backend locally (infra must be up)
#   frontend           Run frontend locally (backend must be up)
#   producer           Feed 500K comments (demo default, ~3-5 min, full dashboard)
#   producer --quick   Feed 200K comments (~1-2 min, basic dashboard)
#   producer --all     Feed full dataset, no limit (~8 hrs at real measured throughput;
#                      see Docker Resource Requirements in root README first)
#   producer --limit N Feed exactly N comments
#   status             Show containers + topic sizes + URLs
#
# RESTART SCENARIOS:
#   Keep data, restart backend+frontend only:
#     ./scripts/local_dashboard.sh backend    (local)
#     docker compose restart dashboard-backend dashboard-frontend  (Docker)
#
#   Keep data, restart infra too:
#     ./scripts/local_dashboard.sh stop && ./scripts/local_dashboard.sh start
#
#   Full wipe + fresh start:
#     ./scripts/local_dashboard.sh reset

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ZST_FILE="${DATASET_PATH:-$HOME/Downloads/RC_2019-04.zst}"
KAFKA_BROKER_LOCAL="localhost:9094"

# 500K = good full dashboard (all keywords with multiple windows each, ~3-5 min total
#        under normal load, measured post checkpoint/throughput fixes)
# 200K = quick demo check (keywords visible, fewer windows, ~1-2 min total)
DEFAULT_LIMIT=500000
DEFAULT_SPEED=500

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; CYAN='\033[0;36m'; BOLD='\033[1m'; NC='\033[0m'

info()    { echo -e "${CYAN}[INFO]${NC}  $*"; }
success() { echo -e "${GREEN}[OK]${NC}    $*"; }
warn()    { echo -e "${YELLOW}[WARN]${NC}  $*"; }
error()   { echo -e "${RED}[ERROR]${NC} $*"; exit 1; }
header()  { echo -e "\n${BOLD}${GREEN}$*${NC}\n"; }

# ── helpers ───────────────────────────────────────────────────────────────────

INFRA_SERVICES="zookeeper kafka flink-jobmanager flink-taskmanager preprocessing ml-inference kafka-ui redis redis-insight"
ALL_SERVICES="zookeeper kafka flink-jobmanager flink-taskmanager preprocessing ml-inference kafka-ui redis redis-insight dashboard-backend dashboard-frontend"

wait_for_kafka() {
    info "Waiting for Kafka topics to be ready..."
    local retries=30
    while [[ $retries -gt 0 ]]; do
        if docker exec kafka kafka-topics.sh --list --bootstrap-server localhost:9092 2>/dev/null | grep -q "sentiment.results"; then
            success "Kafka topics ready."
            # Extra 3s buffer so topic metadata propagates before backend consumer connects
            sleep 3
            return 0
        fi
        sleep 3; retries=$((retries - 1))
    done
    warn "Kafka topics may not be ready — continuing anyway."
}

restart_backend_after_kafka() {
    # Restart dashboard-backend so its Kafka consumer re-assigns partitions
    # after Kafka is fully ready (avoids "0 partitions" issue)
    if docker ps --format "{{.Names}}" 2>/dev/null | grep -q "dashboard-backend"; then
        info "Restarting dashboard-backend to ensure Kafka consumer picks up all partitions..."
        docker compose restart dashboard-backend 2>/dev/null
        success "Backend restarted."
    fi
}

start_infra() {
    header "Starting infrastructure (Kafka, Flink, preprocessing, ml-inference)"
    cd "$REPO_ROOT"
    docker compose up -d $INFRA_SERVICES
    wait_for_kafka
    success "Infra up → Kafka UI: http://localhost:8080 | Flink UI: http://localhost:8081 | RedisInsight: http://localhost:5540"
    echo ""
    echo "Now run in separate terminals:"
    echo -e "  ${CYAN}./scripts/local_dashboard.sh backend${NC}   (local backend, hot-reload)"
    echo -e "  ${CYAN}./scripts/local_dashboard.sh frontend${NC}  (local frontend, hot-reload)"
    echo -e "  ${CYAN}./scripts/local_dashboard.sh producer${NC}  (feed 500K comments)"
}

start_all_docker() {
    header "Starting everything in Docker (production-like)"
    cd "$REPO_ROOT"
    docker compose up -d $ALL_SERVICES
    wait_for_kafka
    restart_backend_after_kafka
    success "All services up → Dashboard: http://localhost:3000 | API: http://localhost:8000"
    echo ""
    echo -e "Run producer from local terminal:"
    echo -e "  ${CYAN}./scripts/local_dashboard.sh producer${NC}"
}

stop_services() {
    header "Stopping containers (Kafka data preserved)"
    cd "$REPO_ROOT"
    docker compose down
    success "Stopped. Data is safe in Docker volumes."
    echo -e "  To wipe data too: ${YELLOW}docker compose down -v${NC}"
}

reset_all() {
    header "FULL RESET — wiping all data"
    warn "This will delete ALL Kafka data, processed comments, and sentiment results."
    read -p "Are you sure? (yes/no): " confirm
    [[ "$confirm" == "yes" ]] || { info "Cancelled."; exit 0; }
    cd "$REPO_ROOT"
    docker compose down -v
    success "All data wiped. Run './scripts/local_dashboard.sh start' when ready."
}

run_setup() {
    header "Installing all local dependencies"

    info "[1/3] Backend — uv sync (dashboard/backend)"
    cd "$REPO_ROOT/dashboard/backend"
    uv sync
    success "Backend deps installed → .venv at dashboard/backend/.venv"

    info "[2/3] Frontend — pnpm install (dashboard/frontend)"
    cd "$REPO_ROOT/dashboard/frontend"
    pnpm install
    success "Frontend deps installed"

    info "[3/3] Data provider — pip install (data-provider)"
    cd "$REPO_ROOT/data-provider"
    pip install -r requirements.txt
    success "Data provider deps installed (zstandard, confluent-kafka)"

    echo ""
    success "All dependencies installed. You're ready to run."
}

run_backend() {
    header "Starting backend locally (hot-reload, port 8000)"
    cd "$REPO_ROOT/dashboard/backend"
    info "Syncing dependencies..."
    uv sync --quiet
    info "Activating .venv at $(pwd)/.venv"
    source .venv/bin/activate
    info "Starting uvicorn..."
    USE_MOCK=false \
    KAFKA_BROKER=$KAFKA_BROKER_LOCAL \
    MODEL_REGISTRY_PATH=../../models \
    uvicorn app.main:app --reload --port 8000
}

run_frontend() {
    header "Starting frontend locally (hot-reload, port 3000)"
    cd "$REPO_ROOT/dashboard/frontend"
    pnpm dev
}

run_producer() {
    local limit=$DEFAULT_LIMIT
    local speed=$DEFAULT_SPEED
    local unlimited=false

    shift  # remove 'producer' from args
    while [[ $# -gt 0 ]]; do
        case "$1" in
            --all)       unlimited=true; speed=100; shift ;;
            --quick)     limit=200000; shift ;;
            --limit)     limit="$2"; shift 2 ;;
            --limit=*)   limit="${1#*=}"; shift ;;
            --speed)     speed="$2"; shift 2 ;;
            --speed=*)   speed="${1#*=}"; shift ;;
            *) warn "Unknown: $1"; shift ;;
        esac
    done

    [[ -f "$ZST_FILE" ]] || error "Dataset not found: $ZST_FILE\nSet DATASET_PATH or place RC_2019-04.zst in ~/Downloads/"

    cd "$REPO_ROOT/data-provider"

    if [[ "$unlimited" == true ]]; then
        header "Full dataset — no limit (speed ${speed}x, several hours)"
        info "Dataset: $ZST_FILE"
        DATASET_PATH="$ZST_FILE" KAFKA_BROKER=$KAFKA_BROKER_LOCAL REPLAY_SPEED=$speed python producer.py
    else
        header "Feeding ${limit} comments (speed ${speed}x)"
        info "Dataset: $ZST_FILE"
        DATASET_PATH="$ZST_FILE" KAFKA_BROKER=$KAFKA_BROKER_LOCAL REPLAY_SPEED=$speed python producer.py --limit "$limit"
        echo ""
        success "Producer done. Preprocessing and ml-inference are still catching up."
        echo "  Watch progress: ./scripts/local_dashboard.sh status"
    fi
}

show_status() {
    header "Pipeline status"

    info "=== Containers ==="
    cd "$REPO_ROOT"
    docker compose ps --format "table {{.Name}}\t{{.Status}}" 2>/dev/null || docker compose ps

    echo ""
    info "=== Kafka topic sizes ==="
    for topic in reddit.comments.raw reddit.comments.filtered reddit.comments.clean sentiment.results sentiment.backfill.requests; do
        count=$(docker exec kafka kafka-run-class.sh kafka.tools.GetOffsetShell \
            --broker-list localhost:9092 --topic "$topic" 2>/dev/null \
            | awk -F: '{sum+=$3} END{print sum}') 2>/dev/null || count=0
        printf "  %-35s %s messages\n" "$topic" "${count:-0}"
    done

    echo ""
    info "=== Backend health ==="
    curl -sf http://localhost:8000/api/health 2>/dev/null && echo "" || warn "Backend not reachable (start it first)"

    echo ""
    info "=== URLs ==="
    printf "  %-20s %s\n" "Dashboard"   "http://localhost:3000"
    printf "  %-20s %s\n" "API docs"    "http://localhost:8000/docs"
    printf "  %-20s %s\n" "Kafka UI"    "http://localhost:8080"
    printf "  %-20s %s\n" "Flink UI"    "http://localhost:8081"
    printf "  %-20s %s\n" "RedisInsight" "http://localhost:5540"
}

print_help() {
    echo ""
    echo -e "${BOLD}Usage:${NC} ./scripts/local_dashboard.sh <command> [options]"
    echo ""
    echo -e "${BOLD}Commands:${NC}"
    printf "  %-30s %s\n" "setup"             "Install all deps (backend uv sync, frontend pnpm, producer pip)"
    printf "  %-30s %s\n" "start"             "Start infra in Docker (backend+frontend run locally)"
    printf "  %-30s %s\n" "start-all"         "Start EVERYTHING in Docker (production-like)"
    printf "  %-30s %s\n" "stop"              "Stop containers, keep Kafka data"
    printf "  %-30s %s\n" "reset"             "Wipe ALL data and exit (run start separately)"
    printf "  %-30s %s\n" "backend"           "Run backend locally with hot-reload"
    printf "  %-30s %s\n" "frontend"          "Run frontend locally with hot-reload"
    printf "  %-30s %s\n" "producer"          "Feed 500K comments (default demo)"
    printf "  %-30s %s\n" "producer --quick"  "Feed 200K comments (faster check)"
    printf "  %-30s %s\n" "producer --all"    "Feed full dataset, no limit"
    printf "  %-30s %s\n" "producer --limit N" "Feed exactly N comments"
    printf "  %-30s %s\n" "status"            "Show containers + topic sizes + URLs"
    echo ""
    echo -e "${BOLD}Restart scenarios:${NC}"
    printf "  %-40s %s\n" "Keep data, restart only backend+frontend:" ""
    printf "  %-40s %s\n" ""  "  ./scripts/local_dashboard.sh backend   (local)"
    printf "  %-40s %s\n" ""  "  docker compose restart dashboard-backend  (Docker)"
    printf "  %-40s %s\n" "Keep data, restart infra too:" ""
    printf "  %-40s %s\n" ""  "  ./scripts/local_dashboard.sh stop && start"
    printf "  %-40s %s\n" "Full wipe, start from zero:" ""
    printf "  %-40s %s\n" ""  "  ./scripts/local_dashboard.sh reset"
    echo ""
    echo -e "${BOLD}Env vars:${NC}"
    printf "  %-20s %s\n" "DATASET_PATH" "Path to RC_2019-04.zst (default: ~/Downloads/)"
    echo ""
    echo -e "${BOLD}Time estimates (500K comments):${NC}"
    printf "  %-30s %s\n" "Producer done:"       "under a minute at speed 500+ (measured; producer isn't the bottleneck)"
    printf "  %-30s %s\n" "Full dashboard:"       "~3-5 min total under normal load (measured post checkpoint/throughput fixes)"
    printf "  %-30s %s\n" ""                     "Actual time depends on available CPU/memory - see Docker Resource"
    printf "  %-30s %s\n" ""                     "Requirements in the root README for large-run guidance."
    echo ""
    echo -e "${BOLD}Time estimates (200K --quick):${NC}"
    printf "  %-30s %s\n" "Full dashboard:"       "~1-2 min total under normal load"
    echo ""
    echo -e "${BOLD}Typical dev workflow:${NC}"
    echo "  T1: ./scripts/local_dashboard.sh start"
    echo "  T2: ./scripts/local_dashboard.sh backend"
    echo "  T3: ./scripts/local_dashboard.sh frontend"
    echo "  T4: ./scripts/local_dashboard.sh producer"
    echo ""
    echo -e "${BOLD}Full Docker workflow:${NC}"
    echo "  T1: ./scripts/local_dashboard.sh start-all"
    echo "  T2: ./scripts/local_dashboard.sh producer"
}

# ── main ──────────────────────────────────────────────────────────────────────

COMMAND="${1:-help}"

case "$COMMAND" in
    start)       start_infra ;;
    start-all)   start_all_docker ;;
    stop)        stop_services ;;
    reset)       reset_all ;;
    setup)       run_setup ;;
    backend)     run_backend ;;
    frontend)    run_frontend ;;
    producer)    run_producer "$@" ;;
    status)      show_status ;;
    help|--help|-h|*) print_help ;;
esac
