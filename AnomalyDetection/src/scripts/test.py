import os
import sys

# Import config FIRST so the /lcm/pip3_libraries sys.path injection activates immediately!
from config import (
    UBUS_ANOMALY_CMD, CPU_COL, MEM_COL,
    K_SIGMA, SUSTAIN_K, SYSTEM_LOG_LEVEL,
    NEW_PROC_CPU_THRESHOLD, NEW_PROC_MEM_THRESHOLD, NEW_PROC_SUSTAIN_K,
    EMAIL_ENABLED, EMAIL_SENDER, EMAIL_RECEIVER, EMAIL_PASSWORD, EMAIL_SMTP_SERVER, EMAIL_SMTP_PORT,
    ANOMALY_REPORT_PATH
)

import subprocess
import json
import pandas as pd
import pickle
import logging
import smtplib
from email.mime.text import MIMEText

logger = logging.getLogger("ANOMALY_DETECTION")
logger.setLevel(SYSTEM_LOG_LEVEL)


# -------------------------------------------------
# SEND ANOMALY VIA UBUS
# -------------------------------------------------

def send_anomaly_email(ts, pid, name, x_cpu, x_mem, state_cpu, state_mem):
    if not EMAIL_ENABLED:
        return
        
    try:
        body = (
            f"Anomaly Detected!\n\n"
            f"Timestamp: {ts}\n"
            f"Process ID: {pid}\n"
            f"Command: {name}\n\n"
            f"CPU Usage: {x_cpu}% ({state_cpu})\n"
            f"Memory Usage: {x_mem}% ({state_mem})\n\n"
            f"Please check the system."
        )
        
        msg = MIMEText(body)
        msg["Subject"] = f"Anomaly Alert: High Resource Usage ({name})"
        msg["From"] = EMAIL_SENDER
        msg["To"] = EMAIL_RECEIVER

        with smtplib.SMTP(EMAIL_SMTP_SERVER, EMAIL_SMTP_PORT) as server:
            server.starttls()
            server.login(EMAIL_SENDER, EMAIL_PASSWORD)
            server.send_message(msg)
            
        logger.info(f"Anomaly email alert successfully sent to {EMAIL_RECEIVER}")
    except Exception as e:
        logger.error(f"Failed to send anomaly email: {e}")

def send_anomaly_ubus(ts, pid, name, x_cpu, x_mem, flag_cpu, flag_mem, model):

    params = {
        "Timestamp":  str(ts),
        "ProcessID":  pid,
        "ProcessCMD": name,
        "CPU_usage_percentage": f"{x_cpu:.1f}",
        "CPU_Average_percentage": f"{model[CPU_COL].get('avg', 0.0):.1f}",
        "CPU_MIN_percentage": f"{model[CPU_COL].get('min', 0.0):.1f}",
        "CPU_MAX_percentage": f"{model[CPU_COL].get('max', 0.0):.1f}",
        "MemusagePercentage": f"{x_mem:.1f}",
        "Mem_Average_percentage": f"{model[MEM_COL].get('avg', 0.0):.1f}",
        "Mem_MIN_percentage": f"{model[MEM_COL].get('min', 0.0):.1f}",
        "Mem_MAX_percentage": f"{model[MEM_COL].get('max', 0.0):.1f}"
    }

    payload = json.dumps({"parameters": params})
    cmd = f"{UBUS_ANOMALY_CMD} '{payload}'"

    try:
        res = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=10)
        
        try:
            out_data = json.loads(res.stdout)
            returned_index = out_data.get("name", res.stdout.strip())
        except (json.JSONDecodeError, AttributeError, TypeError):
            # Fallback if ubus output is not JSON
            returned_index = res.stdout.strip()
            
        # Flatten the returned index to single line so it doesn't break logs
        returned_index_str = str(returned_index).replace('\n', ' ').replace('\r', '')
            
        logger.info(f"Anomaly sent via ubus (index={returned_index_str}, PID={pid}, CMD={name})")
    except Exception as e:
        logger.error(f"Failed to send anomaly via ubus: {e}")


