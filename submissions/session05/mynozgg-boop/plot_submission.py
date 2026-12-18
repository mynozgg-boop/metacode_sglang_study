from pathlib import Path
import pandas as pd
import matplotlib.pyplot as plt

root = Path(__file__).resolve().parent
df = pd.read_csv(root / "results" / "s05_graph_effect.csv")
batches = [1, 8, 16, 28, 32]
colors = {512: "#2878B5", 2048: "#E58B32"}

plt.rcParams.update({"font.size": 11})

fig, ax = plt.subplots(figsize=(10, 5.5))

for il, g in df.groupby("input_len"):
    g = g.sort_values("batch_size")
    x = g["batch_size"]
    y = g["effect_off_over_on"]
    ax.plot(x, y, "o-", color=colors[il],
            linewidth=2, label=f"Input {il}")
    for a, b in zip(x, y):
        offset = 10 if il == 512 else -17
        if il == 2048 and a >= 28:
            offset = -28
        if a == 1:
            offset = -17 if il == 512 else 10
        ax.annotate(f"{b:.3f}x", (a, b),
                    xytext=(0, offset),
                    textcoords="offset points",
                    ha="center", color=colors[il])

ax.axhline(1, color="gray", linestyle="--",
           label="No speedup")
ax.set_xticks(batches)
ax.set_ylim(0.95, 1.68)
ax.set_xlabel("Batch size")
ax.set_ylabel("Speedup (OFF / ON)")
ax.set_title("CUDA Graph Speedup by Batch Size")
ax.grid(alpha=0.2)
ax.legend()
fig.text(0.5, 0.02,
         "RTX 4090 | Qwen3-1.7B | Output 64 tokens",
         ha="center", fontsize=10)
fig.tight_layout(rect=[0, 0.06, 1, 1])
fig.savefig(root / "figures/s05_graph_effect_final.png",
            dpi=200)
plt.close(fig)

fig, ax = plt.subplots(figsize=(10, 5.5))

for il, g in df.groupby("input_len"):
    g = g.sort_values("batch_size")
    for arm, style in [("on", "-"), ("off", "--")]:
        x = g["batch_size"]
        y = g[f"{arm}_median_decode_latency_ms"]
        ax.plot(x, y, marker="o", linestyle=style,
                color=colors[il], linewidth=2,
                label=f"Input {il} | {arm.upper()}")
        for a, b in zip(x, y):
            offset = 10 if arm == "off" else -17
            if a == 1 and il == 2048 and arm == "on":
                offset = 12
            if a in (1, 8) and il == 512 and arm == "off":
                offset = -17
            ax.annotate(f"{b:.2f}", (a, b),
                        xytext=(0, offset),
                        textcoords="offset points",
                        ha="center", fontsize=9,
                        color=colors[il])

ax.set_xticks(batches)
ax.set_xlabel("Batch size")
ax.set_ylabel("Median decode latency (ms)")
ax.set_title("Decode Latency: CUDA Graph ON vs OFF")
ax.set_ylim(3.5, 15)
ax.grid(alpha=0.2)
ax.legend()
fig.text(0.5, 0.02,
         "RTX 4090 | Qwen3-1.7B | Output 64 tokens",
         ha="center", fontsize=10)
fig.tight_layout(rect=[0, 0.06, 1, 1])
fig.savefig(root / "figures/s05_decode_latency_final.png",
            dpi=200)
plt.close(fig)

print("Saved 2 submission graphs.")
