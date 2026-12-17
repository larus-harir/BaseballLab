"""Linux smoke test. Sample aggregate web + research RSS, excluding Chromium."""
import subprocess
import sys
import time
from pathlib import Path


def sample(server):
    processes = [server]
    for folder in Path("/proc").glob("[0-9]*"):
        try:
            # Some kernels do not expose /proc/<pid>/task/<tid>/children.
            stat = (folder/"stat").read_text().rsplit(")", 1)[1].split()
            if stat[1] != server.name:
                continue
            if b"baseball_lab.web.public_worker" in (folder/"cmdline").read_bytes().split(b"\0"):
                processes.append(folder)
        except (OSError, UnicodeError):
            continue
    total = 0
    for folder in processes:
        try:
            status = (folder/"status").read_text()
        except (FileNotFoundError, ProcessLookupError):
            continue
        total += sum(int(row.split()[1]) for row in status.splitlines() if row.startswith("VmRSS:"))
    return total, len(processes) > 1


def main():
    if not Path("/proc/self/status").exists():
        raise SystemExit("Linux /proc required")
    test = Path(__file__).with_name("check_render_research_browser.py")
    peaks = [0, 0]
    with subprocess.Popen([sys.executable, str(test)]) as process:
        while process.poll() is None:
            total, worker = sample(Path("/proc") / str(process.pid))
            peaks[worker] = max(total, peaks[worker])
            time.sleep(.05)
    print(f"Server alone {peaks[0]/1024:.1f} MiB; with worker {peaks[1]/1024:.1f} MiB")
    if process.returncode:
        raise SystemExit(process.returncode)
    if not peaks[1] or max(peaks) >= 448*1024:
        raise SystemExit("Missing worker samples or less than 64 MiB headroom")


if __name__ == "__main__":
    main()
