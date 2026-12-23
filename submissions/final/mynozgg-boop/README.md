# SGLang 최적화 최종 프로젝트 - 안민호

## 1. 프로젝트 목적

RTX 4090에서 Qwen3-1.7B의 Batch 처리량(output tokens/s)을 높이는 것이 목표다. 전체 요청 완료 시간(wall_s)은 baseline 실측으로 결정한 Deadline 이내여야 한다. 독립 후보 `mine_cap28`은 baseline의 `max-running-requests=8`을 28로 변경한다. CUDA Graph 상한 32는 유지한다.

**진행 상태:** M1~M4, 동일 seed 반복 및 clean reproduction 완료. 실험 및 보고서 내용 검토를 완료했다. 사전 기록은 [milestones.md](milestones.md)에 보존한다.

### Batch의 기본 개념

Batch는 여러 요청을 묶어 함께 처리하는 단위이며, Batch size는 해당 Batch에 포함된 요청 수다. 일반적인 Decode step에서는 실행 중인 요청마다 다음 토큰 하나를 생성한다. 예를 들어 Batch 1은 한 step에 총 1토큰, Batch 8은 총 8토큰을 생성한다. 여러 요청을 함께 연산하면 GPU 자원을 효율적으로 활용할 수 있지만, Batch가 커지면 step 시간도 증가할 수 있으므로 처리량이 반드시 선형적으로 증가하지는 않는다.

![Batch 개념도](results/presentation/intro_batch_concept.png)

### cap8, cap16, cap28, cap32의 의미

이 보고서에서 cap은 서버의 `max-running-requests` 설정값을 의미한다. cap8, cap16, cap28, cap32는 각각 동시에 최대 8개, 16개, 28개, 32개의 요청을 실행할 수 있다는 뜻이다. cap8은 baseline, cap28은 사전 등록한 독립 후보이며, cap16과 cap32는 M3에서 비교하는 탐색 조건이다.

![Running limit별 최대 실행 가능 슬롯](results/presentation/intro_cap_slots.png)

cap은 실제 Batch size가 아니라 실행 요청 수의 상한이다. M1에서는 고정된 Batch size별 성능을 측정하고, M2 이후 실제 Workload 실험에서는 Running limit을 설정한다. Continuous Batching에서는 요청 완료 및 신규 요청 유입에 따라 실제 Running 수가 달라질 수 있다.

## 2. Workload 구성

| 항목 | Standard | Stress |
|---|---:|---:|
| 요청 수 | 96 | 96 |
| Client worker | 32 | 32 |
| 요청당 입력 | 512 | 512 |
| 출력 128토큰 요청 | 96 | 72 |
| 출력 384토큰 요청 | 0 | 24 |
| 총 입력 토큰 | 49,152 | 49,152 |
| 총 출력 토큰 | 12,288 | 18,432 |

Workload는 실험에서 처리할 전체 요청의 구성이다. 두 조건 모두 96개 요청과 요청당 512개 입력 토큰을 사용한다. Standard는 모든 요청의 출력 길이를 128토큰으로 설정한다. Stress는 요청 순서상 4개마다 첫 요청(idx 0, 4, 8, ...)의 출력 길이를 384토큰으로 설정하고 나머지는 128토큰으로 유지한다.

![Standard와 Stress 요청 순서 예시](results/presentation/intro_workload_pattern.png)

위 그림은 처음 8개 요청의 출력 길이 예시이며 실제 실행 Batch의 구성을 나타내지는 않는다. Standard의 총 출력량은 `96 × 128 = 12,288`토큰, Stress는 `72 × 128 + 24 × 384 = 18,432`토큰이다. 입력량은 동일하지만 출력량은 50% 증가한다. 출력 길이가 다른 요청이 섞일 때 Batch 처리 효율과 전체 완료 시간이 어떻게 달라지는지 비교하기 위한 구성이다.

![Workload 구성](results/presentation/workload_grid.png)

![총 토큰 비교](results/presentation/workload_tokens.png)

![request_token_lengths](results/presentation/request_token_lengths.png)

## 3. Client concurrency와 Running limit

