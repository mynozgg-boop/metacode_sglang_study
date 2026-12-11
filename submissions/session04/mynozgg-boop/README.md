# Session 04 — Long-Prompt Interference 리포트

- 이름: 안민호
- GitHub ID: mynozgg-boop
- 실험일: 2026-12-09

## 1. 실험 목적

기존 채팅 사용자들이 답변을 받고 있는 상황에서 긴 문서 요약 요청이 들어오면 어떤 영향을 받는지 확인한다.

Chunked Prefill의 크기를 1024로 고정하고 Mixed Chunk의 ON/OFF에 따른 기존 사용자의 응답 공백과 신규 요청의 TTFT를 비교하였다.

## 2. 실험 환경

| 항목 | 설정 |
|---|---|
| GPU | NVIDIA RTX 4090 24GB |
| Model | Qwen/Qwen3-1.7B |
| SGLang | v0.5.23 |
| KV Cache Pool | 149,012 tokens |
| Chunked Prefill Size | 1024 |
| Victim 요청 수 | 16 |
| Victim 입력 길이 | 256 |
| Victim 최대 출력 길이 | 768 |
| Aggressor 입력 길이 | 8000 / 16000 |
| Aggressor 도착 시각 설정 | 0.5초 |
| SLO | victim_worst_gap_ms_max ≤ 100ms |

---

## Part A. 손 계산

### A-1. 메모리 예산 기준 승인 수

사용 가능한 공간은 빈 슬롯과 회수 가능한 캐시를 합한 값이다.

- Free: 20,000 tokens
- Evictable: 5,000 tokens
- 합계: 25,000 tokens

기존 running 요청의 미래 생성량을 계산한다.

```text
요청당 남은 최대 생성량 = 2048 - 500
                       = 1548

기존 요청의 예약량 = 1548 × 0.3 × 20
                  = 9288

신규 요청에 사용 가능한 예산 = 25000 - 9288
                           = 15712
```

신규 요청 하나의 필요 토큰 수는 다음과 같다.

```text
300 + 2048 = 2348

15712 / 2348 = 약 6.69
```

따라서 메모리 예산 기준으로 신규 요청은 **6개**까지 승인할 수 있다.

현재 비어 있는 공간만 보는 것이 아니라 기존 요청이 앞으로 생성할 토큰의 공간도 고려해야 한다는 점을 이해했다.

### A-2. 입력 예산과 청크 예산

```text
rem_input_tokens = 16384

16384 / 300 = 약 54.61
→ 54개 (실제 대기 요청은 50개)

rem_chunk_tokens = 4096

4096 / 300 = 약 13.65
→ 13개
```

| 예산 | 수용 가능 요청 수 |
|---|---:|
| 전체 메모리 예산 | 6 |
| 입력 예산 | 54 (대기 요청 50개) |
| 청크 예산 | 13 |

세 가지 조건 중 전체 메모리 예산이 가장 먼저 부족해지므로 최종 승인 수는 6개이다.

### A-3. ignore_eos=True인 경우

기존 요청들이 EOS를 무시하고 최대 생성량까지 생성하므로 남은 생성량 전체를 예약량으로 계산한다.

```text
(2048 - 500) × 1.0 × 20 = 30960

25000 - 30960 = -5960
```

기존 요청에 필요한 미래 메모리 예산도 부족하므로 신규 요청 승인 수는 **0개**이다.

---

## Part B. 측정

### B-1. 실험 방법

16K는 수업 실습 결과를 사용하고, 8K는 과제 조건에 맞춰 추가 실험하였다.

16K 실험:

```bash
bash session04_scheduler/code/interference_sweep.sh
```

8K 실험:

```bash
RESULT_DIR="$PWD/results/s04_homework" AGGRESSOR_IN=8000 \\
  bash session04_scheduler/code/interference_sweep.sh chunk1024 chunk1024mx
```

