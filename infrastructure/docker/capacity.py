"""Evaluate physical capacity inside the disposable guard on Linux Docker Engine."""
import shutil
from pathlib import Path

memory = dict(line.split(":",1) for line in Path("/proc/meminfo").read_text().splitlines())
if int(memory["MemAvailable"].split()[0]) < 4 * 1024**2:
    raise SystemExit("Insufficient available memory (requires 4 GiB)")
if shutil.disk_usage("/").free < 16 * 1024**3:
    raise SystemExit("Insufficient Docker storage headroom (requires 16 GiB)")
print("Capacity thresholds satisfied")