def test_process(group, model, state):

    full_rows = []

    group = group.sort_values("iteration")
    name  = group["process_name"].iloc[0]
    pid   = int(group["process_id"].iloc[0])   # cast: numpy.int64 is not JSON-serializable

    # =========================================================
    # UNSEEN PROCESS — no model exists yet for this CMD
    # =========================================================

    if model is None:

        proc_state = state.setdefault(name, {})
        new_spike_cpu = proc_state.get("new_spike_cpu", 0)
        new_spike_mem = proc_state.get("new_spike_mem", 0)
        last_new_iter_cpu = proc_state.get("last_new_iter_cpu")
        last_new_iter_mem = proc_state.get("last_new_iter_mem")

        unseen_cpu_count = proc_state.get("unseen_cpu_count", 0)
        unseen_cpu_sum   = proc_state.get("unseen_cpu_sum", 0.0)
        unseen_cpu_min   = proc_state.get("unseen_cpu_min", float('inf'))
        unseen_cpu_max   = proc_state.get("unseen_cpu_max", 0.0)

        unseen_mem_count = proc_state.get("unseen_mem_count", 0)
        unseen_mem_sum   = proc_state.get("unseen_mem_sum", 0.0)
        unseen_mem_min   = proc_state.get("unseen_mem_min", float('inf'))
        unseen_mem_max   = proc_state.get("unseen_mem_max", 0.0)

        for _, r in group.iterrows():
            ts       = r["timestamp"]
            cur_iter = r["iteration"]
            x_cpu    = r[CPU_COL]
            x_mem    = r[MEM_COL]

            unseen_cpu_count += 1
            unseen_cpu_sum += x_cpu
            unseen_cpu_min = min(unseen_cpu_min, x_cpu)
            unseen_cpu_max = max(unseen_cpu_max, x_cpu)
            run_cpu_avg = unseen_cpu_sum / unseen_cpu_count

            unseen_mem_count += 1
            unseen_mem_sum += x_mem
            unseen_mem_min = min(unseen_mem_min, x_mem)
            unseen_mem_max = max(unseen_mem_max, x_mem)
            run_mem_avg = unseen_mem_sum / unseen_mem_count

            # Dynamic check for CPU
            if x_cpu > NEW_PROC_CPU_THRESHOLD:
                new_spike_cpu += 1
            else:
                new_spike_cpu = 0

            # Dynamic check for Memory
            if x_mem > NEW_PROC_MEM_THRESHOLD:
                new_spike_mem += 1
            else:
                new_spike_mem = 0

            last_new_iter_cpu = cur_iter
            last_new_iter_mem = cur_iter

            state_cpu = "unseen_spike" if new_spike_cpu >= NEW_PROC_SUSTAIN_K else "unseen"
            state_mem = "unseen_spike" if new_spike_mem >= NEW_PROC_SUSTAIN_K else "unseen"
            
            flag_cpu = 1 if new_spike_cpu >= NEW_PROC_SUSTAIN_K else 0
            flag_mem = 1 if new_spike_mem >= NEW_PROC_SUSTAIN_K else 0
            
            flag_anomaly = 1 if (flag_cpu or flag_mem) else 0

            full_rows.append([
                ts,
                cur_iter,
                name,
                x_cpu,
                x_mem,
                flag_anomaly,
                state_cpu,
                state_mem,
                run_cpu_avg, unseen_cpu_min, unseen_cpu_max,
                run_mem_avg, unseen_mem_min, unseen_mem_max
            ])

            if flag_anomaly:
                send_anomaly_ubus(ts, pid, name, x_cpu, x_mem, flag_cpu, flag_mem,
                                  {
                                      CPU_COL: {"avg": run_cpu_avg, "min": unseen_cpu_min, "max": unseen_cpu_max},
                                      MEM_COL: {"avg": run_mem_avg, "min": unseen_mem_min, "max": unseen_mem_max}
                                  })
                send_anomaly_email(ts, pid, name, x_cpu, x_mem, state_cpu, state_mem)
                logger.warning(
                    f"ANOMALY | CMD={name} | "
                    f"CPU={x_cpu} ({state_cpu}) | "
                    f"MEM={x_mem} ({state_mem}) | "
                    f"iter={cur_iter} (NEW PROCESS)"
                )

        proc_state["new_spike_cpu"] = new_spike_cpu
        proc_state["new_spike_mem"] = new_spike_mem
        proc_state["last_new_iter_cpu"] = last_new_iter_cpu
        proc_state["last_new_iter_mem"] = last_new_iter_mem

        proc_state["unseen_cpu_count"] = unseen_cpu_count
        proc_state["unseen_cpu_sum"] = unseen_cpu_sum
        proc_state["unseen_cpu_min"] = unseen_cpu_min
        proc_state["unseen_cpu_max"] = unseen_cpu_max

        proc_state["unseen_mem_count"] = unseen_mem_count
        proc_state["unseen_mem_sum"] = unseen_mem_sum
        proc_state["unseen_mem_min"] = unseen_mem_min
        proc_state["unseen_mem_max"] = unseen_mem_max

        return full_rows

    # LOAD MODEL — anchor and sigma come from model.pkl only.


    cpu_anchor = model[CPU_COL]["anchor"]
    cpu_sigma  = model[CPU_COL]["sigma"]
    cpu_avg    = model[CPU_COL].get("avg", 0.0)
    cpu_min    = model[CPU_COL].get("min", 0.0)
    cpu_max    = model[CPU_COL].get("max", 0.0)

    mem_anchor = model[MEM_COL]["anchor"]
    mem_sigma  = model[MEM_COL]["sigma"]
    mem_avg    = model[MEM_COL].get("avg", 0.0)
    mem_min    = model[MEM_COL].get("min", 0.0)
    mem_max    = model[MEM_COL].get("max", 0.0)

    threshold_cpu = cpu_anchor
    threshold_mem = mem_anchor

    # LOAD STATE — spike counters only

    proc_state = state.get(name, {})

    spike_cpu = proc_state.get("spike_cpu", 0)
    spike_mem = proc_state.get("spike_mem", 0)

    last_active_iter_cpu = proc_state.get("last_iter_cpu")
    last_active_iter_mem = proc_state.get("last_iter_mem")

    # PROCESS EACH ITERATION

    for _, r in group.iterrows():

        ts       = r["timestamp"]
        cur_iter = r["iteration"]
        x_cpu    = r[CPU_COL]
        x_mem    = r[MEM_COL]
        # CPU
        if x_cpu == 0:
            state_cpu = "idle"
            flag_cpu  = 0

        else:
            is_spike_cpu = x_cpu > threshold_cpu + K_SIGMA * cpu_sigma

            if not is_spike_cpu:
                spike_cpu = 0
                state_cpu = "normal"
                flag_cpu  = 0

            else:
                spike_cpu += 1

                if spike_cpu < SUSTAIN_K:
                    state_cpu = "spike"
                    flag_cpu  = 0
                else:
                    state_cpu = "spike_chain"
                    flag_cpu  = 1

            last_active_iter_cpu = cur_iter

        # --------------------------------------------------
        # MEMORY
        # --------------------------------------------------

        if x_mem == 0:
            state_mem = "idle"
            flag_mem  = 0

        else:
            is_spike_mem = x_mem > threshold_mem + K_SIGMA * mem_sigma

            if not is_spike_mem:
                spike_mem = 0
                state_mem = "normal"
                flag_mem  = 0

            else:
                spike_mem += 1

                if spike_mem < SUSTAIN_K:
                    state_mem = "spike"
                    flag_mem  = 0
                else:
                    state_mem = "spike_chain"
                    flag_mem  = 1

            last_active_iter_mem = cur_iter

        # ANOMALY FLAG

        anomaly = int(flag_cpu or flag_mem)

        if anomaly == 1:
            send_anomaly_ubus(
                ts, pid, name,
                x_cpu, x_mem,
                flag_cpu, flag_mem,
                model
            )
            send_anomaly_email(ts, pid, name, x_cpu, x_mem, state_cpu, state_mem)
            logger.warning(
                f"ANOMALY | CMD={name} | "
                f"CPU={x_cpu} ({state_cpu}) | "
                f"MEM={x_mem} ({state_mem}) | "
                f"iter={cur_iter}"
            )

        # --------------------------------------------------
        # COLLECT ROW
        # full_rows includes every row (clean + anomalous).
        # --------------------------------------------------

        full_rows.append([
            ts,
            cur_iter,
            name,
            x_cpu,
            x_mem,
            anomaly,
            state_cpu,
            state_mem,
            cpu_avg, cpu_min, cpu_max,
            mem_avg, mem_min, mem_max
        ])

    # =========================================================
    # SAVE STATE
    # =========================================================

    state[name] = {
        "spike_cpu":     spike_cpu,
        "spike_mem":     spike_mem,
        "last_iter_cpu": last_active_iter_cpu,
        "last_iter_mem": last_active_iter_mem
    }

    return full_rows


