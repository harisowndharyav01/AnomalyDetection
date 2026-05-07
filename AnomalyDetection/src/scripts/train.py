import os
import sys

# Import config FIRST so the /lcm/pip3_libraries sys.path injection activates immediately!
from config import (
    CPU_COL, MEM_COL, FEATURES,
    ALPHA, BIN_WIDTH, TAIL_FREQ, MARGIN,
    MIN_SAMPLES, ADAPT_K, SYSTEM_LOG_LEVEL
)

import numpy as np
import pandas as pd
import pickle
import logging

logger = logging.getLogger("ANOMALY_DETECTION")
logger.setLevel(SYSTEM_LOG_LEVEL)


# =========================================================
# EWMA
# =========================================================

def compute_ewma_last(values, alpha):

    if len(values) == 0:
        return np.nan

    ewma = values[0]

    for x in values[1:]:
        ewma = alpha * x + (1 - alpha) * ewma

    return ewma


# =========================================================
# BIN TABLE
# =========================================================

def compute_bin_table(series, bin_width):

    x = series.dropna().values

    if len(x) < 2:
        return None

    min_v = np.floor(x.min() / bin_width) * bin_width
    max_v = np.ceil(x.max() / bin_width) * bin_width

    if min_v == max_v:
        return None

    bins = np.arange(min_v, max_v + bin_width, bin_width)

    counts, edges = np.histogram(x, bins=bins)

    perc = counts / counts.sum() * 100

    return pd.DataFrame({
        "bin_start": edges[:-1],
        "bin_end":   edges[1:],
        "count":     counts,
        "percent":   perc
    })


# =========================================================
# TAIL BIN
# =========================================================

def last_tail_bin_range(bins_df, tail_freq):

    if bins_df is None or len(bins_df) == 0:
        return None

    dom_idx = bins_df["count"].idxmax()

    tail_bins = bins_df[
        (bins_df.index > dom_idx) &
        (bins_df["percent"] < tail_freq * 100)
    ]

    if len(tail_bins) == 0:
        return None

    last = tail_bins.iloc[-1]

    return (last["bin_start"], last["bin_end"])


# =========================================================
# NEAREST ACTIVE
# =========================================================

def find_nearest_active(raw_lookup, raw_iter, col, it, direction):

    idx_arr = np.where(raw_iter == it)[0]
    if len(idx_arr) == 0:
        return None, None
        
    idx = idx_arr[0]
    step = -1 if direction == "prev" else 1

    cur_idx = idx + step
    
    while 0 <= cur_idx < len(raw_iter):
        
        cur_it = raw_iter[cur_idx]
        v = raw_lookup[col].get(cur_it)
        
        if v is not None and v > 0:
            return cur_it, v
            
        cur_idx += step

    return None, None


# =========================================================
# CLEAN TRAINING DATA
# Removes all-zero processes, processes below MIN_SAMPLES,
# and isolated tail spike outliers.
# Used by train_initial().
# =========================================================

def clean_training_data(df):

    df = df.sort_values(["process_name", "timestamp"]).copy()

    # Remove processes where all feature values are zero
    valid_names = [
        name for name, g in df.groupby("process_name")
        if g[FEATURES].sum().sum() > 0
    ]
    df = df[df["process_name"].isin(valid_names)].copy()

    raw_df = df.copy()

    # Keep only active rows (at least one feature > 0)
    df = df[(df[CPU_COL] > 0) | (df[MEM_COL] > 0)].copy()

    # Remove processes below minimum sample threshold
    valid_names = [
        name for name, g in df.groupby("process_name")
        if len(g) >= MIN_SAMPLES
    ]
    df     = df[df["process_name"].isin(valid_names)].copy()
    raw_df = raw_df[raw_df["process_name"].isin(valid_names)].copy()

    # Compute tail bin ranges per CMD per feature
    tail_bin = {col: {} for col in FEATURES}

    for name, g in df.groupby("process_name"):
        for col in FEATURES:
            bins = compute_bin_table(g[col], BIN_WIDTH)
            tail_bin[col][name] = last_tail_bin_range(bins, TAIL_FREQ)

    for col in FEATURES:
        df[f"{col}_tail_spike"] = False

    # Mark isolated tail spikes for removal
    for name, g_clean in df.groupby("process_name"):

        g_clean  = g_clean.sort_values("iteration")
        g_raw    = raw_df[raw_df["process_name"] == name].sort_values("iteration")

        raw_iter   = g_raw["iteration"].values
        raw_set    = set(raw_iter)
        raw_lookup = {
            col: dict(zip(raw_iter, g_raw[col].values))
            for col in FEATURES
        }

        for col in FEATURES:

            bin_range = tail_bin[col][name]

            if bin_range is None:
                continue

            b_start, b_end = bin_range
            mask = []

            for _, row in g_clean.iterrows():

                it = row["iteration"]
                x  = row[col]

                if not (b_start <= x < b_end):
                    mask.append(False)
                    continue

                prev_it, prev_v = find_nearest_active(
                    raw_lookup, raw_iter, col, it, "prev"
                )
                next_it, next_v = find_nearest_active(
                    raw_lookup, raw_iter, col, it, "next"
                )

                prev_ok = (prev_it is None) or (x - prev_v > MARGIN)
                next_ok = (next_it is None) or (x - next_v > MARGIN)

                mask.append(prev_ok and next_ok)

            df.loc[g_clean.index, f"{col}_tail_spike"] = mask

    spike_cols = [f"{c}_tail_spike" for c in FEATURES]
    spike_mask = df[spike_cols].any(axis=1)
    clean_df   = df[~spike_mask].drop(columns=spike_cols)

    return clean_df