두 설정의 차이는 `--enable-mixed-chunk` 옵션이다.

- chunk1024: Mixed OFF
- chunk1024mx: Mixed ON

모든 실험에서 긴 요청이 도착했을 때 기존 사용자 16명 모두 스트리밍 중인 것을 확인했다.

### B-2. 측정 결과

| 입력 길이 | 설정 | Worst Gap Mean (ms) | Worst Gap Max (ms) | ITL p99 (ms) | Aggressor TTFT (ms) |
|---:|---|---:|---:|---:|---:|
| 8000 | chunk1024 | 240.0408 | 240.2082 | 8.4428 | 254.6424 |
| 8000 | chunk1024mx | 42.7988 | 42.8328 | 26.5949 | 300.2623 |
| 16000 | chunk1024 | 569.8100 | 569.8586 | 8.1666 | 589.8569 |
| 16000 | chunk1024mx | 67.5628 | 67.7914 | 48.2564 | 777.8889 |

### B-3. 데이터 처리

16K 실험을 재실행하면서 CSV에 결과가 누적되었고, 타임라인 JSON은 마지막 실행 결과로 덮어쓰기 되었다.

JSON에서 최악 응답 공백을 직접 계산하여 마지막 CSV 결과와 일치하는 것을 확인한 뒤 마지막 실험 데이터를 분석에 사용했다. 최솟값을 기준으로 선택한 것은 아니며, 최초 다운로드한 압축 파일은 로컬에 별도로 보관하였다.

8K와 16K 결과는 제공된 분석 스크립트를 사용하여 SLO 판정 및 그래프를 생성하였다.

```bash
python session04_scheduler/code/analyze_interference.py \\
  submissions/session04/mynozgg-boop/results/s04_homework/s04_interference.csv \\
  submissions/session04/mynozgg-boop/results/s04_interference.csv \\
  --slo-worst-gap-ms 100 \\
  --out submissions/session04/mynozgg-boop/results/s04_homework/s04_slo.csv \\
  --plot submissions/session04/mynozgg-boop/figures/s04_slo.png
```

---

## Part C. 분석

### C-1. SLO 그래프와 설정 선택

![SLO comparison](figures/s04_slo.png)

이번 실험의 1차 SLO는 기존 사용자의 Worst Gap Max가 100ms 이하인 것이다.

| 입력 길이 | 설정 | Worst Gap Max | SLO |
|---:|---|---:|---|
| 8000 | chunk1024 | 240.21ms | FAIL |
| 8000 | chunk1024mx | 42.83ms | PASS |
| 16000 | chunk1024 | 569.86ms | FAIL |
| 16000 | chunk1024mx | 67.79ms | PASS |

8K와 16K 모두 SLO를 만족하는 설정은 chunk1024mx뿐이므로 해당 설정을 선택하였다.

그래프의 아래 패널에서는 Mixed ON의 ITL p99가 오히려 증가했다.

- 8K: 8.44ms → 26.59ms
- 16K: 8.17ms → 48.26ms

처음에는 p99가 낮으면 응답 성능도 좋다고 생각했지만, 드물게 발생하는 긴 응답 공백은 pooled p99만으로 파악하기 어렵다는 것을 알게 되었다.

이번 서비스에서는 기존 사용자 한 명이라도 긴 공백을 겪으면 안 되기 때문에 p99보다 Worst Gap Max를 우선해야 한다고 생각한다.

또한 pooled ITL은 토큰 수로 정규화하지만 Worst Gap은 실제 SSE 도착 간격을 사용한다는 차이가 있다.

### C-2. 타임라인 분석

16K 실험을 대상으로 타임라인을 분석하였다.

![ITL timeline](figures/s04_itl_timeline.png)

긴 요청이 들어오기 전에는 두 설정 모두 응답 간격이 약 6ms 수준으로 유지되었다.

