"""
scripts/autoscaler.py

Multi-stage lag-based autoscaler

WHAT IT DOES
------------
Every CHECK_INTERVAL_SEC seconds, for every stage in the STAGES table:
  1. Measures lag (input topic offsets minus output topic offsets).
  2. Measures throughput (output topic growth per second).
  3. If lag exceeds up_threshold  -> scales that stage's workers UP.
  4. If lag falls below down_threshold -> scales workers DOWN.
  5. Scaling = edit the stage's env var in docker-compose.yml, then
     recreate its container (docker compose up -d <service>).

A per-stage cooldown prevents flapping (rapid up/down oscillation).
"""

import argparse
import re
import subprocess
import time
from datetime import datetime
from pathlib import Path

COMPOSE_FILE       = Path(__file__).resolve().parent.parent / "docker-compose.yml"
CHECK_INTERVAL_SEC = 20
COOLDOWN_SEC       = 60   # min gap between scale actions, prevents flapping

# one entry per stage - add a dict here to autoscale something new
# enabled=False means monitor only, never scale
STAGES = [
    {
        # Stage 1 can become the bottleneck during high-speed replay, so it is actively scaled.
        "name":           "preprocess-stage1",
        "input_topic":    "reddit.comments.raw",
        "output_topic":   "reddit.comments.filtered",
        "env_var":        "PARALLELISM_STAGE_1",
        "service":        "preprocessing",
        "min": 5, "max": 10, "step": 2,
        "up_threshold": 100_000, "down_threshold": 10_000,
        "enabled": True,
    },
    {
        # heavy NLP stage, this is where all the lag builds up
        "name":           "preprocess-stage2",
        "input_topic":    "reddit.comments.filtered",
        "output_topic":   "reddit.comments.clean",
        "env_var":        "PARALLELISM_STAGE_2",
        "service":        "preprocessing",
        "min": 3, "max": 10, "step": 2,
        "up_threshold": 100_000, "down_threshold": 10_000,
        "enabled": True,
    },
    {
        "name":           "ml-inference",
        "input_topic":    "reddit.comments.clean",
        "output_topic":   None,
        "env_var":        "INFERENCE_PARALLELISM",
        "service":        "ml-inference",
        "min": 5, "max": 10, "step": 2,
        "up_threshold": 100_000, "down_threshold": 10_000,
        "enabled": True,
    },
]


def log(msg):
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def get_topic_total(topic):
    # sum of end offsets across all partitions
    result = subprocess.run(
        ["docker", "exec", "kafka", "kafka-run-class.sh",
         "kafka.tools.GetOffsetShell",
         "--broker-list", "localhost:9092", "--topic", topic],
        capture_output=True, text=True,
    )
    total = 0
    for line in result.stdout.strip().splitlines():
        parts = line.split(":")
        if len(parts) == 3:
            try:
                total += int(parts[2])
            except ValueError:
                pass
    return total


def get_stage_lag(stage):
    inp = get_topic_total(stage["input_topic"])
    if stage["output_topic"]:
        out = get_topic_total(stage["output_topic"])
        return max(inp - out, 0)

    prev = stage.get("_prev_input", inp)
    stage["_prev_input"] = inp
    return max(inp - prev, 0)


def get_current_workers(env_var, default):
    match = re.search(rf"{env_var}=(\d+)", COMPOSE_FILE.read_text())
    return int(match.group(1)) if match else default


def apply_workers(stage, new_count, dry_run):
    if dry_run:
        log(f"  DRY-RUN: would set {stage['env_var']}={new_count} "
            f"and recreate '{stage['service']}'")
        return

    text = COMPOSE_FILE.read_text()
    new_text = re.sub(rf"({stage['env_var']}=)\d+", rf"\g<1>{new_count}", text)
    if new_text == text:
        log(f"  WARNING: {stage['env_var']} not found in docker-compose.yml, "
            f"cannot scale '{stage['service']}'")
        return

    COMPOSE_FILE.write_text(new_text)
    log(f"  Applying {stage['env_var']}={new_count}, recreating '{stage['service']}'...")
    subprocess.run(
        ["docker", "compose", "up", "-d", stage["service"]],
        cwd=COMPOSE_FILE.parent, capture_output=True, text=True,
    )
    log(f"  '{stage['service']}' recreated.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    log(f"Autoscaler started (dry_run={args.dry_run})")
    for s in STAGES:
        state = "ACTIVE" if s["enabled"] else "monitor-only"
        log(f"  [{state}] {s['name']}: {s['min']}-{s['max']} workers, "
            f"up>{s['up_threshold']:,} down<{s['down_threshold']:,}")

    last_scale = {}
    prev_out = {}

    while True:
        time.sleep(CHECK_INTERVAL_SEC)

        for stage in STAGES:
            name    = stage["name"]
            lag     = get_stage_lag(stage)
            workers = get_current_workers(stage["env_var"], stage["min"])

            if stage["output_topic"]:
                out_now = get_topic_total(stage["output_topic"])
                rate = (out_now - prev_out.get(name, out_now)) / CHECK_INTERVAL_SEC
                prev_out[name] = out_now
            else:
                rate = 0.0

            metric = "lag" if stage["output_topic"] else "in-rate/20s"
            log(f"{name}: {metric}={lag:,}  throughput={rate:,.0f} msg/s  workers={workers}")

            if not stage["enabled"]:
                continue

            if (time.time() - last_scale.get(name, 0)) < COOLDOWN_SEC:
                continue

            if lag > stage["up_threshold"] and workers < stage["max"]:
                target = min(workers + stage["step"], stage["max"])
                log(f"  SCALE UP {name}: {workers} -> {target}")
                apply_workers(stage, target, args.dry_run)
                last_scale[name] = time.time()

            elif lag < stage["down_threshold"] and workers > stage["min"]:
                target = max(workers - stage["step"], stage["min"])
                log(f"  SCALE DOWN {name}: {workers} -> {target}")
                apply_workers(stage, target, args.dry_run)
                last_scale[name] = time.time()


if __name__ == "__main__":
    main()