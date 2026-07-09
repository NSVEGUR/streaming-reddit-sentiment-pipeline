#!/usr/bin/env bash
# cloud_dashboard.sh — GCP VM runner for end-to-end pipeline testing
#
# Run this on the VM (Ubuntu/Debian). It handles Docker install, full-pipeline
# startup, dataset feeding, and teardown.
#
# COMMANDS:
#   install        Install Docker + Docker Compose (run once, needs sudo)
#   start-all      Build images and start every service (auto-detects VM IP)
#   producer       Feed .zst dataset through the pipeline
#   producer --quick    Feed 200K comments (~1-2 min, measured post throughput fixes)
#   producer --limit N  Feed exactly N comments
#   producer --all       Feed full dataset, no limit (~8 hrs at real measured throughput -
#                        make sure the VM has enough memory, see below)
#   status         Show containers + topic sizes + URLs
#   stop           Stop containers, keep data
#   reset          Wipe ALL data (volumes) and stop
#   teardown       Full cleanup: stop, remove images, remove Docker data
#
# ENVIRONMENT:
#   DATASET_PATH   Path to RC_2019-04.zst  (default: ~/RC_2019-04.zst)
#   VM_IP          Override auto-detected public IP (optional)
#   REPO_URL       Git repo URL            (default: GitHub HTTPS URL)
#
# TYPICAL VM FLOW:
#   1. Upload .zst:  gcloud compute scp ~/Downloads/RC_2019-04.zst <vm>:~/
#   2. SSH into VM:  gcloud compute ssh <vm>
#   3. Clone repo:   git clone <repo_url>  &&  cd <repo_dir>
#   4.               ./scripts/cloud_dashboard.sh install    # one-time
#   5.               ./scripts/cloud_dashboard.sh start-all
#   6.               ./scripts/cloud_dashboard.sh producer
#   7. When done:    ./scripts/cloud_dashboard.sh teardown

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ZST_FILE="${DATASET_PATH:-$HOME/RC_2019-04.zst}"

DEFAULT_LIMIT=500000
DEFAULT_SPEED=500

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; CYAN='\033[0;36m'; BOLD='\033[1m'; NC='\033[0m'

info()    { echo -e "${CYAN}[INFO]${NC}  $*"; }
success() { echo -e "${GREEN}[OK]${NC}    $*"; }
warn()    { echo -e "${YELLOW}[WARN]${NC}  $*"; }
error()   { echo -e "${RED}[ERROR]${NC} $*"; exit 1; }
header()  { echo -e "\n${BOLD}${GREEN}$*${NC}\n"; }

# ── IP detection ───────────────────────────────────────────────────────────────

detect_vm_ip() {
    if [[ -n "${VM_IP:-}" ]]; then
        echo "$VM_IP"
        return
    fi
    # GCP metadata server (fast, authoritative)
    local ip
    ip=$(curl -sf --connect-timeout 2 \
        "http://metadata.google.internal/computeMetadata/v1/instance/network-interfaces/0/access-configs/0/externalIp" \
        -H "Metadata-Flavor: Google" 2>/dev/null) && { echo "$ip"; return; }
    # fallback: ask ifconfig.me
    ip=$(curl -sf --connect-timeout 5 "https://ifconfig.me" 2>/dev/null) && { echo "$ip"; return; }
    # last resort: hostname -I first address
    hostname -I | awk '{print $1}'
}

# ── helpers ────────────────────────────────────────────────────────────────────

wait_for_kafka() {
    info "Waiting for Kafka topics to be ready..."
    local retries=30
    while [[ $retries -gt 0 ]]; do
        if docker exec kafka kafka-topics.sh --list --bootstrap-server localhost:9092 2>/dev/null | grep -q "sentiment.results"; then
            success "Kafka topics ready."
            sleep 3  # buffer for metadata propagation
            return 0
        fi
        sleep 3; retries=$((retries - 1))
    done
    warn "Kafka topics may not be ready — continuing anyway."
}

restart_backend_after_kafka() {
    if docker ps --format "{{.Names}}" 2>/dev/null | grep -q "dashboard-backend"; then
        info "Restarting dashboard-backend so Kafka consumer picks up all partitions..."
        docker compose restart dashboard-backend 2>/dev/null
        success "Backend restarted."
    fi
}

# ── commands ───────────────────────────────────────────────────────────────────

install_docker() {
    header "Installing Docker + Docker Compose (needs sudo)"

    if command -v docker &>/dev/null; then
        success "Docker already installed: $(docker --version)"
    else
        info "Installing Docker via get.docker.com..."
        curl -fsSL https://get.docker.com | sudo sh
        sudo usermod -aG docker "$USER"
        success "Docker installed. You may need to log out and back in for group membership."
    fi

    # Docker Compose v2 (plugin)
    if docker compose version &>/dev/null; then
        success "Docker Compose already available: $(docker compose version)"
    else
        info "Installing Docker Compose plugin..."
        sudo apt-get install -y docker-compose-plugin
        success "Docker Compose installed."
    fi

    # Python 3 + pip (for data-provider producer)
    if ! command -v python3 &>/dev/null; then
        info "Installing Python 3..."
        sudo apt-get update -y && sudo apt-get install -y python3 python3-pip
    fi
    info "Installing data-provider Python deps..."
    cd "$REPO_ROOT/data-provider"
    pip3 install -r requirements.txt --quiet
    success "Python deps installed."

    echo ""
    success "Install complete. Next: ./scripts/cloud_dashboard.sh start-all"
}