Client worker 32개는 동시에 HTTP 요청을 보낼 수 있는 최대 수이고, Running limit은 서버에서 동시에 실행할 수 있는 요청 수의 상한이다. cap8에서 32개 요청이 서버에 도착하고 실행 슬롯이 모두 찼다고 가정하면 Running 8개, 서버 Queue 24개, 아직 Client에서 대기하는 요청 64개로 설명할 수 있다.

![초기 슬롯 구성 개념도](results/presentation/running_limit.png)

위 그림은 이상적인 초기 상태이며 실측 순간의 스냅샷이 아니다. 이 Workload에서는 worker가 32개이므로 cap을 32보다 높여도 동시 HTTP 요청 수 자체는 늘지 않는다.

## 4. S02 사전 실험 근거

![S02 동시성 실측](results/presentation/s02_concurrency.png)

Client concurrency 8에서 32로 증가할 때 처리량은 1346.03에서 3420.08 tok/s로 증가했다(2.54배). 일정한 효율을 가정한 선형 기대값 5384.12 tok/s의 약 63.5%다. 이는 동시성 증가가 처리량을 높일 가능성을 보여주지만, Client concurrency와 서버 Running limit은 서로 다른 설정이다. 따라서 이 결과만으로 cap28의 성능을 확정하지 않는다.

## 5. M1 one_batch 실측

입력 512, 출력 64, CUDA Graph ON, RTX 4090, SGLang 0.5.23. run_id: `base_20261215T095949Z`.

| Batch | Prefill (ms) | Median decode step (ms) | Decode tok/s |
|---:|---:|---:|---:|
| 8 | 83.735 | 5.902 | 1355.47 |
| 16 | 256.091 | 6.514 | 2456.41 |
| 28 | 304.922 | 7.455 | 3755.65 |
| 32 | 335.509 | 7.671 | 4171.80 |

![Prefill](results/presentation/m1_prefill.png)
![Decode step](results/presentation/m1_decode_step.png)
![Decode throughput](results/presentation/m1_decode_throughput.png)

일반적인 Decode step에서는 실행 중인 요청마다 다음 토큰 하나를 생성한다. Batch가 커지면 step당 생성 토큰 수가 늘지만 step 시간도 증가할 수 있다.

## 6. 3.5배 기대와 2.77배 실측의 차이

![선형 기대와 실측](results/presentation/scaling_gap.png)

![scaling_56_tokens](results/presentation/scaling_56_tokens.png)

Decode 처리량의 단순 모델은 `Batch / step 시간(초)`이다. Batch 8→28은 3.5배지만 step 시간은 5.902→7.455ms로 약 26.3% 증가했다. 따라서 처리량 비율은 `3.5 / 1.263 ≈ 2.77`이다. 선형 기대값 4744.15 tok/s 대비 실측 3755.65 tok/s는 약 20.8% 낮다.

전체 실행 요청에서 합산하여 56토큰을 생성한다고 가정한 계산 예시(요청당 56토큰이 아니며, Prefill 제외, 새로운 실험이 아님):

| 조건 | Step 수 | Step 시간 | 합계 |
|---|---:|---:|---:|
| Batch 8 | 7 | 5.902ms | 41.314ms |
| Batch 28, 일정 step 가정 | 2 | 5.902ms | 11.804ms |
| Batch 28, 실측 step 적용 | 2 | 7.455ms | 14.910ms |

이 계산은 증가폭의 차이를 수학적으로 설명한다. step 시간이 증가한 물리적 원인을 측정한 것은 아니다.

## 7. Batch 8→16 Prefill 급증 분석

![Prefill 급증](results/presentation/prefill_anomaly.png)

![prefill_input_rate](results/presentation/prefill_input_rate.png)

입력량은 4096→8192토큰으로 2배지만 Prefill은 83.735→256.091ms로 약 3.06배 증가했다. 일정 입력 처리율을 가정한 기대 시간은 167.470ms이며 실측은 약 88.621ms(52.9%) 더 길다. 입력 처리율은 약 48,916→31,989 tok/s로 감소했다. 원인은 현재 데이터만으로 확정할 수 없다. 이번에는 별도의 one_batch 반복 검증을 수행하지 않았다.

**추가 고찰 — CUDA Graph 영향 가능성**

