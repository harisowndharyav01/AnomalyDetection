# CPU & Memory Anomaly Detection using EWMA

## Overview

Implements a CPU and memory anomaly detection pipeline using:

- **EWMA** (Exponentially Weighted Moving Average) per-process baselines
- **Bin-based tail spike filtering** during training data cleaning
- **Gap-aware spike chain detection** across batch boundaries
- **Adaptive thresholding** to absorb sustained elevated baselines
- **Persisted detection state** across detection runs via `state.pkl`
- **Incremental model updates** driven by stable rows collected during detection

The system parses raw process logs, trains per-process statistical models, and detects anomalies in time-series CPU and memory usage data. A scheduler automates log parsing, periodic detection, and incremental model retraining.

---

## Project Structure

```
autonomous_agent/
│
└── anomalies_detection/
    │
    ├── data/
    │   ├── raw/
    │   │   ├── process_usage.log       ← raw monitoring log (source of truth)
    │   │   └── live_data.csv           ← parsed & rolling-windowed dataset
    │   └── processed/
    │       └── parser_offset.txt       ← log file line offset (parser)
    │
    ├── models/
    │   ├── model.pkl                   ← trained per-process EWMA model
    │   └── state.pkl                   ← persisted detection state across batches
    │
    └── src/
        ├── config.py                   ← all hyperparameters and settings
        ├── parse_process_log.py        ← log parser and live_data manager
        ├── train.py                    ← model training pipeline
        ├── test.py                     ← anomaly detection pipeline
        └── scheduler.py               ← automated pipeline scheduler
```

---

## Configuration (`config.py`)

All hyperparameters are defined in `config.py`.

```python
CPU_COL = "cpu_usage_%"
MEM_COL = "memory_usage_%"

ALPHA       = 0.1
K_SIGMA     = 3.0
SUSTAIN_K   = 2
ADAPT_K     = 10

BIN_WIDTH   = 10
TAIL_FREQ   = 0.01
MARGIN      = 2.0
FACTOR      = 3          # reserved for future use
MIN_SAMPLES = 10

TEST_INTERVAL     = 60           # seconds
TRAIN_INTERVAL    = 24 * 60 * 60 # seconds (24 hours)
TRAIN_WINDOW_DAYS = 1
```

### Parameter Reference

| Parameter           | Description                                                                    |
|---------------------|--------------------------------------------------------------------------------|
| `ALPHA`             | EWMA smoothing factor — lower value = slower adaptation to new data            |
| `K_SIGMA`           | Spike threshold multiplier — spike if `value > EWMA + K_SIGMA × sigma`        |
| `SUSTAIN_K`         | Consecutive spikes before anomaly is flagged (`spike_chain` state)             |
| `ADAPT_K`           | Consecutive spikes before EWMA adapts to the new level (`adapt` state)         |
| `BIN_WIDTH`         | Histogram bin width for tail spike analysis during training data cleaning      |
| `TAIL_FREQ`         | Bins with frequency below this threshold (1%) are considered tail bins         |
| `MARGIN`            | Minimum gap between a tail-bin value and its nearest active neighbour          |
| `MIN_SAMPLES`       | Minimum number of active (non-zero) rows required to model a process           |
| `TEST_INTERVAL`     | How often detection runs (seconds)                                             |
| `TRAIN_INTERVAL`    | How often retraining runs (seconds)                                            |
| `TRAIN_WINDOW_DAYS` | Rolling window of live data retained in `live_data.csv`                        |

---

## Parser (`parse_process_log.py`)

### What it does

The parser runs before every detection cycle and on scheduler startup. It reads only new lines from `process_usage.log` using a persistent byte offset, extracts per-process CPU and memory rows, appends them to `live_data.csv`, then trims any rows older than `TRAIN_WINDOW_DAYS` to keep the file bounded.

### Offset tracking

| File                               | Tracks                              |
|------------------------------------|-------------------------------------|
| `data/processed/parser_offset.txt` | Last parsed line number in log file |