start_all() {
    header "Starting full pipeline on VM"
    cd "$REPO_ROOT"

    local vm_ip
    vm_ip=$(detect_vm_ip)
    info "Detected VM public IP: ${BOLD}$vm_ip${NC}"
    info "Dashboard will be reachable at: http://$vm_ip:3000"
    info "API will be reachable at:       http://$vm_ip:8000"
    echo ""

    info "Building images (frontend with correct API URL)..."
    # Build frontend with the VM's public IP so browser API calls work
    docker compose build \
        --build-arg NEXT_PUBLIC_API_URL="http://$vm_ip:8000" \
        dashboard-frontend

    info "Building remaining images..."
    docker compose build dashboard-backend preprocessing ml-inference

    info "Starting all services..."
    docker compose up -d \
        zookeeper kafka flink-jobmanager flink-taskmanager \
        preprocessing ml-inference kafka-ui \
        redis redis-insight \
        dashboard-backend dashboard-frontend

    wait_for_kafka
    restart_backend_after_kafka

    echo ""
    success "All services up!"
    echo ""
    echo -e "  ${BOLD}Dashboard:${NC}  http://$vm_ip:3000"
    echo -e "  ${BOLD}API docs:${NC}   http://$vm_ip:8000/docs"
    echo -e "  ${BOLD}Kafka UI:${NC}    http://$vm_ip:8080"
    echo -e "  ${BOLD}Flink UI:${NC}    http://$vm_ip:8081"
    echo -e "  ${BOLD}RedisInsight:${NC} http://$vm_ip:5540"
    echo ""
    echo -e "  ${YELLOW}Make sure GCP firewall allows TCP: 3000, 8000, 8080, 8081, 5540${NC}"
    echo ""
    echo "Now feed data:"
    echo -e "  ${CYAN}./scripts/cloud_dashboard.sh producer${NC}         (500K comments, ~25 min total)"
    echo -e "  ${CYAN}./scripts/cloud_dashboard.sh producer --quick${NC} (200K comments, ~10 min total)"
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
            *) warn "Unknown option: $1"; shift ;;
        esac
    done

    [[ -f "$ZST_FILE" ]] || error "Dataset not found: $ZST_FILE\nSet DATASET_PATH or upload RC_2019-04.zst to ~/\n\nUpload command (from local machine):\n  gcloud compute scp ~/Downloads/RC_2019-04.zst <vm-name>:~/"

    cd "$REPO_ROOT/data-provider"

    # On VM the Kafka external listener is on localhost:9094
    local broker="localhost:9094"

    if [[ "$unlimited" == true ]]; then
        header "Full dataset — no limit (speed ${speed}x)"
        info "Dataset: $ZST_FILE"
        DATASET_PATH="$ZST_FILE" KAFKA_BROKER=$broker REPLAY_SPEED=$speed python3 producer.py
    else
        header "Feeding ${limit} comments (speed ${speed}x)"
        info "Dataset: $ZST_FILE"
        DATASET_PATH="$ZST_FILE" KAFKA_BROKER=$broker REPLAY_SPEED=$speed python3 producer.py --limit "$limit"
        echo ""
        success "Producer done. Pipeline is still processing — check status:"
        echo -e "  ${CYAN}./scripts/cloud_dashboard.sh status${NC}"
    fi
}

show_status() {
    header "Pipeline status"
    cd "$REPO_ROOT"

    local vm_ip
    vm_ip=$(detect_vm_ip)

    info "=== Containers ==="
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
    curl -sf http://localhost:8000/api/health 2>/dev/null && echo "" || warn "Backend not reachable yet"

    echo ""
    info "=== Public URLs ==="
    printf "  %-20s %s\n" "Dashboard"  "http://$vm_ip:3000"
    printf "  %-20s %s\n" "API docs"   "http://$vm_ip:8000/docs"
    printf "  %-20s %s\n" "Kafka UI"    "http://$vm_ip:8080"
    printf "  %-20s %s\n" "Flink UI"    "http://$vm_ip:8081"
    printf "  %-20s %s\n" "RedisInsight" "http://$vm_ip:5540"
}

stop_services() {
    header "Stopping containers (data preserved)"
    cd "$REPO_ROOT"
    docker compose down
    success "Stopped. Data is safe in Docker volumes."
    echo -e "  To wipe data too: ${YELLOW}./scripts/cloud_dashboard.sh reset${NC}"
}

