# SGLang 최적화 최종 프로젝트 - 안민호

## 1. 프로젝트 목적

RTX 4090에서 Qwen3-1.7B의 Batch 처리량(output tokens/s)을 높이는 것이 목표다. 전체 요청 완료 시간(wall_s)은 baseline 실측으로 결정한 Deadline 이내여야 한다. 독립 후보 `mine_cap28`은 baseline의 `max-running-requests=8`을 28로 변경한다. CUDA Graph 상한 32는 유지한다.

**진행 상태:** M1 사전 가설, M2 baseline 검증 완료. M3 후보 탐색 및 M4 확인 실험은 아직 수행하지 않았다. 사전 기록은 [milestones.md](milestones.md)에 보존한다.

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

Stress는 요청 순서상 매 네 번째 요청(idx 0, 4, 8, ...)의 출력 길이를 384로 설정한다. 입력은 같지만 출력량은 50% 증가한다.

![Workload 구성](results/presentation/workload_grid.png)

![총 토큰 비교](results/presentation/workload_tokens.png)

![request_token_lengths](results/presentation/request_token_lengths.png)

## 3. Client concurrency와 Running limit

Client worker 32개는 동시에 HTTP 요청을 보낼 수 있는 최대 수이고, Running limit은 서버에서 동시에 실행할 수 있는 요청 수다. cap8에서 32개 요청이 서버에 도착하고 실행 슬롯이 모두 찼다고 가정하면 Running 8개, 서버 Queue 24개, 아직 Client에서 대기하는 요청 64개로 설명할 수 있다.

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

56토큰을 생성한다고 가정한 계산 예시(새로운 실험이 아님):

| 조건 | Step 수 | Step 시간 | 합계 |
|---|---:|---:|---:|
| Batch 8 | 7 | 5.902ms | 41.314ms |
| Batch 28, 일정 step 가정 | 2 | 5.902ms | 11.804ms |
| Batch 28, 실측 step 적용 | 2 | 7.455ms | 14.910ms |

이 계산은 증가폭의 차이를 수학적으로 설명한다. step 시간이 증가한 물리적 원인을 측정한 것은 아니다.

## 7. 고정 물결 모델의 완료 시간 예측

한 물결이 모두 완료된 후 다음 물결을 시작한다고 가정한다. 첫 토큰은 Prefill에서 생성된다고 보고 Standard의 물결 시간은 `P(B) + 127 × D(B)`로 계산한다. cap8은 12물결, cap28은 28개씩 3물결과 마지막 12개 물결이다. Batch12의 P와 D는 Batch8과 16 사이 선형 보간값을 사용한다.

| cap | 물결 수 | Standard 예측(s) | Stress 최선(s) | Stress 최악(s) |
|---:|---:|---:|---:|---:|
| 8 | 12 | 10.00 | 14.53 | 28.13 |
| 16 | 6 | 6.50 | 9.83 | 16.50 |
| 28 | 4 | 4.71 | 6.62 | 12.03 |
| 32 | 3 | 3.93 | 5.89 | 9.82 |

![고정 물결 예측](results/presentation/fixed_wave_prediction.png)

cap28의 Standard 예상 처리량은 약 2607 tok/s이며 모델상 baseline 대비 약 112% 증가다. 이는 실제 baseline 대비 개선율이 아니다. 모델은 HTTP 비용, Continuous Batching, 실행 요청 감소 및 KV 길이에 따른 step 시간 변화를 반영하지 않는다. cap28 Stress 최악 예측은 M1의 산술 오류를 정정한 값이며 원래 커밋 `3a215f4`는 보존했다.

## 8. Stress 배치 구성에 따른 차이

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

## 9. M2 baseline 예측과 실측 비교

Seed 11, run_id `baseline_batch_20261215T103942Z`.

| Metric | Standard | Stress |
|---|---:|---:|
| Completed | 96/96 | 96/96 |
| Output tok/s | 1032.65 | 1307.57 |
| Wall time (s) | 11.899 | 14.096 |
| Deadline | Pass | Pass |

![예측과 실측 비교](results/presentation/m2_prediction_comparison.png)

Standard는 예측 10.00초보다 약 19% 느렸고, Stress는 고정 물결 최선 예측 14.53초보다 약 3% 빨랐다. 최악 예측 28.13초보다 약 49.9% 빨랐다. Stress는 출력량이 50% 늘었지만 wall time은 약 18.5% 증가했으므로 전체 출력 처리량은 약 26.6% 증가했다. 이 차이를 Continuous Batching 등의 실제 로그와 함께 검토한다.