이전 과제에서 살펴본 CUDA Graph의 실행 오버헤드 감소 효과를 고려하면, Batch 크기에 따른 Prefill CUDA Graph 적용 조건이나 Chunked Prefill의 실행 방식 차이가 영향을 주었을 가능성이 있다. 다만 Batch 28과 32에서는 입력 처리율이 다시 회복되므로 CUDA Graph의 영향만으로 Batch 16의 처리율 저하를 설명하기는 어렵다. M1은 성능 예측을 위한 사전 측정이며, 동일 조건의 반복 측정 및 CUDA Graph 활성화·비활성화 비교를 수행하지 않았다. 따라서 이는 검증된 원인이 아닌 추가 검증이 필요한 가설이다.

## 8. 고정 물결 모델의 완료 시간 예측

한 물결이 모두 완료된 후 다음 물결을 시작한다고 가정한다. 첫 토큰은 Prefill에서 생성된다고 보고 Standard의 물결 시간은 `P(B) + 127 × D(B)`로 계산한다. cap8은 12물결, cap28은 28개씩 3물결과 마지막 12개 물결이다. Batch12의 P와 D는 Batch8과 16 사이 선형 보간값을 사용한다.

| cap | 물결 수 | Standard 예측(s) | Stress 최선(s) | Stress 최악(s) |
|---:|---:|---:|---:|---:|
| 8 | 12 | 10.00 | 14.53 | 28.13 |
| 16 | 6 | 6.50 | 9.83 | 16.50 |
| 28 | 4 | 4.71 | 6.62 | 12.03 |
| 32 | 3 | 3.93 | 5.89 | 9.82 |

![고정 물결 예측](results/presentation/fixed_wave_prediction.png)

cap28의 Standard 예상 처리량은 약 2607 tok/s이며 모델상 baseline 대비 약 112% 증가다. 이는 실제 baseline 대비 개선율이 아니다. 모델은 HTTP 비용, Continuous Batching, 실행 요청 감소 및 KV 길이에 따른 step 시간 변화를 반영하지 않는다. cap28 Stress 최악 예측은 M1의 산술 오류를 정정한 값이며 원래 커밋 `3a215f4`는 보존했다.

## 9. Stress 배치 구성에 따른 차이

긴 요청이 포함된 물결은 256 decode step을 추가한다고 가정한다. 왼쪽은 긴 요청을 모은 가상의 배치, 오른쪽은 실제 요청 순서대로 매 네 번째 요청이 긴 경우의 고정 물결 구성이다. 파란색은 짧은 요청, 주황색은 긴 요청이다. 그림은 요청 수 구성이지 시간 축이 아니다.

![cap8](results/presentation/fixed_waves_8.png)
![cap16](results/presentation/fixed_waves_16.png)
![cap28](results/presentation/fixed_waves_28.png)
![cap32](results/presentation/fixed_waves_32.png)

![fixed_wave_time_8](results/presentation/fixed_wave_time_8.png)
![fixed_wave_time_16](results/presentation/fixed_wave_time_16.png)
![fixed_wave_time_28](results/presentation/fixed_wave_time_28.png)
![fixed_wave_time_32](results/presentation/fixed_wave_time_32.png)

최선·최악은 이 고정 물결 모델의 순서별 예측이며 실제 서버 완료 시간의 상·하한은 아니다.

## 10. M2 baseline 예측과 실측 비교

Seed 11, run_id `baseline_batch_20261215T103942Z`.

| Metric | Standard | Stress |
|---|---:|---:|
| Completed | 96/96 | 96/96 |
| Output tok/s | 1032.65 | 1307.57 |
| Wall time (s) | 11.899 | 14.096 |
| Deadline | Pass | Pass |

![예측과 실측 비교](results/presentation/m2_prediction_comparison.png)

Standard는 예측 10.00초보다 약 19% 느렸고, Stress는 고정 물결 최선 예측 14.53초보다 약 3% 빨랐다. 최악 예측 28.13초보다 약 49.9% 빨랐다. Stress는 출력량이 50% 늘었지만 wall time은 약 18.5% 증가했으므로 전체 출력 처리량은 약 26.6% 증가했다. 이 차이를 Continuous Batching 등의 실제 로그와 함께 검토한다.

## 11. Deadline 설정 과정