# =========================================================
# GET VALID SHIFT RUNS
#
# For a single process's DataFrame, finds all consecutive
# anomalous runs that crossed ADAPT_K — meaning runs that
# lasted long enough to be a true baseline shift.
#
# Runs that never crossed ADAPT_K (only spike/spike_chain)
# are excluded — they are true transient spikes.
#
# Example:
#   Run 1: iter 5–14  → has candidate → INCLUDE ✅
#   Run 2: iter 17–25 → has candidate → INCLUDE ✅
#   Run 3: iter 30–33 → no candidate  → EXCLUDE ❌
# =========================================================

def get_valid_shift_runs(proc_df):
    """
    Returns DataFrame of rows from consecutive anomalous runs
    that lasted >= ADAPT_K iterations — these represent true
    baseline shifts rather than transient spikes.
    """

    proc_df = proc_df.sort_values("iteration").reset_index(drop=True)

    anomalous_states = {"spike", "spike_chain"}

    valid_iterations = set()
    current_run      = []

    for _, row in proc_df.iterrows():

        row_is_anomalous = (
            row["state_cpu"] in anomalous_states or
            row["state_mem"] in anomalous_states
        )

        if row_is_anomalous:
            current_run.append(row)

        else:
            if len(current_run) >= ADAPT_K:
                for r in current_run:
                    valid_iterations.add(r["iteration"])
            current_run = []

    # Handle last run if data ends while still anomalous
    if len(current_run) >= ADAPT_K:
        for r in current_run:
            valid_iterations.add(r["iteration"])

    return proc_df[proc_df["iteration"].isin(valid_iterations)]


# =========================================================
# TRAIN INITIAL
#
# Called once after the bootstrap period (7 days).
# - No existing model — cold start.
# - Input is clean bootstrap data only (no anomaly columns).
# - Builds a fresh model from scratch.
# =========================================================

def train_initial(stable_df, model_dir):

    model_path = os.path.join(model_dir, "model.pkl")

    logger.info("Running initial training — cold start, no existing model.")

    if stable_df is None or stable_df.empty:
        logger.warning("No data provided for initial training.")
        return

    # Clean the bootstrap data
    clean_df = clean_training_data(stable_df)

    if clean_df.empty:
        logger.warning("No clean data after filtering. Initial training aborted.")
        return

    models = {}

    for name, g in clean_df.groupby("process_name"):

        models[name] = {}

        for col in FEATURES:

            values = g[col].values

            if len(values) == 0:
                continue

            sigma = float(np.std(values))
            if sigma == 0:
                sigma = 1e-6

            models[name][col] = {
                "anchor": float(compute_ewma_last(values, ALPHA)),
                "sigma":  sigma,
                "avg":    float(np.mean(values)),
                "min":    float(np.min(values)),
                "max":    float(np.max(values))
            }

    os.makedirs(model_dir, exist_ok=True)

    with open(model_path, "wb") as f:
        pickle.dump(models, f)

    logger.info(f"Initial model built for {len(models)} CMDs. Saved: {model_path}")


# =========================================================
# TRAIN DAILY
#
# Called every 24 hours.
# - Loads and updates the existing model incrementally.
# - Input is full_df (clean + anomalous rows) from test.py.
#
# Per-CMD logic:
#   1. Identify clean rows (normal/idle for both cpu and mem)
#   2. Find valid shift runs via get_valid_shift_runs()
#      - Only consecutive runs that crossed ADAPT_K qualify
#      - Transient spikes that never crossed ADAPT_K excluded
#   3. Shift runs found:
#        train on clean rows + valid shift run rows
#      No shift runs:
#        train on clean rows only
# =========================================================