Mixed OFF에서는 긴 요청이 들어온 이후 약 0.5초부터 1.1초 사이에 점이 거의 없는 구간이 나타났다. Mixed ON에서는 응답 간격이 평소보다 증가했지만 점이 계속 나타났다.

JSON에서 최악 응답 공백을 직접 계산한 결과는 다음과 같다.

| 항목 | Mixed OFF | Mixed ON |
|---|---:|---:|
| Aggressor 도착 시각 (s) | 0.507443 | 0.506289 |
| Victim 번호 | 14 | 11 |
| 공백 시작 (s) | 0.536214 | 1.157810 |
| 공백 종료 (s) | 1.106073 | 1.225602 |
| Worst Gap (ms) | 569.8586 | 67.7914 |

Mixed OFF에서는 긴 요청이 시작된 약 28.8ms 이후부터 기존 사용자의 긴 응답 공백이 관측되었다.

Mixed ON에서는 긴 요청 처리 구간에도 기존 사용자에게 응답이 계속 전달된 것으로 보이며 가장 긴 공백도 67.79ms였다.

두 설정 모두 약 1.3초 이후에는 대체로 기존 응답 간격 수준으로 돌아왔다.

이 결과를 보고 Mixed OFF는 Prefill 청크를 연속으로 처리하면서 기존 Decode가 밀리고, Mixed ON은 Prefill과 Decode를 함께 처리하면서 긴 공백을 줄였을 것이라는 가설을 세웠다.

### C-3. 서버 로그 교차 검증

#### Mixed OFF

확인 파일: `logs/s04_lab16k/server_chunk1024.log`

| 로그 위치 | 관찰 내용 |
|---|---|
| 70번 | Decode batch, running-req 16 |
| 71~85번 | Prefill batch, new-token 1024 |
| 86번 | Prefill batch, new-token 640 |
| 87번 | Decode batch 다시 등장 |
| 88번 | Decode throughput 회복 |

총 Prefill 토큰은 다음과 같다.

```text
1024 × 15 + 640 = 16000
```

71~86번 줄에서 Prefill batch가 연속으로 기록되며 pending-token이 감소하여 마지막에 0이 되는 것을 확인했다.

Decode throughput도 긴 요청 전후로 변화하였다.

| 구간 | Decode throughput (token/s) |
|---|---:|
| 긴 요청 직전 (70번) | 2836.36 |
| Prefill 이후 (87번) | 810.89 |
| 회복 구간 (88번) | 2841.17 |

클라이언트 타임라인에서 관측된 긴 응답 공백과 서버 로그의 연속 Prefill 기록이 서로 부합한다.

#### Mixed ON

확인 파일: `logs/s04_lab16k/server_chunk1024mx.log`

| 로그 위치 | 관찰 내용 |
|---|---|
| 68번 | Decode batch, running-req 16 |
| 70~84번 | Prefill batch, new-token 1008 |
| 85번 | Prefill batch, new-token 880 |
| 86번 | Decode batch, running-req 17 |
| 87번 | Decode batch, running-req 16 |

```text
1008 × 15 + 880 = 16000
```

특히 Mixed OFF에서는 new-token이 1024였지만 Mixed ON에서는 1008이었다.

```text
1024 - 1008 = 16
```

기존 사용자 수가 16명이므로 청크 예산 중 일부를 기존 요청의 Decode에 사용하고, 남은 1008토큰을 신규 Prefill에 사용한 것으로 해석했다.

두 설정 모두 긴 입력을 나누어 처리하지만, Mixed ON은 기존 Decode도 함께 처리한다는 점에서 차이가 있다.

#### 관측의 한계

서버 로그는 초 단위로 기록되어 있으며 모든 GPU 실행을 개별적으로 표시하는 것은 아니다.

또한 타임라인은 클라이언트가 받은 SSE chunk의 도착 시각을 기준으로 한다. 따라서 관측된 응답 공백을 개별 Prefill 청크의 실행 시간이라고 단정할 수 없다.

