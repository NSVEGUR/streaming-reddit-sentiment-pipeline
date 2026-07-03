"""
scripts/autoscaler.py

Lag-based autoscaler for the Flink preprocessing Stage 2 workers.

Monitors consumer lag (raw offsets - clean offsets) and scales the
PARALLELISM_STAGE_2 env var in docker-compose.yml up or down, then
recreates the preprocessing container to apply it.

Usage:
    python3 scripts/autoscaler.py            # live mode - actually scales
    python3 scripts/autoscaler.py --dry-run  # advisor dependent mode - logs decisions only
"""

import argparse
import re
import subprocess
import time
from datetime import datetime
from pathlib import Path