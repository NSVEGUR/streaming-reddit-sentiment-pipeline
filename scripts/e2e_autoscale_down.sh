#!/usr/bin/env bash
# Stop the E2E autoscale demo stack.
#
# Usage:
#   ./scripts/e2e_autoscale_down.sh
#   ./scripts/e2e_autoscale_down.sh --wipe

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO_ROOT"

WIPE=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --wipe|-v)
      WIPE=1
      shift
      ;;
    -h|--help)
      sed -n '1,12p' "$0"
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

echo "Stopping Docker Compose stack..."
if [[ "$WIPE" -eq 1 ]]; then
  docker compose down -v
  echo "Stopped and wiped Docker volumes."
else
  docker compose down
  echo "Stopped. Kafka/Redis/Zookeeper Docker volumes are preserved."
fi

echo ""
echo "Use this to restart a fresh evidence run:"
echo "  ./scripts/e2e_autoscale_demo.sh --limit 500000"
