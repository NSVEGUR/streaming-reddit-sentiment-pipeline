#!/usr/bin/env bash
# Stop the E2E autoscale demo stack.
#
# Usage:
#   ./scripts/e2e_autoscale_down.sh
#   ./scripts/e2e_autoscale_down.sh --wipe
#   ./scripts/e2e_autoscale_down.sh --keep-redis

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO_ROOT"

WIPE=0
CLEAN_REDIS=1

while [[ $# -gt 0 ]]; do
  case "$1" in
    --wipe|-v)
      WIPE=1
      shift
      ;;
    --keep-redis)
      CLEAN_REDIS=0
      shift
      ;;
    -h|--help)
      sed -n '1,13p' "$0"
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      exit 1
      ;;
  esac
done

echo "Stopping local autoscaler/demo helper processes if any..."
pkill -f "python3 scripts/autoscaler.py" >/dev/null 2>&1 || true
pkill -f "python3 -m ml.training.retrain" >/dev/null 2>&1 || true
pkill -f ".venv/bin/python -m ml.training.retrain" >/dev/null 2>&1 || true
pkill -f "scripts/e2e_autoscale_demo.sh" >/dev/null 2>&1 || true

if [[ "$CLEAN_REDIS" -eq 1 ]]; then
  echo "Cleaning Redis dashboard/cache state..."
  docker exec redis redis-cli FLUSHALL >/dev/null 2>&1 || true
else
  echo "Keeping Redis state."
fi

echo "Stopping Docker Compose stack..."
if [[ "$WIPE" -eq 1 ]]; then
  docker compose down -v
  echo "Stopped and wiped Docker volumes."
else
  docker compose down
  echo "Stopped. Kafka/Zookeeper Docker volumes are preserved; Redis was flushed."
fi

echo ""
echo "Use this to restart a fresh evidence run:"
echo "  ./scripts/e2e_autoscale_demo.sh --limit 500000"
