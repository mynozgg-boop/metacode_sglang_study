import json
from pathlib import Path
from statistics import mean
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

root = Path(__file__).resolve().parent
base = root / "results/m2/baseline_batch_20261215T103942Z/raw"
out = root / "results" / "trace"
out.mkdir(parents=True, exist_ok=True)
data = {}
for p in ("standard", "stress"):
    f = base / f"baseline_{p}_s11.json"
    data[p] = json.loads(f.read_text(encoding="utf-8"))["requests"]

for p, rows in data.items():
    print(f"\n=== {p} ===")
    for k in ("t_start_rel", "ttft", "e2e", "finish_s"):
        print(f"{k}: mean={mean(r[k] for r in rows):.3f}s")
    print("Last 5 completed requests:")
    for r in sorted(rows, key=lambda r: r["finish_s"])[-5:]:
        print(r["idx"], r["completion_tokens"],
              round(r["finish_s"], 3))

plt.figure(figsize=(10, 5))
for p, rows in data.items():
    t = sorted(r["finish_s"] for r in rows)
    plt.step([0]+t, list(range(len(t)+1)),
             where="post", label=p)
plt.axvline(17, linestyle="--", label="Deadline")
plt.xlabel("Elapsed time (s)")
plt.ylabel("Completed requests")
plt.title("Baseline cumulative completion - seed 11")
plt.legend()
plt.grid(alpha=0.3)
plt.tight_layout()
plt.savefig(out / "cumulative_completion.png", dpi=160)
plt.close()

for p, rows in data.items():
    plt.figure(figsize=(10, 7))
    for r in sorted(rows, key=lambda r: r["idx"]):
        start = r["t_start_rel"]
        color = "tab:orange" if r["completion_tokens"] > 128 else "tab:blue"
        plt.barh(r["idx"], r["e2e"], left=start,
                 color=color, height=0.8)
    plt.xlabel("Elapsed time (s)")
    plt.ylabel("Request index")
    plt.title(f"Baseline {p} request timeline")
    plt.tight_layout()
    plt.savefig(out / f"timeline_{p}.png", dpi=160)
    plt.close()

import re

for p in ("standard", "stress"):
    lines = (out / f"baseline_{p}_s11.log").read_text(
        encoding="utf-8").splitlines()
    running, queue = [], []
    for line in lines:
        if "Decode batch" not in line:
            continue
        a = re.search(r"#running-req: (\d+)", line)
        b = re.search(r"#queue-req: (\d+)", line)
        if a and b:
            running.append(int(a.group(1)))
            queue.append(int(b.group(1)))
    plt.figure(figsize=(10, 5))
    plt.step(range(1, len(running)+1), running,
             where="post", label="Running")
    plt.step(range(1, len(queue)+1), queue,
             where="post", label="Queue")
    plt.axhline(8, linestyle="--", label="Running cap")
    plt.xlabel("Decode log observation index")
    plt.ylabel("Requests")
    plt.title(f"Baseline {p} scheduler trace")
    plt.legend()
    plt.grid(alpha=0.3)
    plt.tight_layout()
    plt.savefig(out / f"scheduler_{p}.png", dpi=160)
    plt.close()