Baseline 중 느린 Stress의 wall time에 20% 여유를 적용했다. `14.096354 × 1.2 ≈ 16.916초`를 초 단위로 올림하여 **17초**로 확정했다.

![Deadline](results/presentation/deadline.png)

Standard 여유 약 5.101초, Stress 여유 약 2.904초다. 20%는 M2에서 정한 여유율이며 반복 실험으로 추정한 통계적 값이 아니다. 후보 실행 전 커밋 `364e405`에서 확정했으며 이후 변경하지 않는다. 두 profile 및 모든 확인 seed에 동일하게 적용한다.

## 12. Continuous Batching과 Running limit의 로그 근거

| 관측 항목 | Standard | Stress |
|---|---:|---:|
| Decode running=8 | 38/38 | 51/60 |
| 최대 Queue | 24 | 24 |
| 최대 token usage | 4% | 5% |
| Prefill 로그 수 | 13 | 19 |
| 평균 신규 요청 수 | 7.385 | 5.053 |

Retract와 cache hit은 관측되지 않았다. KV 저장 용량 부족보다 Running limit 완화의 효과를 먼저 검증할 근거가 된다. cap 도달만으로 병목을 확정할 수 없으며 로그 관측 비율은 실제 시간 비율이 아니다.

![Standard Prefill](results/presentation/standard_prefill_composition.png)

![continuous_batching_concept](results/presentation/continuous_batching_concept.png)
![Stress Prefill](results/presentation/stress_prefill_composition.png)

Stress 실제 로그:

```text
[2026-12-15 10:40:59] Prefill batch, #new-seq: 4, #new-token: 2048, #cached-token: 0, token usage: 0.03, #running-req: 3, #queue-req: 0, #pending-token: 0, cuda graph: True, input throughput (token/s): 2784.90
[2026-12-15 10:40:59] Decode batch, #running-req: 7, #token: 4399, token usage: 0.04, cuda graph: True, gen throughput (token/s): 1136.51, #queue-req: 0
```

기존 3개 요청이 실행 중일 때 신규 4개를 Prefill하고 이후 7개를 실행한다. 기존 물결 전체의 완료를 기다리지 않는 동작의 근거다. 이 동작이 예측 차이를 설명할 수 있지만 개선 시간을 별도로 측정하지는 않았다.

## 13. 요청별 평균 시간

![평균 시간 구성](results/presentation/mean_request_time.png)

![request_time_concept](results/presentation/request_time_concept.png)
![mean_vs_wall](results/presentation/mean_vs_wall.png)

| 평균 시간(s) | Standard | Stress |
|---|---:|---:|
| Client 시작 대기 | 3.248348 | 3.373813 |
| TTFT | 2.679286 | 2.879454 |
| 첫 토큰 이후 응답 완료 | 0.897831 | 1.058801 |
| HTTP E2E | 3.577118 | 3.938255 |
| Job finish | 6.825466 | 7.312068 |

TTFT는 HTTP 요청 시작부터 첫 토큰 수신까지이며 서버 대기를 포함한다. 순수 Prefill 시간이 아니다. HTTP E2E는 응답 완료까지, Job finish는 전체 실험 시작부터 개별 요청 완료까지다. 첫 토큰 이후 시간은 E2E−TTFT로 계산한다. 평균 Job finish는 전체 실험의 wall time과 다르며 동시 요청의 시간을 합산해 wall time을 계산할 수 없다.

## 14. Tail Effect

![마지막 다섯 요청 완료](results/presentation/tail_completions.png)

Stress의 직전 완료 요청(idx94, 128토큰)은 13.543140초, 마지막 요청(idx92, 384토큰)은 14.094612초에 완료됐다. 원본 정밀도로 계산한 간격은 0.551471초(전체 wall의 약 3.9%)다. Standard의 마지막 두 요청 간격은 0.000204초다.

```text
[2026-12-15 10:41:00] Decode batch, #running-req: 1, #token: 865, token usage: 0.01, cuda graph: True, gen throughput (token/s): 230.59, #queue-req: 0
```

Queue가 비고 실행 요청이 1개로 감소한 상태가 관측된다. 마지막 완료 간격은 Client 관측값이며 순수 GPU 단독 연산 시간은 아니다.

## 15. Standard 완료 시간 오차 분석

