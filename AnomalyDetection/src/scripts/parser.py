import os
import sys

# Import config FIRST so the /lcm/pip3_libraries sys.path injection activates immediately!
from config import (
    LIVE_DATA_PATH,
    TOP_PROCESS_PATH,
    DATA_RAW_DIR,
    TRAIN_WINDOW_DAYS,
    SYSTEM_LOG_LEVEL
)

import subprocess
import pandas as pd
from datetime import datetime
import logging

logger = logging.getLogger("ANOMALY_DETECTION")
logger.setLevel(SYSTEM_LOG_LEVEL)


# -------------------------------------------------
# COLLECT PROCESS SNAPSHOT DIRECTLY FROM UBUS
# Runs ubus command, parses output, appends rows
# to live_data.csv directly.
# -------------------------------------------------

def collect_log_data(ubus_cmd):

    try:
        result = subprocess.run(
            ubus_cmd, shell=True, capture_output=True, text=True, timeout=10
        )

        output = result.stdout.strip()
        if not output:
            logger.debug("ubus-cli returned no output.")
            return False

        # Response format:
        #   Device.AIServices.AnomalyDetection.ProcessData="  PID CMD  %CPU %MEM\n  69 ...\n..."
        value = None
        for line in output.splitlines():
            if '=' in line:
                value = line.split('=', 1)[1].strip().strip('"')
                break

        if not value or not value.strip():
            logger.debug("No process data found in ubus-cli output.")
            return False

        # The value uses literal \n as line separators
        data_lines = value.split('\\n')

        # Determine next iteration number
        iteration = 0
        if os.path.exists(LIVE_DATA_PATH):
            try:
                existing = pd.read_csv(LIVE_DATA_PATH)
                if not existing.empty and "iteration" in existing.columns:
                    iteration = int(existing["iteration"].max())
            except Exception:
                pass
        iteration += 1

        timestamp = datetime.now()
        rows = []

        for line in data_lines:
            line = line.strip()
            if not line or line.startswith("PID"):
                continue
            parts = line.split()
            if len(parts) < 4:
                continue
            try:
                pid = int(parts[0])
                cmd = ' '.join(parts[1:-2])   # everything between PID and %CPU %MEM
                cpu = float(parts[-2])
                mem = float(parts[-1])
            except Exception:
                continue
            rows.append([timestamp, iteration, pid, cmd, cpu, mem])

        if not rows:
            logger.debug("No valid process rows parsed.")
            return False

        os.makedirs(DATA_RAW_DIR, exist_ok=True)

        df = pd.DataFrame(
            rows,
            columns=["timestamp", "iteration", "process_id", "process_name", "cpu_usage_%", "memory_usage_%"]
        )

        df.to_csv(
            LIVE_DATA_PATH,
            mode="a",
            header=not os.path.exists(LIVE_DATA_PATH),
            index=False
        )

        # -------------------------------------------------
        # GENERATE TOP PROCESSES (SYNC)
        # -------------------------------------------------
        try:
            # Sort by CPU descending, then Memory descending
            top5_df = df.sort_values(by=["cpu_usage_%", "memory_usage_%"], ascending=[False, False]).head(5)
            
            if os.path.exists(TOP_PROCESS_PATH):
                existing_top = pd.read_csv(TOP_PROCESS_PATH)
                combined_top = pd.concat([existing_top, top5_df], ignore_index=True)
                
                # Keep only last 30 unique intervals based on iteration.
                unique_iters = sorted(combined_top["iteration"].unique())
                if len(unique_iters) > 30:
                    cutoff_iter = unique_iters[-30]
                    combined_top = combined_top[combined_top["iteration"] >= cutoff_iter]
                
                combined_top.to_csv(TOP_PROCESS_PATH, index=False)
            else:
                top5_df.to_csv(TOP_PROCESS_PATH, index=False)
        except Exception as e:
            logger.error(f"Error handling top_process.csv: {e}")

        truncate_old_data()

        logger.info(f"Collected {len(rows)} process rows (iteration {iteration}, unique CMDs: {len(set(r[3] for r in rows))})")
        return True

    except Exception as e:
        logger.error(f"Error collecting process data from ubus-cli: {e}")
        return False


# -------------------------------------------------
# GET TIMESTAMP RANGE FROM LIVE DATA
# -------------------------------------------------

def get_accumulated_log_days():

    if not os.path.exists(LIVE_DATA_PATH):
        return 0.0

    try:
        df = pd.read_csv(LIVE_DATA_PATH)

        if df.empty or "iteration" not in df.columns:
            return 0.0

        # Measure actual data volume: 1 iteration = 1 minute (if interval=60s)
        # 1440 iterations = 1 full day of data
        unique_iterations = df["iteration"].nunique()
        return unique_iterations / 1440.0

    except Exception as e:
        logger.error(f"Error reading live data iterations: {e}")
        return 0.0


# -------------------------------------------------
# KEEP ONLY LAST TRAIN_WINDOW_DAYS DATA
# -------------------------------------------------

def truncate_old_data():

    if not os.path.exists(LIVE_DATA_PATH):
        return

    df = pd.read_csv(LIVE_DATA_PATH)

    if df.empty or "iteration" not in df.columns:
        return

    # Base truncation on volume (1440 iterations per day)
    # instead of real-world timestamps to survive offline periods
    max_iterations = int(1440 * TRAIN_WINDOW_DAYS)
    
    unique_iters = df["iteration"].unique()
    if len(unique_iters) > max_iterations:
        # Keep only the last `max_iterations` iterations
        cutoff_iter = sorted(unique_iters)[-max_iterations]
        df = df[df["iteration"] >= cutoff_iter]

        df.to_csv(LIVE_DATA_PATH, index=False)


# -------------------------------------------------
# CLEAR LIVE DATA
# -------------------------------------------------

def clear_live_data():

    if os.path.exists(LIVE_DATA_PATH):
        os.remove(LIVE_DATA_PATH)
        logger.info("Live data cleared.")
        
    if os.path.exists(TOP_PROCESS_PATH):
        os.remove(TOP_PROCESS_PATH)
        logger.info("Top process data cleared.")