## 10. Deadline 설정 과정

Baseline 중 느린 Stress의 wall time에 20% 여유를 적용했다. `14.096354 × 1.2 ≈ 16.916초`를 초 단위로 올림하여 **17초**로 확정했다.

![Deadline](results/presentation/deadline.png)

Standard 여유 약 5.101초, Stress 여유 약 2.904초다. 20%는 M2에서 정한 여유율이며 반복 실험으로 추정한 통계적 값이 아니다. 후보 실행 전 커밋 `364e405`에서 확정했으며 이후 변경하지 않는다. 두 profile 및 모든 확인 seed에 동일하게 적용한다.

## 11. Continuous Batching과 Running limit의 로그 근거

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

## 12. 요청별 평균 시간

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

## 13. Tail Effect

![마지막 다섯 요청 완료](results/presentation/tail_completions.png)

Stress의 직전 완료 요청(idx94, 128토큰)은 13.543140초, 마지막 요청(idx92, 384토큰)은 14.094612초에 완료됐다. 원본 정밀도로 계산한 간격은 0.551471초(전체 wall의 약 3.9%)다. Standard의 마지막 두 요청 간격은 0.000204초다.

```text
[2026-12-15 10:41:00] Decode batch, #running-req: 1, #token: 865, token usage: 0.01, cuda graph: True, gen throughput (token/s): 230.59, #queue-req: 0
```

Queue가 비고 실행 요청이 1개로 감소한 상태가 관측된다. 마지막 완료 간격은 Client 관측값이며 순수 GPU 단독 연산 시간은 아니다.

## 14. Standard 완료 시간 오차 분석

고정 물결 모델의 Prefill 합계는 약 1.005초, Decode 합계는 약 8.995초다. 실제 wall time은 11.899초로 약 1.899초 차이가 난다. 모델의 Prefill 12물결과 달리 실제 신규 요청 구성은 1개, 7개, 이후 8개씩 11회(총 13회)였다.

![Standard Decode 로그](results/presentation/standard_decode_samples.png)
![Stress Decode 로그](results/presentation/stress_decode_samples.png)

Standard의 Decode 로그 12~17번째 샘플에서 처리량이 감소했다. 당시 running=8, queue=24, CUDA Graph=True였고 Prefill 보고 처리율도 같은 시간대에 감소했다.

```text
[2026-12-15 10:40:38] Decode batch, #running-req: 8, #token: 4200, token usage: 0.03, cuda graph: True, gen throughput (token/s): 365.37, #queue-req: 24
```

추가 로그에서 HTTP 200 OK 외에 원인을 특정할 메시지를 발견하지 못했다. 보고 처리율은 순수 커널 처리율과 구분하며, 로그의 초 단위 시각과 샘플 순서만으로 정확한 시간 분해는 불가능하다. 1.899초 전체를 오버헤드라고 단정하지 않는다.

## 15. Baseline 반복 실험 계획 (미실행)

M3·M4 필수 실험 이후 예산이 허용하면 동일 환경과 seed11에서 각 profile을 5회 추가 반복하여 기존 결과 포함 6회의 평균, 최소, 최대, 표준편차 및 17초 통과율을 확인할 계획이다. 이는 동일 seed의 반복 변동 검증이며 seed 간 변동 검증과 다르다. 결과와 관계없이 기존 Deadline은 변경하지 않는다.

## 16. Batch 8→16 Prefill 급증 분석

![Prefill 급증](results/presentation/prefill_anomaly.png)

![prefill_input_rate](results/presentation/prefill_input_rate.png)

입력량은 4096→8192토큰으로 2배지만 Prefill은 83.735→256.091ms로 약 3.06배 증가했다. 일정 입력 처리율을 가정한 기대 시간은 167.470ms이며 실측은 약 88.621ms(52.9%) 더 길다. 입력 처리율은 약 48,916→31,989 tok/s로 감소했다. 원인은 현재 데이터만으로 확정할 수 없다. 필수 실험 이후 예산이 남으면 동일 조건에서 Batch 8, 16, 28, 32를 반복해 재현 여부를 확인한다.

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

## 다음 단계

M3에서 seed11 후보 탐색, M4에서 seed22·33·44의 paired baseline/후보 확인 실험을 수행한다. 모든 run_id와 실패 결과를 보존하고, 처리량 개선 및 Deadline 충족 여부를 검증한다. 추가 실험은 필수 실험 완료 후 GPU 예산 범위에서 진행한다.