정확한 청크별 실행 시간을 확인하려면 request ID와 extend/forward trace 등의 추가 서버 측 측정 자료가 필요하다.

현재 자료는 Mixed Chunk 동작에 대한 가설을 뒷받침하지만 정확한 GPU 내부 실행 시간까지 증명하지는 않는다.

### C-4. Mixed Chunk의 Trade-off

| 비교 항목 | 8K | 16K |
|---|---:|---:|
| Worst Gap 감소량 | 197.38ms | 502.07ms |
| Worst Gap 감소율 | 82.2% | 88.1% |
| Aggressor TTFT 증가량 | 45.62ms | 188.03ms |
| Aggressor TTFT 증가율 | 17.9% | 31.9% |

입력 길이가 8K에서 16K로 증가했을 때 Mixed OFF의 최악 공백은 240.21ms에서 569.86ms로 증가했다.

반면 Mixed ON에서는 42.83ms에서 67.79ms로 증가했다.

긴 요청을 나누는 것만으로는 기존 사용자들의 응답 공백을 충분히 줄이지 못하고, 나눈 Prefill 작업과 기존 Decode 작업을 어떻게 배치하느냐가 중요하다고 생각한다.

기존 사용자의 전체 응답 시간도 비교하였다.

| 입력 길이 | OFF 평균 E2E (s) | ON 평균 E2E (s) |
|---|---:|---:|
| 8K | 5.0514 | 5.0365 |
| 16K | 5.3886 | 5.4723 |

기존 사용자들의 전체 응답 시간에는 큰 차이가 없었지만 최악 응답 공백은 크게 줄어들었다.

전체 응답을 완료하는 시간뿐만 아니라 응답이 중간에 얼마나 오래 끊기는지도 사용자 경험에 중요하다는 것을 이해했다.

#### 팀장에게 추천하는 설정 (3문장)

긴 문서 요약 기능에는 chunk1024mx 설정을 추천한다. 8K와 16K 모두 기존 사용자의 최악 응답 공백이 각각 42.83ms, 67.79ms로 100ms 이하의 SLO를 만족했기 때문이다. 다만 신규 요청의 TTFT가 각각 17.9%, 31.9% 증가하는 비용이 있으며, 입력 길이나 동시 요청 수가 더 증가하면 SLO를 만족하지 못할 수 있으므로 추가 검증이 필요하다.

---

## Part D. 코드 리딩

선택 과제 안내에 따라 생략하였다.

---

## GPU 사용 기록

| 항목 | 비용 |
|---|---:|
| GPU Cloud | $0.729 |
| Storage | $0.006 |
| 총비용 | $0.735 |
| 예산 | $1.200 |
| 예산 사용률 | 61.25% |
| 잔여 예산 | $0.465 |

최종 빌링 확인일: 2026-12-12

실험 종료 후 서버를 중지하고 runpodctl을 사용하여 결과 파일을 로컬 PC에 다운로드하였다. 압축 파일의 무결성을 확인한 후 Pod를 종료했으며, 그래프 생성과 데이터 분석은 로컬 PC에서 진행하였다.

## 느낀 점

이번 실험을 통해 스케줄러가 단순히 요청을 빠르게 처리하는 역할만 하는 것이 아니라 기존 사용자와 신규 사용자 사이의 작업을 어떻게 배분할지도 결정한다는 것을 이해했다.

긴 요청을 청크로 나누더라도 계속해서 Prefill만 처리한다면 기존 사용자는 기다려야 한다. Mixed Chunk를 적용하면 신규 요청의 처리가 조금 늦어지더라도 기존 사용자들의 긴 응답 공백을 줄일 수 있었다.

앞으로 성능을 비교할 때 평균값이나 p99만 확인하지 않고 실제 타임라인과 최악 응답 공백도 함께 살펴봐야겠다고 생각했다.