고정 물결 모델의 Prefill 합계는 약 1.005초, Decode 합계는 약 8.995초다. 실제 wall time은 11.899초로 약 1.899초 차이가 난다. 모델의 Prefill 12물결과 달리 실제 신규 요청 구성은 1개, 7개, 이후 8개씩 11회(총 13회)였다.

![Standard Decode 로그](results/presentation/standard_decode_samples.png)
![Stress Decode 로그](results/presentation/stress_decode_samples.png)

Standard의 Decode 로그 12~17번째 샘플에서 처리량이 감소했다. 당시 running=8, queue=24, CUDA Graph=True였고 Prefill 보고 처리율도 같은 시간대에 감소했다.

```text
[2026-12-15 10:40:38] Decode batch, #running-req: 8, #token: 4200, token usage: 0.03, cuda graph: True, gen throughput (token/s): 365.37, #queue-req: 24
```

추가 로그에서 HTTP 200 OK 외에 원인을 특정할 메시지를 발견하지 못했다. 보고 처리율은 순수 커널 처리율과 구분하며, 로그의 초 단위 시각과 샘플 순서만으로 정확한 시간 분해는 불가능하다. 1.899초 전체를 오버헤드라고 단정하지 않는다.

## 기존 Trace 자료

<details>
<summary>누적 완료, Scheduler, 요청 Timeline 그래프 5개</summary>

![Completion](results/trace/cumulative_completion.png)
![Standard Scheduler](results/trace/scheduler_standard.png)
![Stress Scheduler](results/trace/scheduler_stress.png)
![Standard Timeline](results/trace/timeline_standard.png)
![Stress Timeline](results/trace/timeline_stress.png)

</details>

## 분석 재현 및 원본 자료

저장소 루트에서 실행한다.

```bash
python submissions/final/mynozgg-boop/trace_analysis.py
python submissions/final/mynozgg-boop/presentation_analysis.py
```

- [M1 사전 실험 원본](results/prestudy/)
- [M2 baseline CSV](results/m2/baseline_batch_20261215T103942Z/runs.csv)
- [M2 요청별 JSON](results/m2/baseline_batch_20261215T103942Z/raw/)
- [Standard 서버 로그](results/trace/baseline_standard_s11.log)
- [Stress 서버 로그](results/trace/baseline_stress_s11.log)
- [사전 가설 및 Deadline 확정 기록](milestones.md)

S02 그래프는 milestones에 기록된 실측값을 사용하고, M1 및 M2 그래프는 보존된 원본 JSONL, JSON 및 서버 로그를 읽어 생성한다. Trace는 요청 및 Scheduler 로그 분석이며 CUDA 커널 프로파일링 결과가 아니다.

## 16. M3 후보 탐색

목적: 동일 seed11에서 running limit만 변경하여 처리량과 지연의 관계를 탐색한다. CUDA Graph 상한 설정은 32로 유지했으나 실제 capture batch 목록은 running limit에 따라 달라질 수 있다.

| cap | Standard tok/s | Stress tok/s | Standard wall(s) | Stress wall(s) | Stress E2E p95(ms) |
|---:|---:|---:|---:|---:|---:|
|8|1316.43|1292.75|9.334|14.258|6006.18|
|16|2143.93|1958.15|5.732|9.413|4506.42|
|28|2779.43|2688.53|4.421|6.856|3408.23|
|32|3167.71|2906.71|3.879|6.341|3596.71|

![M3 throughput](results/final_analysis/m3_throughput.png)
![M3 wall](results/final_analysis/m3_wall.png)
![M3 TTFT](results/final_analysis/m3_ttft.png)
![M3 E2E](results/final_analysis/m3_e2e.png)

Cap32의 처리량이 가장 높다. Stress에서 cap28→32는 처리량 +8.1%, E2E p95 +5.5%다. cap28은 사전 등록 후보이며 cap32보다 항상 우수하다는 주장은 하지 않는다. M3는 각 조건 1회이므로 차이의 반복성은 미검증이다.

## 17. 예측 검증

![Prediction](results/final_analysis/prediction.png)

