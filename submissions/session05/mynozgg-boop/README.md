# CUDA Graph: Batch가 커질수록 Decode 최적화 효과는 대체로 감소한다

## Hypothesis

강의 §3에서 CUDA Graph는 커널 launch overhead를 줄이는 최적화이다.
작은 batch에서는 효과가 크고, batch와 context가 증가하면 GPU 작업 부담이 커져 효과가 1배에 가까워질 것으로 예상했다.
실험 전 정성적 가설은 설정했으나 정량적 예측값은 기록하지 못했다.

## Setup

- GPU: NVIDIA RTX 4090 (24GB)
- Model: Qwen/Qwen3-1.7B
- SGLang: v0.5.23
- Batch: 1, 8, 16, 28, 32
- Input: 512, 2048 tokens
- Output: 64 tokens (고정)
- 비교 변수: Decode CUDA Graph ON/OFF
- 조건별 1회 실행, warm-up 이후 decode step latency 중앙값 비교

실험 명령:

~~~bash
BS="1 8 16 28 32" IN=512 OUT=64 bash session05_execution/code/onebatch_sweep.sh graph_on
BS="1 8 16 28 32" IN=512 OUT=64 bash session05_execution/code/onebatch_sweep.sh graph_off --cuda-graph-backend-decode disabled
BS="1 8 16 28 32" IN=2048 OUT=64 bash session05_execution/code/onebatch_sweep.sh graph_on_2k
BS="1 8 16 28 32" IN=2048 OUT=64 bash session05_execution/code/onebatch_sweep.sh graph_off_2k --cuda-graph-backend-decode disabled
~~~

## Result

효과 배율 = OFF latency / ON latency (1보다 크면 ON이 빠름)

![CUDA Graph Speedup](figures/s05_graph_effect_final.png)

| Batch | Input 512 | Input 2048 | KV 비중 (512) | KV 비중 (2048) |
|---:|---:|---:|---:|---:|
| 1 | 1.5309x | 1.5859x | 1.8% | 6.5% |
| 8 | 1.3412x | 1.1072x | 12.7% | 35.7% |
| 16 | 1.2036x | 1.0548x | 22.5% | 52.6% |
| 28 | 1.1014x | 1.0331x | 33.7% | 66.0% |
| 32 | 1.0762x | 1.0371x | 36.7% | 68.9% |

[Decode Latency 상세 그래프](figures/s05_decode_latency_final.png)

10개 비교 조건 모두에서 ON이 빨랐다.
최대 효과는 Input 2048, Batch 1의 1.5859배였고,
최소 효과는 Input 2048, Batch 28의 1.0331배였다.

## Why?

강의 §3의 step bytes 추정식:

`Weight bytes + Batch × 평균 Context × KV bytes/token`

Batch 28에서 Input을 512에서 2048로 증가시키면
추정 KV 읽기 비중은 33.7%에서 66.0%로 증가했고,
CUDA Graph 적용에 따른 latency 감소율은 9.21%에서 3.21%로 감소했다.

이는 GPU 작업 부담이 커질수록 launch overhead 감소의 상대적 효과가 작아질 수 있다는 가설과 부합한다.

다만 Batch 1에서는 Input 증가 시 효과가 오히려 증가했고,
Input 2048의 Batch 28에서 32 사이에서도 소폭 증가했다.

ON 로그의 capture batch 목록은 [1, 2, 4, 8, 12, 16, 24, 32]였다.
OFF 로그에서는 decode graph capture 완료 기록이 없었다.
Batch 28의 graph padding 가능성은 있으나 실제 실행 경로는 확인하지 못했다.

## Cost & Limits

- Decode graph capture 시간: 0.98~1.06초
- Decode graph capture 메모리: 0.11GB
- Graph 버퍼 메모리는 KV pool 용량을 줄일 수 있다.
- KV 비중과 유효 대역폭은 모델 기반 추정값이며 실제 DRAM 측정값이 아니다.
- 독립 반복 측정과 프로파일링을 수행하지 않아 작은 차이의 재현성과 물리적 원인을 확정할 수 없다.
- 측정 범위에서 효과는 감소했지만 완전히 사라지지는 않았다.
- 모델 revision과 PyTorch 세부 버전은 별도로 기록하지 못했다.
- GPU 실험 소요 시간은 약 12분이며 실제 과금액은 미확인이다.

## Reproducibility

- [원본 측정 데이터](results/s05_onebatch.jsonl)
- [측정 결과 CSV](results/s05_onebatch.csv)
- [ON/OFF 비교 CSV](results/s05_graph_effect.csv)
- [실험 로그](logs/)
- [GPU 환경](logs/gpu.txt)
- [그래프 생성 코드](plot_submission.py)

그래프 생성:

~~~bash
python submissions/session05/mynozgg-boop/plot_submission.py
~~~

제출용 코드 실행 전후 두 PNG의 SHA256 해시가 동일함을 확인했다.
