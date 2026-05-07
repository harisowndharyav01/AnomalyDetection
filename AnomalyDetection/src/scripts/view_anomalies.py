import os
import sys

# Import config FIRST so the /lcm/pip3_libraries sys.path injection activates immediately!
from config import ANOMALY_REPORT_PATH

# Now import heavy packages installed in /lcm
import pandas as pd
from tabulate import tabulate

def print_anomaly_report():
    if not os.path.exists(ANOMALY_REPORT_PATH):
        print(f"No anomalies have been recorded yet. The report file '{ANOMALY_REPORT_PATH}' does not exist.")
        return

    df = pd.read_csv(ANOMALY_REPORT_PATH)

    if df.empty:
        print("The anomaly report is currently empty.")
        return

    # Select and format columns for a clean view
    view_df = df[[
        "timestamp", 
        "process_name", 
        "cpu_usage_%", 
        "memory_usage_%", 
        "state_cpu", 
        "state_mem"
    ]]

    # Group duplicate anomalies across consecutive iterations if needed, or simply print the raw events.
    # We will print the raw list but formatted cleanly.
    
    print("==================================================")
    print("               ANOMALY DETECTIONS                 ")
    print("==================================================")
    print(f"Total anomalies recorded: {len(df)}")
    print("==================================================\n")
    
    # tabulate prints dataframes nicely
    print(tabulate(view_df, headers='keys', tablefmt='psql', showindex=False))

if __name__ == "__main__":
    print_anomaly_report()