Standard M1 대비 M3 오차(실측-예측)/예측은 cap8/16/28/32 순서로 약 -6.7/-11.8/-6.1/-1.3%다. M2에서 관측한 +19%를 일괄 적용한 모델은 오히려 이번 실측과 멀어졌다. 단일 baseline 오차의 일반화는 적절하지 않을 수 있다.

## 18. M4 확인 실험

목적: 새로운 seed22,33,44에서 사전 후보의 개선 방향을 확인한다. profile별 같은 seed를 짝지어 비교한다.

| Profile | Baseline tok/s | Cap28 tok/s | 개선율 | 차이 95% CI |
|---|---:|---:|---:|---|
|Standard|1328.51|2782.64|109.5%|[1442.90,1465.36]|
|Stress|1304.19|2688.55|106.1%|[1371.97,1396.74]|

![M4 trials](results/final_analysis/m4_trials.png)

12회 모두 96/96 완료 및 17초 통과. 다른 입력에서도 개선 방향을 확인했으나 세 seed 및 동일 GPU에 한정된다.

## 19. 동일 Seed 반복 실험 및 통계

M4는 서로 다른 seed에서 개선 방향을 확인하는 실험이다. 동일 Seed 반복 실험은 입력 차이를 통제하고 실행 변동성을 확인하기 위해 별도로 수행했다.

기존 seed11 baseline 추가 5회 계획 대신 강의 6의 동일 workload 3회 반복을 적용했다. seed42, standard/stress, baseline/cap28을 각 3회 측정했다. 실행 순서는 AB, BA, AB이며 서버 재시작 변동도 포함한다. Deadline은 17초로 유지했다.

| 용어 | 의미 |
|---|---|
| CI 반폭 | 95% 신뢰구간의 전체 폭을 2로 나눈 값 |
| CI 반폭 비율 | CI 반폭 / 평균 × 100 (%) |
| TTFT | HTTP 요청 시작부터 첫 토큰 수신까지의 시간 |
| ITL | 토큰 수신 사이의 시간 간격 |
| HTTP E2E | 개별 HTTP 요청 시작부터 응답 완료까지의 시간 |
| Wall time | 전체 96개 요청의 처리 완료까지 걸린 시간 |
| p95 / p99 | 측정값의 95번째 / 99번째 백분위수 |


| Profile | Baseline 평균 ± CI 반폭 | Cap28 평균 ± CI 반폭 | 짝별 차이 95% CI |
|---|---:|---:|---|
|Standard|1327.4 ± 2.6|2780.8 ± 1.6|[1449.29,1457.47]|
|Stress|1285.8 ± 67.5|2688.8 ± 5.0|[1340.07,1465.89]|

![Repeat trials](results/final_analysis/repeat_trials.png)
![Relative CI](results/final_analysis/repeat_ci.png)
![Paired CI](results/final_analysis/paired_ci.png)

공식 repeat_stats.py와 동일한 표본 표준편차 및 t=4.303(n=3)을 사용한다. profile별 분석, 동일 seed 반복은 repeat 번호로 구분한다. Stress baseline 처리량 CI 반폭 비율 5.3%, cap28 0.2%이나 E2E p95는 각각 0.2%, 5.4%다. 모든 지표의 안정성이 개선된 것은 아니다. 세 반복의 t 구간은 독립성 등의 가정에 의존하며 다른 환경까지 보장하지 않는다.

## 20. TTFT와 ITL trade-off

| Profile | TTFT p99 baseline→cap28(ms) | ITL p99 baseline→cap28(ms) |
|---|---|---|
|Standard|2397.39→1217.06|6.07→20.21|
|Stress|3822.82→1207.63|7.88→17.93|

![TTFT p99](results/final_analysis/repeat_ttft99.png)
![ITL p99](results/final_analysis/repeat_itl99.png)

각 실행에서 선형 보간 p99를 계산한 후 세 실행의 평균을 표시했다. ITL은 실행 내 전체 저장된 ITL 샘플을 모아 계산한다. TTFT 감소와 ITL 상위 지연 증가가 동시에 관측된다. M1 step 시간 증가와 방향은 일치하지만 ITL은 순수 GPU step 시간이 아니다.

## 21. Stress baseline 변동

| 반복 | Wall(s) | 마지막 두 요청 간격(s) | running=1 로그 수 |
|---|---:|---:|---:|
|r1|14.162|0.000566|0|
|r2|14.693|0.556875|3|
|r3|14.161|0.000582|0|

