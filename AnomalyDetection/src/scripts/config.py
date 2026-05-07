import os
import sys
import logging

# ================================
# EXTERNAL DEPENDENCY PATH
# ================================
# Because /overlay is limited, pip3 dependencies like pandas, numpy, tabulate 
# can be installed here. We inject this into the sys.path first!
LIB_DIR = "/lcm/pip3_libraries"
if os.path.exists(LIB_DIR) and LIB_DIR not in sys.path:
    sys.path.insert(0, LIB_DIR)

# ================================
# DIRECTORY SETUP
# ================================

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Point to persistent storage, with a fallback for local Windows testing
PERSISTENT_DIR = "/lcm/anomaly_logs"
if not os.path.exists("/lcm"):
    PERSISTENT_DIR = os.path.join(BASE_DIR, "lcm_anomaly_logs")

MODEL_DIR = os.path.join(PERSISTENT_DIR, "models")
DATA_RAW_DIR = os.path.join(PERSISTENT_DIR, "data", "raw")
for d in [MODEL_DIR, DATA_RAW_DIR]:
    os.makedirs(d, exist_ok=True)

# ================================
# LOG COLLECTION
# ================================

UBUS_LOG_CMD = 'ubus-cli Device.AIServices.AnomalyDetection.ProcessData?'
UBUS_ANOMALY_CMD = 'ubus call AIServices.AnomalyDetection.Processed_data _add'
LOG_COLLECTION_INTERVAL = 60

# ================================
# FILE PATHS
# ================================

LIVE_DATA_PATH = os.path.join(DATA_RAW_DIR, "live_data.csv")
TOP_PROCESS_PATH = os.path.join(DATA_RAW_DIR, "top_process.csv")
MODEL_PATH = os.path.join(MODEL_DIR, "model.pkl")
STATE_PATH = os.path.join(MODEL_DIR, "state.pkl")
ANOMALY_REPORT_PATH = os.path.join(PERSISTENT_DIR, "data", "outputs", "anomalies.csv")
os.makedirs(os.path.dirname(ANOMALY_REPORT_PATH), exist_ok=True)

# ================================
# LOGGING
# ================================

SYSTEM_LOG_LEVEL = logging.INFO
SYSTEM_LOG_FORMAT = '%(asctime)s - [ANOMALY DETECTION] - %(name)s - %(levelname)s - %(message)s'
SYSTEM_LOG_FORMATTER = logging.Formatter(SYSTEM_LOG_FORMAT)

# ================================
# FEATURES
# ================================

CPU_COL = "cpu_usage_%"
MEM_COL = "memory_usage_%"

FEATURES = [CPU_COL, MEM_COL]

# ================================
# MODEL PARAMETERS
# ================================

ALPHA = 0.1
K_SIGMA = 3
SUSTAIN_K = 2
ADAPT_K = 10

# ================================
# NEW PROCESS THRESHOLDS
# ================================

NEW_PROC_CPU_THRESHOLD = 50.0
NEW_PROC_MEM_THRESHOLD = 50.0
NEW_PROC_SUSTAIN_K = 2

# ================================
# EMAIL NOTIFICATION
# ================================

EMAIL_ENABLED = False
EMAIL_SENDER = "boobathiboobathi1357@gmail.com"
EMAIL_RECEIVER = "boobathirajakm@gmail.com"
EMAIL_PASSWORD = "rrqh mkdw kxys epnn"
EMAIL_SMTP_SERVER = "smtp.gmail.com"
EMAIL_SMTP_PORT = 587

# ================================
# TRAINING PARAMETERS
# ================================

BIN_WIDTH = 10
TAIL_FREQ = 0.01
MARGIN = 2.0
FACTOR = 3

MIN_SAMPLES = 10

# ================================
# PIPELINE TIMINGS
# ================================

TEST_INTERVAL = 60   
TRAIN_INTERVAL = 24 * 60 * 60

# ================================
# BOOTSTRAP & TRAINING WINDOW
# ================================

MINIMUM_BOOTSTRAP_DAYS = 1 
TRAIN_WINDOW_DAYS = 1