### Key functions

- `parse_process_log()` — reads new lines, appends to `live_data.csv`, saves updated offset
- `truncate_old_data()` — removes rows older than `TRAIN_WINDOW_DAYS` from `live_data.csv`

---

## Training Pipeline (`train.py`)

### Entry point

```python
train_incremental(stable_df, model_dir)
```

- `stable_df` — DataFrame of stable rows accumulated by the scheduler during detection
- `model_dir` — directory where `model.pkl` is stored

This is the only public training function. There is no separate bootstrap script — if `model.pkl` does not exist, `train_incremental` initialises a new empty model dict and populates it from the provided `stable_df`.

### Data cleaning (`clean_training_data`)

Applied to `stable_df` before any model update:

1. Remove rows where `process_id = 0`
2. Remove processes where all CPU and memory values are zero
3. Remove rows where both CPU and memory are zero
4. Remove processes with fewer than `MIN_SAMPLES` active rows
5. Compute histogram bin table per process per feature
6. Identify tail bin ranges per process per feature (`last_tail_bin_range`)
7. Remove tail spike rows — rows whose value falls in the tail bin AND differs from both nearest active neighbours by more than `MARGIN` (via `find_nearest_active`)

### Model update logic

| PID status   | Behaviour                                                                    |
|--------------|------------------------------------------------------------------------------|
| New PID      | Initialise anchor as EWMA over the new series; sigma as std dev (floor 1e-6) |
| Existing PID | Blend each new value into stored anchor with `ALPHA`; blend sigma as `0.9 × sigma_old + 0.1 × std(new values)` |

### Model format

```python
models[process_id] = {
    "cpu_usage_%": {
        "anchor": float,   # blended EWMA anchor
        "sigma":  float    # blended std dev (floor 1e-6)
    },
    "memory_usage_%": {
        "anchor": float,
        "sigma":  float
    }
}
```

Saved to `models/model.pkl`. After retraining, the scheduler deletes `models/state.pkl` so the next detection run starts with a fresh EWMA state aligned to the updated model.

---

## Detection Pipeline (`test.py`)

### Entry point

```python
stable_df, new_offset = run_test(test_csv, model_path, state_path, last_row)
```

- `last_row` — integer offset, rows 0..last_row-1 are skipped (already processed)
- Returns `stable_df` (rows where both cpu and mem state are `normal` or `idle`) and the updated offset

### Stable row columns

| Column          | Description                   |
|-----------------|-------------------------------|
| `timestamp`     | Event timestamp               |
| `iteration`     | Monitoring iteration number   |
| `process_id`    | Process identifier            |
| `cpu_usage_%`   | CPU usage at that row         |
| `memory_usage_%`| Memory usage at that row      |

### Detection logic per process (`test_process`)

#### 1. Unseen process

If the process is not in `model.pkl`, all rows are labelled `state = "unseen"`, `anomaly = 0`. No stable rows are emitted. The process becomes eligible for modelling in the next training cycle.

#### 2. State initialisation

On first run (no `state.pkl`), the live EWMA is seeded from the model anchor:

```python
ewma_cpu = state.get("ewma_cpu", cpu_anchor)
ewma_mem = state.get("ewma_mem", mem_anchor)
```

#### 3. Idle state

```
if value == 0 → state = "idle", flag = 0
```

Idle rows do **not** reset the spike chain counter.

#### 4. Gap check

Before testing for spikes:

```
if cur_iter != last_active_iter + 1 → spike_cnt = 0
```

Ensures spike chains do not carry across non-consecutive iterations.

#### 5. Spike state machine

| State         | Condition                                        | Anomaly flag |
|---------------|--------------------------------------------------|:------------:|
| `normal`      | `value ≤ EWMA + K_SIGMA × sigma`                 | 0            |
| `spike`       | Above threshold; `spike_cnt < SUSTAIN_K`         | 0            |
| `spike_chain` | Above threshold; `SUSTAIN_K ≤ spike_cnt < ADAPT_K` | **1**      |
| `adapt`       | Above threshold; `spike_cnt ≥ ADAPT_K`           | 0            |
| `idle`        | `value = 0`                                      | 0            |
| `unseen`      | Process not in trained model                     | 0            |

