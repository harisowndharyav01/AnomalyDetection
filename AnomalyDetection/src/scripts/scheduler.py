import sys
import os
import time
import logging
import threading

# Import config FIRST so the /lcm/pip3_libraries sys.path injection activates immediately!
from config import (
    UBUS_LOG_CMD,
    LOG_COLLECTION_INTERVAL,
    TRAIN_INTERVAL,
    MINIMUM_BOOTSTRAP_DAYS,
    LIVE_DATA_PATH,
    MODEL_DIR,
    MODEL_PATH,
    STATE_PATH,
    SYSTEM_LOG_LEVEL,
    SYSTEM_LOG_FORMATTER
)

# Now we can safely import heavy external dependencies like pandas
import pandas as pd

import parser
import train
import test
# not needed : import sys

logger = logging.getLogger('ANOMALY_DETECTION')
logger.setLevel(SYSTEM_LOG_LEVEL)
if not logger.handlers:
    sh = logging.StreamHandler(sys.stdout)
    # sh = logging.StreamHandler()
    sh.setFormatter(SYSTEM_LOG_FORMATTER)
    logger.addHandler(sh)


# -------------------------------------------------
# CHECK MODEL
# -------------------------------------------------

def model_exists():
    return os.path.exists(MODEL_PATH)


# -------------------------------------------------
# INITIAL TRAINING
# -------------------------------------------------

def run_initial_training():

    logger.info("Checking bootstrap period...")

    days = parser.get_accumulated_log_days()
    logger.info(f"Accumulated log spans {days:.2f} days")

    if days < MINIMUM_BOOTSTRAP_DAYS:
        logger.info(f"Not enough data yet ({days:.1f} days). Need {MINIMUM_BOOTSTRAP_DAYS:.0f}+ days.")
        return False

    logger.info("Bootstrap period complete. Running initial training.")

    if not os.path.exists(LIVE_DATA_PATH):
        logger.warning("No parsed data available for training.")
        return False

    df = pd.read_csv(LIVE_DATA_PATH)

    if df.empty:
        logger.warning("Parsed data is empty.")
        return False

    train.train_initial(
        stable_df=df,
        model_dir=MODEL_DIR
    )

    parser.clear_live_data()

    logger.info("Initial training complete.")
    return True


# -------------------------------------------------
# RUN DETECTION
# Parses new log data, runs anomaly detection on
# new rows only.
# -------------------------------------------------

def run_detection(last_detection_iter):

    if not os.path.exists(LIVE_DATA_PATH):
        return None, last_detection_iter

    # test.run_test() returns 2 values:
    # full_df    — all rows with anomaly flags (clean + anomalous)
    # new_iter   — updated iteration pointer
    full_df, new_iter = test.run_test(
        test_csv=LIVE_DATA_PATH,
        model_path=MODEL_PATH,
        state_path=STATE_PATH,
        last_iter=last_detection_iter
    )

    return full_df, new_iter


# -------------------------------------------------
# DAILY TRAINING
# Called every 24 hours.
# Receives full_df (clean + anomalous rows).
# train.train_daily() internally decides:
#   - baseline shift detected → use clean + shift run rows
#   - no shift               → use clean rows only
# -------------------------------------------------

def run_daily_training(data_buffer):

    if data_buffer is None or data_buffer.empty:
        logger.info("No data available. Daily training skipped.")
        return

    logger.info(f"Running daily training with {len(data_buffer)} total rows")

    train.train_daily(
        full_df=data_buffer,
        model_dir=MODEL_DIR
    )

    # Reset state after retraining so spike counters
    # start fresh with the new model
    if os.path.exists(STATE_PATH):
        os.remove(STATE_PATH)
        logger.info("State reset after retraining.")

    parser.clear_live_data()

    logger.info("Daily training complete.")


# -------------------------------------------------
# ANOMALY DETECTION AGENT (THREAD)
# -------------------------------------------------

class AnomalyDetectionAgent(threading.Thread):

    def __init__(self):
        super().__init__(daemon=True, name="AnomalyDetectionAgent")
        self._stop_event = threading.Event()

    def stop(self):
        logger.info("Stop signal received.")
        self._stop_event.set()

    def _collect(self):
        try:
            parser.collect_log_data(UBUS_LOG_CMD)
        except Exception:
            logger.exception("Log collection failed.")

    def run(self):

        logger.info("Anomaly Detection Agent started.")

        last_train_time    = time.time()
        
        last_detection_iter = 0
        if os.path.exists(LIVE_DATA_PATH):
            try:
                df_init = pd.read_csv(LIVE_DATA_PATH)
                if not df_init.empty and "iteration" in df_init.columns:
                    last_detection_iter = int(df_init["iteration"].max())
            except Exception:
                pass

        data_buffer        = None

        while not self._stop_event.is_set():

            self._collect()

            now = time.time()

            # ===========================
            # BOOTSTRAP PHASE (no model)
            # ===========================

            if not model_exists():

                try:
                    trained = run_initial_training()

                    if trained:
                        # last_train_time reset here so the first daily
                        # retrain fires 24h after initial training completes,
                        # not 24h after agent boot.
                        last_train_time    = time.time()
                        last_detection_iter = 0
                        if os.path.exists(LIVE_DATA_PATH):
                            try:
                                df_init = pd.read_csv(LIVE_DATA_PATH)
                                if not df_init.empty and "iteration" in df_init.columns:
                                    last_detection_iter = int(df_init["iteration"].max())
                            except Exception:
                                pass
                        
                        data_buffer        = None

                except Exception:
                    logger.exception("Initial training check failed.")

                # Proceed to detection even during bootstrap to catch runaway new processes
            
            # ===========================
            # DETECTION (every 60 sec)
            # ===========================

            try:

                # Safety check — reset offset if live data was cleared
                if os.path.exists(LIVE_DATA_PATH):
                    try:
                        df_check = pd.read_csv(LIVE_DATA_PATH)
                        if not df_check.empty and "iteration" in df_check.columns:
                            max_file_iter = int(df_check["iteration"].max())
                            if last_detection_iter > max_file_iter:
                                last_detection_iter = 0
                    except Exception:
                        pass

                full_df, last_detection_iter = run_detection(last_detection_iter)

                # Buffer full_df (clean + anomalous) for daily training
                if full_df is not None and not full_df.empty:
                    if data_buffer is None:
                        data_buffer = full_df
                    else:
                        data_buffer = pd.concat(
                            [data_buffer, full_df],
                            ignore_index=True
                        )

            except Exception:
                logger.exception("Detection failed.")

            # ===========================
            # DAILY TRAINING (every 24h)
            # ===========================

            if model_exists() and (now - last_train_time >= TRAIN_INTERVAL):

                logger.info("Starting daily retraining.")

                try:
                    run_daily_training(data_buffer)
                except Exception:
                    logger.exception("Daily training failed.")
                finally:
                    # data_buffer always cleared after daily training
                    # attempt — success or failure — to prevent unbounded
                    # memory growth on repeated failures.
                    data_buffer        = None
                    # live_data.csv is cleared in run_daily_training, so iter starts fresh
                    last_detection_iter = 0

                last_train_time = now

            # Sleep until next collection cycle
            if self._stop_event.wait(timeout=LOG_COLLECTION_INTERVAL):
                break

        logger.info("Anomaly Detection Agent stopped.")


# -------------------------------------------------
# Standalone usage for testing
# -------------------------------------------------

if __name__ == "__main__":
    agent = AnomalyDetectionAgent()
    agent.start()
    try:
        while agent.is_alive():
            agent.join(timeout=1)
    except KeyboardInterrupt:
        agent.stop()
        agent.join()