![Completion](results/final_analysis/stress_completion.png)
![Running](results/final_analysis/stress_running.png)

r2는 r1보다 wall이 약 0.531초 길고 마지막 완료 간격이 약 0.556초 더 길다. 마지막 요청은 모두 idx92(384토큰)이다. 재현 실험 seed22/33에서도 마지막 완료 간격 0.557/1.109초 및 running=1 로그 3/6개가 관측됐다. tail 구간이 변동과 함께 나타났지만 요청 배치가 달라진 근본 원인이나 정확한 GPU 시간 기여는 확정하지 않는다.

## 22. 출력 불일치

| 실험 | Standard 불일치 | Stress 불일치 |
|---|---:|---:|
|M4|83/288|84/288|
|동일 seed|73/288|76/288|
|Clean|82/288|93/288|

![Output match](results/final_analysis/output_match.png)

전체 후보 비교에서 607건의 불일치가 기록되었으며 해당 비교의 생성 텍스트도 서로 달랐다. M4 stress 짧은 요청 58/216, 긴 요청 26/72 불일치; 동일 seed stress는 66/216, 10/72로 길이에 따른 방향이 일관되지 않는다. 동일한 입력과 출력 토큰 수를 유지했으며 모든 요청이 정상 완료됐다. 일부 요청에서 생성 결과의 차이가 관측됐다. 출력 불일치는 생성된 텍스트가 서로 다르다는 의미이며, 그 자체로 품질 저하를 의미하지는 않는다. 불일치 요청 번호와 생성 텍스트는 [output_mismatches.csv](results/final_analysis/output_mismatches.csv)에 보존했다.

## 23. Clean reproduction

| Profile | Baseline M4→Clean | Cap28 M4→Clean |
|---|---|---|
|Standard|1328.51→1327.59|2782.64→2781.98|
|Stress|1304.19→1271.71|2688.55→2688.08|

![Reproduction](results/final_analysis/reproduction.png)

새 clone에서 run.sh로 재실행했다. cap28 평균 처리량 변화는 standard -0.024%, stress -0.017%다. 동일 GPU와 모델 캐시를 사용했으므로 독립 하드웨어 재현은 아니다.

## 24. 최종 결론 및 한계

M3 이후 44회, 4224개 요청 완료, 44회 deadline 통과. M4 기준 cap28은 baseline 대비 처리량 약 2.06~2.09배이며 TTFT 및 전체 완료 시간을 줄였다. 그러나 ITL 상위 지연 증가와 출력 불일치가 존재한다. cap32는 탐색에서 최고 처리량을 기록했으며 cap28의 전역 최적성은 주장하지 않는다.

이번 프로젝트를 통해 단순히 처리량을 최대화하는 것이 반드시 좋은 최적화를 의미하지는 않는다는 점을 확인했다. 실제 서비스의 목적, 운영 환경 및 사용자 요구사항에 따라 중요하게 고려해야 할 성능 지표가 달라질 수 있으므로, 처리량과 응답 지연 사이에서 적절한 균형점을 찾는 것이 중요하다.

**비용:** 2026-12-21(UTC) 실제 청구액은 $0.869(GPU $0.863, Storage $0.006)이며, 12월 22일 확인 시 청구액은 $0이다. 이전 실험 비용 추정치 약 $0.70을 합산한 누적 추정액은 약 $1.57(예산 $4)이며, 전체 기간의 실제 누적 청구액은 추가 확인이 필요하다.

## 25. 추가 분석 재현

```bash
python submissions/final/mynozgg-boop/collect_final_analysis.py
python submissions/final/mynozgg-boop/final_analysis.py
```

첫 스크립트는 원본 JSON, runs.csv 및 측정 구간 서버 로그를 검증하고 분석용 CSV를 생성한다. 두 번째 스크립트는 CSV에서 통계 및 그래프를 재생성한다. pandas, numpy, matplotlib 필요. GPU 없이 실행 가능하다.

- [M3](results/m3/), [M4](results/m4/), [동일 seed](results/repeat/), [재현](results/reproduction/)
- [통합 데이터 및 통계](results/final_analysis/)
