# SGLang 최적화 최종 프로젝트 - 안민호

## 프로젝트 개요
- Track: Batch
- GPU: RTX 4090
- Model: Qwen3-1.7B
- Baseline: max-running-requests=8
- 독립 후보: mine_cap28
- 목표: output_tok_per_s 최대화
- 제약: wall_s 17초 이내

현재 M1, M2를 수행했으며 후보 실험은 아직 진행하지 않았다.

## M2 Baseline 결과 (seed 11)

| Metric | Standard | Stress |
|---|---:|---:|
| Completed | 96/96 | 96/96 |
| Output tok/s | 1032.65 | 1307.57 |
| Wall time (s) | 11.899 | 14.096 |
| Deadline | Pass | Pass |

Deadline은 baseline 실측을 기준으로 17초로 고정했다.

## Trace 분석 요약

- Running cap8 도달 관측 비율: Standard 100%, Stress 85%.
- KV Cache 최대 사용률: 4%, 5%.
- Retract 발생 없음.
- Stress에서 Continuous Batching 동작을 확인했다.
- 마지막 긴 요청(idx=92)의 단독 완료 구간은 약 0.552초였다.
- Running limit 완화의 효과를 M3에서 검증할 예정이다.

## Trace 그래프

### 누적 요청 완료
![Completion](results/trace/cumulative_completion.png)

### Standard Scheduler
![Standard](results/trace/scheduler_standard.png)

### Stress Scheduler
![Stress](results/trace/scheduler_stress.png)

### Standard Timeline
![Timeline](results/trace/timeline_standard.png)

### Stress Timeline
![Timeline](results/trace/timeline_stress.png)

## 분석 재현

저장소 루트에서 실행한다.

    python submissions/final/mynozgg-boop/trace_analysis.py

상세 가설, 사전 예측, 실측 비교 및 Deadline 근거는
[milestones.md](milestones.md)를 참고한다.

서버 로그 관측 횟수는 실제 시간 비율과 구분한다.
