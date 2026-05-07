import time
import math

TARGET_KB = 260000            # 260 MB to hit 15%
HOLD_TIME_SECS = 200          # Hold for a bit over 3 minutes (200 seconds)

print(f"Simulating a new process consuming 15% memory")
print(f"Targeting allocation of {TARGET_KB} KB...")

# Allocate the target memory in larger chunks to speed up allocation
CHUNK_KB = 2000
memory_holder = []
allocated = 0

while allocated < TARGET_KB:
    memory_holder.append(bytearray(CHUNK_KB * 1024))
    allocated += CHUNK_KB
    time.sleep(0.01)  # tiny delay to spread out allocations slightly

print(f"Memory successfully allocated. Holding for {HOLD_TIME_SECS} seconds...")
print(f"This should trigger the NEW_PROC_MEM_THRESHOLD (> 10%) after 2 minutes.")

start_time = time.time()
elapsed = 0

while elapsed < HOLD_TIME_SECS:
    # Burn a tiny amount of CPU so the process is considered "active" by top/ubus
    _ = math.sqrt(math.pi * math.pi)
    time.sleep(1)
    
    elapsed = time.time() - start_time
    if int(elapsed) % 30 == 0:
        print(f"... holding memory. Elapsed: {int(elapsed)} / {HOLD_TIME_SECS} seconds.")

print("\nSimulation complete. Freeing memory and exiting.")