In `normal` state, the EWMA updates and the spike counter resets. In `adapt` state, the EWMA also updates and the spike counter resets — absorbing the sustained elevated baseline so detection does not produce indefinite false positives.

#### 6. Anomaly logging

When `flag_cpu == 1` or `flag_mem == 1`, a `WARNING` is emitted via the `ML_PIPELINE` logger:

```
ANOMALY | PID=<pid> | CPU=<x> (<state>) | MEM=<x> (<state>) | iter=<n>
```

### Persisted state

State is loaded from and saved to `models/state.pkl` on every run.

```python
{
    pid: {
        "ewma_cpu":      float,    # live EWMA for CPU
        "ewma_mem":      float,    # live EWMA for memory
        "spike_cpu":     int,      # consecutive spike counter (CPU)
        "spike_mem":     int,      # consecutive spike counter (memory)
        "last_iter_cpu": int|None, # last active iteration (CPU)
        "last_iter_mem": int|None  # last active iteration (memory)
    }
}
```

Deleted and reset after every retraining cycle.

---

## Scheduler (`scheduler.py`)

The scheduler automates the full pipeline without manual intervention.

### Startup

1. Runs an initial `parse_process_log()` to ingest any pending log data
2. Enters the main loop

### Loop behaviour

| Trigger                | Action                                                                 | Default interval |
|------------------------|------------------------------------------------------------------------|------------------|
| Every `TEST_INTERVAL`  | Safety-check offset → parse log → run detection → accumulate stable rows | 60 seconds     |
| Every `TRAIN_INTERVAL` | Call `train_incremental(stable_buffer)` → clear buffer → delete `state.pkl` | 24 hours    |

### Offset safety check

Before each detection run:

```python
if last_detection_row > total_rows_in_live_data:
    last_detection_row = 0
```

This handles cases where `live_data.csv` is truncated by the parser's rolling-window trim.

### Stable buffer accumulation

```python
stable_buffer = pd.concat([stable_buffer, stable_df], ignore_index=True)
```

Accumulated across detection cycles and passed as `stable_df` to `train_incremental` at each retraining trigger. Cleared to `None` immediately after.

Both detection and training failures are caught and logged — the scheduler continues running regardless.

---

## How to Run

```bash
cd src/
```

### Run automated scheduler (recommended)

```bash
python scheduler.py
```

Handles parsing, detection, and retraining automatically on configured intervals.

### Run detection manually

```bash
python test.py
```

Scores new rows in `live_data.csv` from the current offset. Saves updated `state.pkl`. Returns stable rows.

### Train model manually

```bash
python train.py
```

Not directly invocable from CLI in the current design — `train_incremental` expects a `stable_df` passed in from the scheduler. For a first-time bootstrap, run the scheduler and let the first training cycle execute.

---

## Model Behaviour Summary

**Handles:**
- Incremental log ingestion — offset-tracked, no reprocessing
- Rolling data window — `live_data.csv` bounded by `TRAIN_WINDOW_DAYS`
- Missing iterations and gaps within or across batches
- Idle periods (`value = 0`) without disrupting spike chains
- Sustained spike chains persisted across detection batch boundaries
- Adaptive baseline for long-running elevated resource usage
- Unseen processes — recorded without raising false-positive anomalies
- Stale detection state after model retraining — `state.pkl` reset on retrain
- Tail spike filtering during training — isolated high-value outliers removed via bin analysis and nearest-active-neighbour comparison

**Robust against:**
- Training outliers via tail bin analysis with `MARGIN`-based neighbour check
- Single-point noise — requires `SUSTAIN_K` consecutive spikes to flag
- False positives from sustained elevated baselines via `ADAPT_K` adaptation
- File truncation events — scheduler offset safety check resets if offset exceeds row count
