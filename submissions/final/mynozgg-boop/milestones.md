# 최종 프로젝트 Milestones - 안민호

## M1 - 사전 가설 (2026-12-15)

- 배정 seed: 2027
- 트랙: batch
- GitHub ID: mynozgg-boop
- GPU: RTX 4090
- SGLang: 0.5.23
- commit: 380edae

### Workload

- 요청 96개, worker 32개
- 입력 512 token
- Standard: 출력 128 token
- Stress: 72개 출력 128, 24개 출력 384
- 총 입력: 49152 token
- Standard 총 출력: 12288 token
- Stress 총 출력: 18432 token

### 독립 가설

- 동시 실행 요청이 많을수록 처리량이 증가할 것으로 예상한다.
- 모델 가중치 공유 효과를 기대한다.
- KV Cache 읽기량 증가로 처리량 증가폭은 줄어들 수 있다.
- 자기 후보는 mine_cap28로 결정했다.
- baseline의 running limit 8을 28로 변경한다.
- CUDA Graph 상한 32는 유지한다.
- worker가 32개이므로 cap33 이상은 우선 제외한다.
- CUDA Graph 최적화는 본 실험 이후 검토한다.

### KV Cache 용량

- S04 KV pool: 149012 token
- 이번 one_batch KV pool: 121369 token
- Standard 최대: 32 * (512 + 128) = 20480 token
- 긴 요청 32개 가정: 32 * 896 = 28672 token
- Pool 대비 최대 예상 비율: 약 23.6%

저장 공간 부족 가능성은 낮다고 예상한다.
다만 메모리 대역폭 병목 가능성은 남아 있다.

### S02 실측 근거

- concurrency 8: 1346.03 output tok/s
- concurrency 32: 3420.08 output tok/s
- 동시성 4배 증가, 처리량 2.54배 증가
- 입력 2000 token, TTFT 58.32ms
- TTFT 기반 입력 처리율 약 34294 tok/s
- 순수 prefill 속도가 아니므로 참고값으로 사용

### one_batch 실측

run_id: base_20261215T095949Z

입력 512, 출력 64, CUDA Graph ON

| Batch | Prefill ms | Decode ms | Decode tok/s |
|---:|---:|---:|---:|
| 8 | 83.73 | 5.902 | 1355.5 |
| 16 | 256.09 | 6.514 | 2456.4 |
| 28 | 304.92 | 7.455 | 3755.7 |
| 32 | 335.51 | 7.671 | 4171.8 |

Batch 8 대비 28의 step 시간은 26.3% 증가했다.
Decode 처리량은 2.77배 증가했다.
처음 예상했던 3.5배보다는 낮았다.

### 수치 예측

고정 물결 모델을 사용한다.
물결 시간 = prefill + 127 * decode step 시간
cap28의 마지막 batch12는 선형 보간한다.

| Config | 물결 수 | Standard wall_s |
|---|---:|---:|
| baseline | 12 | 10.00초 |
| cap16 | 6 | 6.50초 |
| mine_cap28 | 4 | 4.71초 |
| cap32 | 3 | 3.93초 |

cap28의 예상 처리량은 약 2607 tok/s이다.
baseline 대비 약 112% 증가를 예상한다.

### Stress 예측

긴 요청을 포함한 물결은 decode 256 step을 추가한다.

| Config | 최선(초) | 최악(초) |
|---|---:|---:|
| baseline | 14.53 | 28.13 |
| cap16 | 9.83 | 16.50 |
| mine_cap28 | 6.62 | 12.03 |
| cap32 | 5.89 | 9.82 |

고정 물결 모델의 순서별 예측이다.
Continuous Batching, HTTP 비용, KV 증가에 따른
step 시간 변화는 반영하지 않았다.

### 실험 계획

- 목표: output_tok_per_s 최대화
- 제약: wall_s deadline
- 탐색 seed: 11
- 확인 seed: 22,33,44
- 실행 순서: paired
- Deadline은 M2 baseline 실측 후 확정한다.
- 후보 실행 전에 deadline을 커밋한다.
- GPU 예산: $4
- 시간당 단가: $0.90
- 모든 run_id, 실패 결과, 반복 결과를 보존한다.

### AI 활용

AI: 개념 설명, 계산, 명령어 및 문서 초안.
본인: 가설 수립, cap28 선택, 실험 실행 및 확인.

## M2 - Baseline 검증


### M1 산술 오류 정정
- 기존 cap28 Stress 최악 예측: 11.71초
- 정정값: 12.03초
- 사유: 마지막 batch12의 추가 decode 시간 계산 오류.
- 기존 M1 커밋 3a215f4는 보존한다.
- 후보 실험은 아직 실행하지 않았다.

### M2 Baseline 실측
- GPU: RTX 4090
- Seed: 11
- run_id: baseline_batch_20261215T103942Z
- Standard: 96/96, 11.899초, 1032.65 tok/s
- Stress: 96/96, 14.096초, 1307.57 tok/s
- Standard는 M1 예측보다 약 19% 느렸다.
- Stress는 고정 물결 모델의 최선 예측보다 약 3% 빨랐다.