def run_test(test_csv, model_path, state_path, last_iter):
    """
    Run anomaly detection on new rows in live_data.csv.
    Returns
    -------
    full_df    : DataFrame with all rows (clean + anomalous).
    new_iter   : Updated maximum iteration for next call.
    """

    df = pd.read_csv(test_csv)
    df["process_name"] = df["process_name"].astype(str)
    df["process_id"]   = df["process_id"].astype(int)

    # Process only new rows since last iteration
    df = df[df["iteration"] > last_iter]

    if df.empty:
        return pd.DataFrame(), last_iter

    # Load model — single source of truth for anchors and sigma
    models = {}
    if os.path.exists(model_path):
        with open(model_path, "rb") as f:
            models = pickle.load(f)

    # Load state — spike counters + anomaly index
    state = {}
    if os.path.exists(state_path):
        with open(state_path, "rb") as f:
            state = pickle.load(f)

    full_rows_all = []

    for name, g in df.groupby("process_name"):

        model     = models.get(name)
        full_rows = test_process(g, model, state)
        full_rows_all.extend(full_rows)

    # Cleanup stale processes from state to prevent memory leak
    max_iter = df["iteration"].max()
    keys_to_remove = []
    
    for name, proc_state in state.items():
        # Check against last known iterations for both seen and unseen models
        last_i_cpu = proc_state.get("last_iter_cpu")
        last_i_mem = proc_state.get("last_iter_mem")
        last_n_cpu = proc_state.get("last_new_iter_cpu")
        last_n_mem = proc_state.get("last_new_iter_mem")
        
        # Get the maximum iteration among all the tracking keys for this process
        iters = [i for i in [last_i_cpu, last_i_mem, last_n_cpu, last_n_mem] if i is not None]
        
        # If the process hasn't been active for the last 10 iterations (~10 mins), purge it
        if not iters or max(iters) < max_iter - 10:
            keys_to_remove.append(name)
            
    for name in keys_to_remove:
        del state[name]

    # Save updated state
    with open(state_path, "wb") as f:
        pickle.dump(state, f)

    # Update max iteration processed
    new_iter = int(df["iteration"].max())

    # Build full DataFrame — used by daily training
    full_df = pd.DataFrame(
        full_rows_all,
        columns=[
            "timestamp",
            "iteration",
            "process_name",
            "cpu_usage_%",
            "memory_usage_%",
            "anomaly",
            "state_cpu",
            "state_mem",
            "cpu_avg", "cpu_min", "cpu_max",
            "mem_avg", "mem_min", "mem_max"
        ]
    )

    # Automatically append any detected anomalies directly to a CSV report
    anomalies_only = full_df[full_df["anomaly"] == 1]
    if not anomalies_only.empty:
        anomalies_only.to_csv(
            ANOMALY_REPORT_PATH,
            mode='a',
            header=not os.path.exists(ANOMALY_REPORT_PATH),
            index=False
        )

    return full_df, max(last_iter, new_iter)