def train_daily(full_df, model_dir):

    model_path = os.path.join(model_dir, "model.pkl")

    if os.path.exists(model_path):
        with open(model_path, "rb") as f:
            models = pickle.load(f)
        logger.info("Loaded existing model for daily update.")
    else:
        models = {}
        logger.warning("No existing model found. Daily training will build from scratch.")

    if full_df is None or full_df.empty:
        logger.info("No data provided for daily training.")
        return

    for name, name_df in full_df.groupby("process_name"):

        # -----------------------------------------------
        # STEP 1 — Identify clean rows
        # Both cpu and mem must be normal or idle
        # -----------------------------------------------

        clean_mask = (
            name_df["state_cpu"].isin(["normal", "idle"]) &
            name_df["state_mem"].isin(["normal", "idle"])
        )
        clean_rows = name_df[clean_mask]

        # -----------------------------------------------
        # STEP 2 — Find valid shift runs
        # Only consecutive anomalous runs that crossed
        # ADAPT_K are included — transient spikes excluded
        # -----------------------------------------------

        valid_shift_rows        = get_valid_shift_runs(name_df)
        baseline_shift_detected = not valid_shift_rows.empty

        # -----------------------------------------------
        # STEP 3 — Select training rows
        # -----------------------------------------------

        if baseline_shift_detected:
            train_rows = pd.concat(
                [clean_rows, valid_shift_rows],
                ignore_index=True
            )
            logger.info(
                f"CMD={name} | Baseline shift detected | "
                f"Training on {len(clean_rows)} clean + "
                f"{len(valid_shift_rows)} valid shift rows"
            )
        else:
            train_rows = clean_rows
            logger.info(
                f"CMD={name} | No baseline shift | "
                f"Training on {len(clean_rows)} clean rows only"
            )

        if train_rows.empty:
            # Brand-new process — no labeled rows yet.
            # Bootstrap from unseen rows so the process gets a baseline model
            # and doesn't stay permanently undetected.
            if name not in models:
                unseen_rows = name_df[name_df["state_cpu"] == "unseen"]
                if not unseen_rows.empty:
                    train_rows = unseen_rows
                    logger.info(
                        f"CMD={name} | New process — "
                        f"bootstrapping from {len(unseen_rows)} unseen rows"
                    )
                else:
                    logger.info(f"CMD={name} | No training rows available. Skipping.")
                    continue
            else:
                logger.info(f"CMD={name} | No training rows available. Skipping.")
                continue

        # STEP 4 — Update model for this CMD
        # Capture once before the loop — checking inside the loop would give
        # a wrong False on the 2nd feature after the 1st feature creates the key.

        is_new_cmd = name not in models

        for col in FEATURES:

            values = train_rows[col].values
            values = values[values > 0]

            if len(values) == 0:
                continue

            if is_new_cmd:

                sigma = float(np.std(values))
                if sigma == 0:
                    sigma = 1e-6

                models.setdefault(name, {})
                models[name][col] = {
                    "anchor": float(compute_ewma_last(values, ALPHA)),
                    "sigma":  sigma,
                    "avg":    float(np.mean(values)),
                    "min":    float(np.min(values)),
                    "max":    float(np.max(values))
                }

            # Existing CMD — update anchor and sigma incrementally
            else:

                anchor    = models[name][col]["anchor"]
                sigma_old = models[name][col]["sigma"]

                for x in values:
                    anchor = ALPHA * x + (1 - ALPHA) * anchor

                sigma_new = float(np.std(values))
                if sigma_new == 0:
                    sigma_new = sigma_old

                # Blend old and new sigma — 90% old, 10% new
                # Prevents sigma from shifting too aggressively
                sigma = 0.9 * sigma_old + 0.1 * sigma_new

                models[name][col]["anchor"] = float(anchor)
                models[name][col]["sigma"]  = float(sigma)
                models[name][col]["avg"]    = float(np.mean(values))
                models[name][col]["min"]    = float(min(np.min(values), models[name][col].get("min", np.inf)))
                models[name][col]["max"]    = float(max(np.max(values), models[name][col].get("max", -np.inf)))

        if is_new_cmd and name in models:
            logger.info(f"CMD={name} | New process added to model.")

    os.makedirs(model_dir, exist_ok=True)

    with open(model_path, "wb") as f:
        pickle.dump(models, f)

    logger.info(f"Daily model update complete. Saved: {model_path}")