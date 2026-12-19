#!/usr/bin/env bash
# 복사한 뒤 최종 후보를 보기 전에 아래 값을 수정하고 그대로 고정하세요.
set -euo pipefail
repo_root=$(git rev-parse --show-toplevel)
cd "$repo_root"
track=batch
candidate=mine_cap28
seeds=22,33,44
chat_itl_ms=100
chat_gap_ms=100
deadline_s=17
output=${1:-results/final/my-confirm}
config_file=${2:-submissions/final/mynozgg-boop/my_configs.json}

config_args=()
if [ -n "$config_file" ]; then
  config_args=(--config-file "$config_file")
fi

python3 final_projects/run.py "$track" --configs "baseline,$candidate" --seeds "$seeds" \
  --profiles standard,stress --order paired --out "$output" "${config_args[@]}"
python3 final_projects/analyze.py "$output" \
  --chat-itl-ms "$chat_itl_ms" --chat-gap-ms "$chat_gap_ms" --deadline-s "$deadline_s" \
  --csv "$output/summary.csv" --plot "$output/summary.png"