### Deadline 확정
- wall_s 한도: 17초
- max(11.899, 14.096) * 1.2 = 16.916초
- 초 단위 올림으로 17초를 설정한다.
- 20%는 반복 측정 변동을 고려한 여유율이다.
- seed 1개 실측이므로 통계적 근거는 제한적이다.
- Standard와 Stress 모두 동일 한도를 적용한다.
- 어느 seed라도 초과하면 해당 조건은 실패다.
- 후보 실행 전 확정하며 이후 변경하지 않는다.
- M1에는 실측 기반 결정 방식을 기록했으며,
  구체적인 20% 여유율은 M2에서 결정했다.
- 현재까지 후보 실험은 실행하지 않았다.

### M2 Trace 분석

#### Running limit
- Standard: Decode 로그 38/38회에서 running=8.
- Stress: Decode 로그 51/60회에서 running=8.
- 두 profile 모두 최대 queue=24.
- KV Cache 최대 사용률은 각각 4%, 5%.
- Retract 및 cache hit은 모두 0.
- KV 용량보다 running limit이 주요 제약일 가능성이 높다.
- 로그 관측 비율은 실제 시간 비율과 구분한다.

#### Continuous Batching
- Prefill 횟수: Standard 13회, Stress 19회.
- 평균 prefill 요청 수: 7.385개, 5.053개.
- Stress에서 running=3인 상태로 신규 4개를 prefill했다.
- 기존 요청 완료를 기다리지 않고 빈 슬롯을 채운다.
- 고정 물결 모델과 실측의 차이를 설명할 수 있는 근거다.

#### Tail Effect
- Stress의 마지막 완료 요청은 idx=92, 출력 384토큰이다.
- 직전 완료 시각: 13.543초.
- 마지막 완료 시각: 14.095초.
- 마지막 단독 요청 구간: 약 0.552초.
- 전체 wall_s의 약 3.9%에 해당한다.
- 서버 로그에서도 running=1, queue=0을 확인했다.
- 마지막 구간 decode 처리량은 약 230.59 tok/s였다.

#### 요청별 평균 시간 (초)
| Metric | Standard | Stress |
|---|---:|---:|
| Client start wait | 3.248 | 3.374 |
| TTFT | 2.679 | 2.879 |
| HTTP E2E | 3.577 | 3.938 |
| Job finish | 6.825 | 7.312 |

TTFT는 서버 대기를 포함하므로 순수 prefill 시간이 아니다.
Job finish는 클라이언트 대기까지 포함한다.

## M3 - 탐색 실험 전 추가 가설 (2026-12-21)

강사 피드백을 반영하여 수치 예측과 trade-off 분석을 추가한다.
M2 baseline 결과는 이미 확인했으며 M3 후보 결과는 아직 보지 않았다.
기존 M1 가설과 deadline 17초는 변경하지 않는다.

### Standard 수치 예측

| Config | M1 wall_s | 예상 output tok/s | M2 기반 보정 wall_s |
|---|---:|---:|---:|
| baseline | 10.00 | 1229 | 11.90 |
| cap16 | 6.50 | 1890 | 7.73 |
| mine_cap28 | 4.71 | 2607 | 5.60 |
| cap32 | 3.93 | 3127 | 4.68 |

M2 baseline 실측 11.899초는 M1 예측보다 약 19% 길었다.
이 비율을 다른 후보에도 적용한 보정 예측을 추가한다.
동일한 보정률이 적용된다는 보장은 없으며 검증 대상이다.

mine_cap28의 보정 예상 처리량은 약 2193 tok/s이다.
M2 baseline 실측 대비 약 112% 증가를 예상한다.

기존 예측과 보정 예측 모두 실제 측정값과 비교한다.
예측 오차율 = (실측 - 예측) / 예측 * 100

### Trade-off 가설

- M1에서 batch8 대비 batch28의 decode step 시간은
  5.902ms에서 7.455ms로 26.3% 증가했다.
- 반면 전체 decode 처리량은 1355.5에서 3755.7 tok/s로
  약 2.77배가 되었다.
- 서버 running limit 증가에서도 전체 처리량 개선과
  개별 토큰 생성 지연 증가가 함께 나타날 수 있다고 예상한다.
- Standard 최대 KV 저장 필요량의 단순 계산값은
  cap8에서 5120 tokens, cap28에서 17920 tokens이다.
- 이는 3.5배 증가이며 실제 KV 사용량 측정값은 아니다.
- KV 읽기량 증가와 메모리 대역폭 부담으로 인해
  running limit 증가율만큼 처리량이 늘지 않을 것으로 예상한다.
- cap28에서 cap32로 증가할 때 추가 처리량 이득과
  개별 요청 지연 및 KV 사용량 변화를 비교한다.
- Stress에서는 긴 요청으로 인한 tail effect를 확인한다.
- 출력 불일치는 numerical divergence로 별도 조사한다.

### 검증 방법

- 탐색 seed: 11
- 설정: baseline, cap16, mine_cap28, cap32
- Profile: standard, stress
- 실행 순서: grouped
- 총 8회 측정
- Deadline: 17초 유지
- wall_s, output_tok_per_s, TTFT, HTTP E2E,
  job_finish_s_p95, KV 사용량, running/queue,
  CUDA Graph 적용 여부를 비교한다.
- 예측과 실측의 차이를 계산하고 로그로 원인을 조사한다.
- 측정하지 않은 원인은 확정하지 않는다.