reset_data() {
    header "RESET — wiping all Kafka/pipeline data"
    warn "This removes all Docker volumes (Kafka data, processed results)."
    read -p "Are you sure? (yes/no): " confirm
    [[ "$confirm" == "yes" ]] || { info "Cancelled."; exit 0; }
    cd "$REPO_ROOT"
    docker compose down -v
    success "Data wiped. Run './scripts/cloud_dashboard.sh start-all' when ready."
}

teardown_all() {
    header "TEARDOWN — full cleanup (containers + images + volumes)"
    warn "This will remove all containers, images, and data from this VM."
    read -p "Are you sure? (yes/no): " confirm
    [[ "$confirm" == "yes" ]] || { info "Cancelled."; exit 0; }
    cd "$REPO_ROOT"
    docker compose down -v --rmi all 2>/dev/null || true
    docker system prune -f 2>/dev/null || true
    success "VM cleaned up. Docker images and data removed."
}

print_help() {
    echo ""
    echo -e "${BOLD}Usage:${NC} ./scripts/cloud_dashboard.sh <command> [options]"
    echo ""
    echo -e "${BOLD}Commands:${NC}"
    printf "  %-30s %s\n" "install"           "Install Docker + deps (run once with sudo access)"
    printf "  %-30s %s\n" "start-all"         "Build images + start full pipeline"
    printf "  %-30s %s\n" "producer"          "Feed 500K comments (default demo)"
    printf "  %-30s %s\n" "producer --quick"  "Feed 200K comments (faster check)"
    printf "  %-30s %s\n" "producer --all"    "Feed full dataset, no limit"
    printf "  %-30s %s\n" "producer --limit N" "Feed exactly N comments"
    printf "  %-30s %s\n" "status"            "Show containers + topic sizes + URLs"
    printf "  %-30s %s\n" "stop"              "Stop containers, keep data"
    printf "  %-30s %s\n" "reset"             "Wipe all volumes (Kafka data)"
    printf "  %-30s %s\n" "teardown"          "Full cleanup: images + volumes + containers"
    echo ""
    echo -e "${BOLD}Environment variables:${NC}"
    printf "  %-20s %s\n" "DATASET_PATH"  "Path to RC_2019-04.zst (default: ~/RC_2019-04.zst)"
    printf "  %-20s %s\n" "VM_IP"         "Override auto-detected public IP"
    echo ""
    echo -e "${BOLD}Typical flow on a fresh GCP VM:${NC}"
    echo "  # From local machine — upload dataset and SSH in:"
    echo "  gcloud compute scp ~/Downloads/RC_2019-04.zst <vm-name>:~/"
    echo "  gcloud compute ssh <vm-name>"
    echo ""
    echo "  # On the VM:"
    echo "  git clone <repo-url> && cd <repo-dir>"
    echo "  ./scripts/cloud_dashboard.sh install       # Docker + Python deps"
    echo "  ./scripts/cloud_dashboard.sh start-all     # builds + starts everything"
    echo "  ./scripts/cloud_dashboard.sh producer      # feeds 500K comments"
    echo "  ./scripts/cloud_dashboard.sh status        # check progress + URLs"
    echo ""
    echo -e "${BOLD}GCP firewall rule (open once):${NC}"
    echo "  gcloud compute firewall-rules create bd26-dashboard \\"
    echo "    --allow tcp:3000,tcp:8000,tcp:8080,tcp:8081 \\"
    echo "    --target-tags bd26-dashboard"
    echo ""
    echo -e "${BOLD}When done / before deleting VM:${NC}"
    echo "  ./scripts/cloud_dashboard.sh teardown"
    echo ""
    echo -e "${BOLD}Time estimates (500K comments):${NC}"
    printf "  %-30s %s\n" "Producer done:"        "under a minute (producer isn't the bottleneck)"
    printf "  %-30s %s\n" "Full dashboard:"       "~3-5 min total under normal load (measured post checkpoint/throughput fixes)"
    echo ""
    echo -e "${BOLD}VM resource requirements:${NC}"
    echo "  ml-inference's Flink keyed-state grows with the number of tracked"
    echo "  keyword/window combinations - on a memory-constrained VM this can"
    echo "  trigger an OOM-kill during large (10M+ comment) runs. Docker auto-"
    echo "  restarts the affected container and no data is lost (checkpoint/"
    echo "  offset-resume fix), but a VM with at least 8GB RAM is recommended"
    echo "  for anything beyond the 500K/--quick demo sizes."
    echo ""
}

# ── main ───────────────────────────────────────────────────────────────────────

COMMAND="${1:-help}"

case "$COMMAND" in
    install)    install_docker ;;
    start-all)  start_all ;;
    producer)   run_producer "$@" ;;
    status)     show_status ;;
    stop)       stop_services ;;
    reset)      reset_data ;;
    teardown)   teardown_all ;;
    help|--help|-h|*) print_help ;;
esac
