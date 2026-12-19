# 최종 프로젝트 공지 — SGLang 최적화 POC

## 한눈에 보기

**무작위로 배정받은 서비스 workload 하나를 맡아, SGLang 설정을 직접 바꿔 보고 "실제로 무엇을 배포할지"를 근거와 함께 결정하는 프로젝트예요.** 지금까지 과제는 정해진 실험을 재는 것이었다면, 이번에는 질문을 세우고, 후보를 만들고, 실패까지 기록해서 결론을 내려요.

| 항목 | 내용 |
| --- | --- |
| 형태 | 개인 프로젝트. 트랙 3개 중 하나를 사전 배정 (1인 1트랙) |
| 장비 | RTX 4090 (RunPod), Qwen3-1.7B (revision 고정), SGLang 0.5.23 |
| 예산 | 전체 $20 중 **프로젝트 $4** |
| 최종 결과물 | 보고서 README, `milestones.md`, 재현 스크립트 `run.sh`, 자기 후보 설정 JSON, 원본 결과, 그래프 |
| 발표 | 인당 20–25분 (발표 15–18분 + Q&A 5–7분), Dec 23, 2026(수) |
| 최종 PR 마감 | **Dec 22, 2026(화), 발표 시작 24시간 전** (일반 과제의 "다음 회차 24시간 전"과 다름) |
| 배점 | 20점 |

**좋은 프로젝트의 모습:** "제공된 설정 중 제일 좋은 걸 골랐다"가 아니라, "이 workload는 이런 이유로 어렵고, 이런 가설로 이 값을 바꿔 봤고, 이 그래프와 이 로그 줄을 보고 이 설정을 배포하겠다(또는 기존 설정을 유지하겠다)"를 말할 수 있으면 돼요.

**기존 설정 유지도 좋은 결론이에요.** 여러분이 만든 후보가 목표를 못 넘으면, 그 사실을 근거와 함께 보고하면 돼요. 실패를 숨기는 것만 감점이에요.

## 세 트랙

세 트랙은 지금까지 배운 회차와 하나씩 연결돼요. 새로 배우는 게 아니라, 배운 도구를 자기 문제에 적용하는 거예요.

| 트랙 | 서비스 상황 | 답할 질문 | 연결 회차 |
| --- | --- | --- | --- |
| `prefix` | 공유 프롬프트가 많은 상담 서비스 | 같은 부하에서 첫 토큰(TTFT)을 더 빨리 보낼 수 있나? | Session 2 지연 집계, Session 3 prefix cache와 스케줄링 |
| `mixed` | 채팅 중에 긴 문서 요약 요청이 끼어드는 서비스 | 채팅 출력이 오래 멈추지 않으면서 문서 요청의 첫 토큰을 빨리 보낼 수 있나? | Session 4 간섭 실험과 타임라인 |
| `batch` | 출력을 한꺼번에 만드는 배치 작업 | 전체 배치가 마감 안에 끝나면서 초당 더 많은 토큰을 만들 수 있나? | Session 2 continuous batching, Session 5 decode CUDA graph, Session 6 반복 측정 |

### 보내는 부하 (runner가 자동으로 만듦)

모든 트랙은 `standard`(본 실험)와 `stress`(조건 하나를 더 어렵게) 두 가지로 재요. `pilot`은 연결 확인용 작은 버전이에요.

| 트랙 | `standard` | `stress`에서 바뀌는 것 | 모든 조건 공통 |
| --- | --- | --- | --- |
| `prefix` | 요청 96개, 동시성 32. 입력 2,048 token = 공유 prefix 1,536 + 고유 512. 출력 64. prefix 그룹 8개 | prefix 그룹 24개 (같은 KV pool에서 더 많은 prefix가 경쟁) | KV pool 24,576 token으로 제한 |
| `mixed` | 채팅 16개(입력 256, 출력 512)가 스트리밍을 시작한 뒤, 문서 1개(입력 16,000, 출력 8) | 문서 2개를 함께 보냄 | 문서가 도착할 때 채팅 16개 중 **12개 이상(75%)이 스트리밍 중**이어야 유효한 run |
| `batch` | 요청 96개를 한 작업으로, client worker 32개. 입력 512, 출력 128 | 4개 중 1개의 출력을 384로 늘림 | worker를 기다린 시간도 작업 시간에 포함 |

### 판정 방법

| 트랙 | 최적화 목표 (이것으로 순위) | 지켜야 하는 한도 (하나라도 넘으면 그 조건은 실패) | 함께 보고할 것 |
| --- | --- | --- | --- |
| `prefix` | p95 TTFT (`ttft_ms_p95`) ↓ | 모든 요청 완료 | `cache_hit_rate`, `uncached_input_tokens`, output tok/s |
| `mixed` | 문서 평균 TTFT (`document_ttft_ms_mean`) ↓ | 채팅 p99 ITL (`chat_itl_ms_p99`), 채팅 최장 공백 (`chat_gap_ms_max`) | 실제 겹침 수, 타임라인 |
| `batch` | output tok/s (`output_tok_per_s`) ↑ | 전체 배치 완료 시간 (`wall_s`) ≤ 마감 | `job_finish_s_p95`, `http_e2e_ms_p95` |

두 가지를 주의하세요.

- **`prefix`의 `pass`는 "개선했다"는 뜻이 아니에요.** 추가 한도가 없어서 요청만 다 끝나면 항상 `pass`예요. 개선 여부는 baseline 대비 차이와 95% 구간으로 판단해요.
- **`batch`의 마감은 요청 하나의 시간이 아니라 배치 전체 시간(`wall_s`)에 적용해요.** `http_e2e_ms_p95`는 대기 시간을 빼고 재서 마감 판정에 쓰면 안 돼요.

### 기준선과 강사 제공 예시

| 트랙 | `baseline` | 제공 예시 1 | 제공 예시 2 |
| --- | --- | --- | --- |
| `prefix` | FCFS + LRU | `lpm` (LPM + LRU) | `lfu` (FCFS + LFU) |
| `mixed` | chunk 1,024 | `mixed_chunk` (+ mixed chunk) | `decode_interval` (+ prefill-decode interval 1) |
| `batch` | 동시 실행 상한 8 | `cap16` (상한 16) | `cap32` (상한 32) |

모든 트랙에 `--cuda-graph-max-bs-decode 32`가 공통으로 들어가요. **제공 예시는 출발점이지 정답 목록이 아니에요.** 대조군으로 함께 돌려도 되지만, 최종 답이 될 수는 없어요(다음 절 자기 후보 규칙).

참고로 레포의 H100 참고 데이터에서는 `prefix`의 `lpm`이 cache hit와 처리량은 올렸지만 p95 TTFT는 오히려 나빠졌어요. "좋아 보이는 지표"와 "목표 지표"를 구분해야 하는 이유예요(예시: `docs/worked-results/project/capstone_example.md`).

## 트랙 배정

**트랙은 미리 배정해 두었어요. 한 사람이 한 트랙씩 맡아요.** 선호도나 난이도를 보고 정한 게 아니라, 저장소의 배정 도구(`final_projects/allocate.py`)를 공개 seed로 돌린 결과예요. 같은 명령을 돌리면 누구나 같은 결과를 확인할 수 있어요.

```bash
# 배정에 사용한 명령 (seed 2027, ID 순서 그대로)
python3 final_projects/allocate.py --seed 2027 mynozgg-boop cypark7 junghochoi3011
```

| 학생 | GitHub ID | 배정 트랙 | 핵심 질문 | 가장 가까운 지난 회차 |
| --- | --- | --- | --- | --- |
| 최정호 | `junghochoi3011` | `prefix` | 같은 부하에서 p95 TTFT를 줄일 수 있나? | Session 3 prefix cache |
| 박채윤 | `cypark7` | `mixed` | 채팅이 멈추지 않으면서 문서 TTFT를 줄일 수 있나? | Session 4 간섭 실험 |
| 안민호 | `mynozgg-boop` | `batch` | 마감 안에서 output tok/s를 높일 수 있나? | Session 2 batching, Session 5 CUDA graph |

- 배정 seed(2027)와 트랙을 각자 `milestones.md` 맨 위에 적어 두세요.
- 배정은 바꾸지 않아요.
- 트랙이 모두 달라서 같은 트랙끼리 결과를 비교할 수는 없어요. 그래서 발표 Q&A에서는 "한도나 조건이 바뀌면 판단이 어떻게 달라지나"를 주로 물어요.
- 다른 트랙 친구와 도구 사용법은 서로 물어봐도 돼요. 하지만 **가설, 자기 후보, 실행과 해석은 각자 독립적으로** 해야 해요.

## 꼭 지킬 규칙

### 1. 자기 후보를 최소 하나 만들어요

`final_projects/configs.json`을 복사해서, baseline은 그대로 두고 **자기 가설로 만든 후보를 추가**해요. 이름은 예를 들어 `mine`처럼 영문 소문자로 시작해요.

- 제공 예시(`lpm`, `lfu`, `mixed_chunk`, `decode_interval`, `cap16`, `cap32`)를 그대로 최종 답으로 내면 안 돼요. 대조군으로는 돌려도 돼요.
- 다른 학생의 후보나 결과를 자기 후보로 내면 안 돼요.
- 후보마다 "baseline과 무엇이 다른지"를 한 줄로 적을 수 있어야 해요. 한 번에 하나만 바꾸면 원인을 설명하기 쉬워요.
- 후보는 "왜 이 값이 이 workload에 도움이 될까"에서 출발해요. Session 2–5에서 본 로그와 그래프가 가설의 재료예요.

### 2. 허용된 서버 옵션만 써요

이 프로젝트는 **모델·가중치·정밀도·입력은 그대로 두고, 스케줄링과 실행 방식만** 바꿔요. runner가 서버를 켜기 전에 설정을 검사해서, 목록에 없는 옵션이 있으면 실행을 거부해요.

| 분류 | 허용 옵션 |
| --- | --- |
| 스케줄링 | `--schedule-policy`, `--schedule-conservativeness`, `--max-running-requests`, `--max-prefill-tokens`, `--chunked-prefill-size`, `--prefill-decode-interval`, `--enable-mixed-chunk` |
| KV / cache | `--radix-eviction-policy`, `--max-total-tokens`, `--mem-fraction-static`, `--page-size`, `--disable-radix-cache` |
| CUDA graph | `--cuda-graph-bs-decode 1 2 4 …`, `--cuda-graph-max-bs-decode`, `--disable-cuda-graph` |

| 금지 | 이유 |
| --- | --- |
| `--quantization`, `--quantization-param-path`, `--torchao-config`, `--dtype` | 출력 품질이나 모델 계산을 바꿈 |
| `--model`, `--model-path`, `--revision`, `--host`, `--port`, `--log-level` | runner가 고정하는 값 |
| 위 목록에 없는 모든 옵션 | 검토되지 않은 옵션으로 규칙을 우회하지 못하게 |

Session 5에서 배울 양자화(FP8 등)는 출력이 달라지는 방법이라 이 프로젝트의 후보가 될 수 없어요.

### 3. 결과를 보기 전에 미리 적어 둬요 (사전 등록)

후보의 결과를 보기 전에 `milestones.md`에 아래를 적고, 이후에는 바꾸지 않아요.

- 목표 지표와 한도 (본인이 M2에서 고정한 값, 다음 절)
- 자기 후보 이름과 baseline 대비 바꾼 값
- 수치 예측: 목표 지표가 어느 방향으로 얼마나 바뀔지, 그 이유
- 탐색 seed와 본 실험 seed. **둘은 겹치면 안 돼요.** 예: 탐색은 11, 본 실험은 22·33·44

후보가 통과하도록 결과를 본 뒤에 한도나 지표를 바꾸면, 그건 실험이 아니라 결론을 맞추는 것이 돼요.

### 4. 실패한 시도도 지우지 않아요

한도를 넘은 run, 실패한 후보, 버린 아이디어도 보고서의 "시도 기록" 표에 남겨요. 실행 도중 오류가 나서 다시 돌릴 때는 **항상 새 결과 경로**를 쓰고, 실패한 경로도 지우지 마세요.

### 5. 동결 이후에는 숫자를 바꾸지 않아요

M4에서 동결한 뒤에는 후보, 최종 run, 분석, 보고서 수치, 그림을 바꾸는 재실험을 하지 않아요. 그 뒤에는 오탈자와 발표 설명만 다듬어요. 숫자를 바꿔야 할 결함을 찾으면 기존 결과를 덮어쓰지 말고 강사와 상의해요.

### 6. AI 도구 사용

코드나 그래프를 만들고 문장을 다듬는 데 AI를 써도 돼요. 단, 제출한 설정과 수치는 직접 실행해서 확인해야 하고, 발표에서 자기 결과의 그래프 점 하나와 그 근거를 직접 설명할 수 있어야 해요.

## 판정 한도와 정확성 검증

### 한도는 본인이 baseline을 재고 정해요

mixed와 batch의 한도는 강사가 공지하지 않아요. 각자 RTX 4090에서 baseline을 직접 재고, **후보를 한 번도 실행하기 전에** 한도를 정해 고정해요. prefix는 추가 한도가 없어요.

1. **M1:** 한도를 정하는 방식과 근거, baseline 예측값을 `milestones.md`에 적어요.
2. **M2:** standard·stress baseline을 탐색 seed 11로 재요(명령은 아래 "실행 방법" ②). pilot profile은 요청이 작아서 한도 근거로 쓸 수 없어요.
3. **M2:** 실측값과 M1의 근거를 보고 한도 숫자를 정해 `milestones.md`에 적고 **커밋**해요. 후보는 이 커밋 다음부터 실행해요.
4. 같은 값을 `run.sh`와 분석 명령 인자에 그대로 옮겨요. 이후에는 바꾸지 않아요.

| 트랙 | 한도 | 단위 | 분석 명령 인자 |
| --- | --- | --- | --- |
| `prefix` | 없음 (모든 요청 완료만 확인) | — | — |
| `mixed` | 채팅 p99 ITL | ms | `--chat-itl-ms` |
| `mixed` | 채팅 최장 공백 | ms | `--chat-gap-ms` |
| `batch` | 전체 배치 완료 시간 (`wall_s`) | 초 | `--deadline-s` |

자료에 나오는 100 ms, 100 ms, 12초는 **H100에서 정한 예시**예요. 4090은 prefill과 decode가 느려서 그대로 쓰면 모든 조건이 통과하거나 모두 실패할 수 있어요. 출발점으로만 쓰세요.

한도에는 숫자와 함께 근거를 적어요. 근거는 아래 중 하나 이상이면 돼요.

- 사용자 경험 기준 (예: "채팅이 0.1초 넘게 멈추면 끊겨 보인다")
- 측정 전에 계산한 예측과 baseline 실측의 비교
- seed 간 흔들림을 고려한 여유 폭. mixed의 최장 공백은 run마다 값 하나뿐인 최댓값이라 특히 흔들려요.

"baseline이 아슬아슬하게 실패하도록" 값을 맞추는 건 결론을 미리 정하는 것이라 피해요. 강사는 M2 피드백에서 한도가 지나치게 느슨하거나 빡빡하지 않은지 보고, `manifest.json`의 실행 시각과 한도 커밋 시각으로 순서를 확인해요. 커밋 전에 후보를 돌려 봤다면 숨기지 말고 보고서에 적어요.

판정 규칙은 단순해요. **seed 중 하나라도 한도를 넘으면 그 조건은 실패**예요. 평균이 한도 안이어도 마찬가지예요.

### 본 실험 결과를 읽는 법

본 실험은 seed 3개로 baseline과 자기 후보를 각각 재요. 분석 도구는 같은 seed끼리의 차이(후보 − baseline)로 평균과 95% 구간을 내요.

- `prefix`, `mixed`: 차이가 **음수**면 지연이 줄었다는 뜻
- `batch`: 차이가 **양수**면 처리량이 늘었다는 뜻
- 95% 구간이 0을 넓게 걸치면 "차이가 분명하지 않다"고 쓰고 순위를 단정하지 않아요. seed가 3개라 구간이 넓게 나오는 게 정상이에요.

### 정확성: runner가 자동으로 확인하는 것

이 프로젝트의 "출력 품질을 바꾸지 않는다"는 **모델·정밀도·입력을 바꾸지 않고 스케줄링만 바꾼다**는 뜻이에요. runner와 분석 도구가 아래를 검사해요.

| 검사 | 어긋나면 |
| --- | --- |
| 같은 profile·seed에서 입력(workload hash), 요청 수, 요청 번호가 같은가 | **분석 중단** |
| 모든 요청이 완료됐는가 | **분석 중단** |
| 저장한 출력 hash가 저장한 text와 맞는가 (파일 손상 검사) | **분석 중단** |
| 후보의 출력 text가 baseline과 같은가 | 중단하지 않고 **불일치 수를 보고** |

### 출력 text가 달라도 당황하지 마세요

같은 입력과 greedy decoding이라도, batch 구성이나 실행 순서가 바뀌면 GPU 계산 순서가 달라져서 출력 text가 달라질 수 있어요. 레포의 H100 참고 데이터에서도 이랬어요.

- `prefix`: **같은 baseline을 두 번** 돌렸는데도 96개 중 3개가 달랐어요.
- `batch`: `cap16`, `cap32`는 baseline과 288개 중 79–84개(약 28%)가 달랐어요.

그래서 출력이 다르다고 **실험이 망가진 게 아니에요.** 대신 아래 세 값을 run마다, 그리고 요약에서 빠짐없이 보고해요.

- `output_mismatch_count`: baseline과 text가 다른 요청 수
- `output_comparisons`: 비교한 요청 수
- `output_match_percent`: 일치 비율

보고할 때 지킬 것

- 불일치가 나오면 어느 요청(`idx`)이 달랐는지 raw text를 열어 보고 한 줄 적어요.
- 100% 일치여도 "이번 실행에서 같았다"일 뿐이에요. "출력이 항상 같다"고 일반화하지 않아요.
- 분석의 `pass`는 "한도를 통과했다"는 뜻이에요. "출력이 같다"나 "품질이 같다"는 뜻이 아니에요.
- 이 세 값을 빼거나 줄여서 쓰고 성능만 주장하면, 그 후보의 결과는 인정하지 않아요.

## 일정과 milestone

프로젝트는 M1–M5 순서로 진행해요. **M1–M4는 따로 마감이 없고**, 정해진 날짜는 아래 두 개뿐이에요.

- **최종 PR:** Dec 22, 2026(화), 발표 시작 24시간 전
- **최종 발표:** Dec 23, 2026(수), 인당 20–25분

각 milestone을 마칠 때마다 `submissions/final/<github-id>/milestones.md`를 갱신해 PR에 올려요. 이전 내용은 지우지 말고 아래에 이어서 적어요. 마감이 없어도 강사는 올라온 milestone마다 피드백을 줘요.

발표까지 9일이라 여유가 많지 않아요. M1–M2(한도 확정)는 Session 6 전에 끝내고, M3–M4는 Session 6에서 paired 비교와 95% 구간을 배운 뒤 진행하는 흐름을 권해요.

| milestone | 할 일 | `milestones.md`에 남길 것 |
| --- | --- | --- |
| M1. 배정과 설계 | 배정 확인, workload 분석, 가설과 자기 후보 설계 | 배정 seed와 트랙. 요청 수·길이·동시성과 standard/stress의 차이. 예상 병목과 그 근거(지난 과제의 로그·그래프). 목표 지표, 한도를 정하는 방식과 근거, baseline 예측값. 자기 후보가 바꿀 값과 수치 예측. 탐색 seed와 본 실험 seed |
| M2. pilot과 한도 확정 (필수) | 로컬 mock pilot과 RTX 4090 baseline pilot을 **둘 다** 실행. 이어서 standard·stress baseline(seed 11)을 재고 **한도를 확정해 커밋** | 세 결과 경로. `manifest.json`, `runs.csv`, raw 요청의 text·hash가 있는지. 요청 수. baseline 실측과 M1 예측의 비교. 확정한 한도와 근거. 설치·실행에서 생긴 문제와 해결 |
| M3. 후보 비교 | 탐색 seed로 baseline, 필요한 제공 대조군, **자기 후보**를 짧게 비교 | 비교표. custom config의 baseline 대비 차이. 성공·실패한 시도. 본 실험에 가져갈 후보와 이유. 바꾸지 않은 사전 한도 |
| M4. 최종 실험과 **동결** | 본 실험 seed 3개 × standard·stress paired 실행, 분석, 보고서, 그림, **깨끗한 clone에서 재현 확인** | 최종 후보, `run.sh`, 원본 결과, `summary.csv`·`summary.png`, README, 재현한 새 결과 경로. **이후 수치 변경 금지** |
| M5. 발표 | 제출본으로 20–25분 리허설 최소 1회, 최종 PR | 리허설에서 찾은 표현 수정만 반영. 발표 자료와 예상 질문 답변 |

**최종 PR 마감은 발표 시작 24시간 전이에요.** PR 제목은 `[FINAL] <이름> 최종 프로젝트`로 해 주세요. 일반 과제의 "다음 회차 24시간 전" 규칙과 헷갈리지 마세요. PR은 M1때부터 미리 열어 두고 같은 브랜치에 계속 올리면 편해요.

프로젝트는 일반 과제(Session 5–6)와 같은 기간에 병행돼요. 과제를 하면서 GPU를 켠 날, 프로젝트 pilot도 같이 돌리면 준비 시간과 비용을 아낄 수 있어요.

## 실행 방법

아래 명령은 모두 저장소 루트에서 실행해요. `<track>`은 본인 트랙(`prefix`, `mixed`, `batch`)으로 바꿔요. 자세한 설명은 `final_projects/README.md`에 있어요. runner가 서버 기동, 부하 생성, 결과 저장, 서버 종료를 모두 처리해요.

**공통 규칙:** `--out`은 항상 **아직 없는 새 경로**여야 해요. 같은 경로를 다시 쓰면 runner가 거부해요.

### ① M2: 로컬 mock pilot (GPU 불필요)

내 컴퓨터에서 도구가 돌아가는지만 확인해요. 두 터미널을 쓰세요.

```bash
# 터미널 1: 가짜 서버
python3 -m pip install requests matplotlib
python3 common/mock_server.py --port 30000

# 터미널 2
python3 final_projects/run.py <track> --profiles pilot \
  --mock-url http://127.0.0.1:30000 --out results/final/mock-<track>
python3 final_projects/analyze.py results/final/mock-<track>
```

끝에 `smoke-only`와 `output_match_percent=100.000`이 찍히면 정상이에요. mock 결과는 GPU 결과와 다른 폴더에 두세요.

### ② M2: RTX 4090 baseline pilot과 한도용 baseline

```bash
bash common/setup_pod.sh
python3 final_projects/run.py <track> --profiles pilot --out results/final/<track>-pilot

# 한도를 정할 baseline (mixed·batch 필수, prefix는 예측 확인용)
python3 final_projects/run.py <track> --configs baseline --profiles standard,stress \
  --seeds 11 --out results/final/<track>-baseline
```

`manifest.json`의 GPU가 RTX 4090인지, SGLang이 0.5.23인지 확인해요. 버전이 다르면 runner가 실행을 거부해요.

두 번째 명령은 서버를 한 번 띄워 baseline만 standard와 stress로 재요. `runs.csv`에서 mixed는 `chat_itl_ms_p99`·`chat_gap_ms_max`, batch는 `wall_s`를 확인하고 M1의 예측과 비교해요. 한도를 `milestones.md`에 적고 커밋한 다음에 ③으로 넘어가요.

### ③ M3: 자기 후보 추가와 탐색

```bash
mkdir -p results/final
cp final_projects/configs.json results/final/my_configs.json
# my_configs.json의 <track>.configs에 "mine": [...]을 추가

python3 final_projects/run.py <track> --config-file results/final/my_configs.json \
  --configs baseline,mine --profiles standard --seeds 11 --out results/final/<track>-screen
```

제공 예시를 대조군으로 같이 보려면 `--configs baseline,<예시>,mine`처럼 추가해요. 탐색 seed(예: 11)는 본 실험에서 다시 쓰지 않아요.

### ④ M4: 본 실험 (paired 3회 + stress)

```bash
python3 final_projects/run.py <track> --config-file results/final/my_configs.json \
  --configs baseline,mine --profiles standard,stress \
  --seeds 22,33,44 --order paired --out results/final/<track>-confirm
```

`--order paired`는 seed마다 baseline과 후보의 실행 순서를 번갈아 바꿔서, 서버를 먼저 켜는 쪽이 유리해지는 것을 줄여요. 측정마다 워밍업과 cache 비우기도 runner가 해요.

### ⑤ Pod를 끄고 로컬에서 분석

GPU 실험이 끝나면 결과를 다운로드하고 **Terminate**해요. 분석은 GPU 없이 내 컴퓨터에서 해요.

```bash
# 한도는 M2에서 milestones.md에 고정한 본인 값으로 교체 (prefix는 생략해도 됨)
python3 final_projects/analyze.py results/final/<track>-confirm \
  --chat-itl-ms 【내 한도】 --chat-gap-ms 【내 한도】 --deadline-s 【내 한도】 \
  --csv results/final/<track>-confirm/summary.csv \
  --plot results/final/<track>-confirm/summary.png

# 특정 run의 서버 로그만 잘라서 근거 찾기
python3 final_projects/extract_log.py results/final/<track>-confirm mine standard 22 \
  > results/final/mine-standard-s22.log
python3 common/logparse.py results/final/mine-standard-s22.log
```

트랙별로 로그에서 볼 것이 달라요. `prefix`는 `#cached-token`과 `#new-token`, `mixed`는 문서 도착 전후의 prefill·decode 순서, `batch`는 `#running-req`과 `#queue-req`를 봐요.

`mixed`는 같은 seed의 두 조건 타임라인도 그려요.

```bash
mkdir -p figures/final
python3 session04_scheduler/code/plot_timeline.py \
  results/final/mixed-confirm/raw/{baseline,mine}_standard_s22.timeline.json \
  --gap-label "SSE chunk gap (ms)" --out figures/final/mixed-timeline.png
```

### ⑥ 제출용 한 명령 `run.sh`

`final_projects/submission_run.sh`를 `submissions/final/<github-id>/run.sh`로 복사하고, 맨 위의 `track`, `candidate`, `seeds`, 한도 값을 본인 것으로 고정해요. 이 한 줄로 본 실험과 분석이 다시 나와야 해요.

```bash
bash submissions/final/<github-id>/run.sh \
  submissions/final/<github-id>/results/confirm \
  submissions/final/<github-id>/my_configs.json
```

M4에서는 저장소를 **새로 clone한 폴더**에서 이 명령을 새 결과 경로로 한 번 더 돌려, 빠진 파일이나 명령이 없는지 확인해요.

## 최종 제출물, 발표, 채점

### 제출 폴더

```text
submissions/final/<github-id>/
├── README.md          # 보고서 (final_projects/submission_template.md 복사)
├── milestones.md      # M1–M5 기록과 배정 seed
├── run.sh             # baseline + 자기 후보 실행부터 분석까지 한 명령
├── my_configs.json    # 자기 후보가 들어 있는 설정
├── results/           # manifest.json, runs.csv, raw JSON(text·output_sha256),
│                      # summary.csv, 로그 발췌, clean reproduction 결과
└── figures/           # summary.png 포함 핵심 그래프, stress 비교
```

큰 trace 파일은 PR에 올리지 말고, 재현 명령과 요약만 남겨요.

### 보고서(README)에 들어갈 것

템플릿의 10개 절을 따라가면 돼요. 특히 아래 네 가지가 빠지기 쉬워요.

- **시도 기록 표:** baseline, 제공 대조군, 자기 후보, **실패한 시도**를 모두 한 표에
- **정확성 표:** profile·seed별 입력 hash 일치, 출력 hash 무결성, 불일치 수와 비율
- **근거:** 그래프의 점 하나와 실패한 시도의 점 하나를 골라, 같은 run의 CSV 행과 로그 줄로 설명
- **GPU 기록:** Pod 종류, 시간당 단가, 사용 시간, 실제 청구액, 실패로 쓴 시간

### 발표 (인당 20–25분: 발표 15–18분 + Q&A 5–7분)

발표에는 다음을 넣어요. 시간이 넉넉하니 결론만 말하지 말고, 그래프·로그·timeline을 화면에 띄워 근거를 직접 짚어 주세요. 괄호 안 시간은 참고용이에요.

1. 이 workload가 왜 어려운가 (2–3분)
2. M1 예측과 M2 baseline 실측의 비교, 한도를 정한 근거 (2–3분)
3. 자기 가설과 예측 (1–2분)
4. 실패한 시도를 포함한 시도표 (2–3분)
5. 정확성: 입력 일치, 출력 불일치 수, 직접 열어 본 요청 (1분)
6. 결과와 근거: 그래프의 어느 점을 보고 결정했는지, 로그나 timeline의 어느 줄이 뒷받침하는지 (4–5분)
7. **실제로 어떤 설정을 배포할지**와 한계 (1–2분)

Q&A에서는 이런 질문이 나와요. 미리 답을 준비하세요.

- "한도를 더 엄격하게 바꾸면, 지금 데이터로 어느 설정이 남나요?"
- "stress에서도 같은 결론인가요?"
- "출력이 다른 요청은 어떻게 처리했나요?"
- "실패한 후보를 왜 채택하지 않았나요?"
- "M1 예측이 가장 크게 틀린 곳은 어디고, 왜 틀렸나요?"

### 채점 (20점)

| 항목 | 점수 | 보는 것 |
| --- | --: | --- |
| Workload 분석과 독립 가설 | 3 | 병목 가설, 방향과 수치 예측, 자기 후보와 사전 기준이 분명한가 |
| 실험 설계와 정확성 | 4 | 조건 통제, 허용 옵션, raw text·hash 무결성, 불일치 보고, 반복, 고정한 성공 기준 |
| 재현성 | 3 | `run.sh`, custom config, manifest, 원시 자료, 실패 실행 구분, clean reproduction |
| 결과와 근거 | 6 | 실패한 시도까지 포함해 목표를 적용하고 CSV·로그로 설명했는가 |
| 한계와 stress 분석 | 2 | 조건 하나가 바뀌었을 때 판단과 근거가 어떻게 달라졌는가 |
| GPU 사용 기록 | 2 | 파일 보관, 사용 시간·실제 비용, 예산 안 실행 |

**결과가 좋은지보다 설계와 근거가 맞는지를 봐요.** "baseline 유지"나 "조건부 추천" 결론도 같은 기준으로 평가해요. 레포의 H100 예시(`docs/worked-results/project/capstone_example.md`)도 "LPM은 cache hit를 올렸지만 TTFT가 나빠져 baseline 유지"를 모범 사례로 보여줘요.

## 예산과 자주 묻는 질문

### 예산: 프로젝트 $4

계획 단가 시간당 $0.60 기준으로 **약 6.7시간**이에요. 실제 단가는 Deploy 화면에서 확인해요. `사용 가능한 분 = 60 × 쓸 금액 ÷ 시간당 단가`예요.

| 단계 | 서버 기동 횟수 | 비고 |
| --- | --: | --- |
| M2 baseline pilot + 한도용 baseline | 2 | 설치·모델 다운로드가 시간의 대부분. 같은 Pod에서 이어서 실행 |
| M3 탐색 (예: baseline + 대조군 1 + 자기 후보 2) | 4 | 후보를 많이 넣을수록 늘어남 |
| M4 본 실험 (2개 설정 × seed 3, paired) | 6 | 한 번에 standard와 stress를 함께 잠 |
| M4 clean reproduction | 6 | 같은 명령을 새 clone에서 한 번 더 |

- 긴 실행 전에는 항상 짧은 실행으로 오류부터 찾아요. mock pilot이 그런 용도예요.
- 분석과 그래프는 **Pod를 Terminate한 뒤 내 컴퓨터에서** 해요.
- Session 5–6 과제로 GPU를 켠 날 프로젝트 pilot도 같이 돌리면 설치 시간을 아낄 수 있어요.
- 예산이 부족하면 측정을 맘대로 생략하지 말고 강사에게 말해 주세요. 줄일 수 있는 실행을 함께 정해요. 레포의 H100 데이터는 참고 자료라서 자기 4090 측정을 대신할 수 없고, 특히 한도용 baseline은 직접 재야 해요.

### 자주 묻는 질문

**Q. 제공 예시(예: `mixed_chunk`)가 제일 좋으면요?**\
대조군 결과로 보고하면 돼요. 단, `run.sh`의 최종 후보는 자기 후보여야 해요. 자기 후보가 제공 예시나 baseline을 못 이겼다면, 그 비교와 이유를 그대로 쓰면 돼요.

**Q. 내 후보가 baseline보다 나빠요. 실패인가요?**\
아니에요. "이 가설은 이런 근거로 틀렸고, 그래서 baseline을 유지한다"는 완성된 결론이에요. 채점은 결과의 좋고 나쁨이 아니라 설계와 근거를 봐요.

**Q. baseline과 후보의 출력 text가 달라요.** 정상일 수 있어요(위 "정확성" 절). 불일치 수를 보고하고, 달라진 요청 몇 개의 raw text를 열어 본 내용을 한 줄 적어요.

**Q. 실행 중 오류로 멈췄어요.** `logs/`와 `raw/`에서 원인을 찾고 **새 결과 경로**로 다시 돌려요. 실패한 실행 폴더에 `runs.csv`가 없는 것은 정상이에요. 실패 기록은 지우지 말고 보고서에 남겨요.

**Q. `mixed`에서 "실제 스트리밍 겹침 n/16" 오류가 났어요.** 문서가 도착했을 때 스트리밍 중인 채팅이 12개보다 적었다는 뜻이에요. 간섭 조건이 성립하지 않아 그 run은 비교에 쓸 수 없어요. 새 경로로 다시 돌리고, 반복되면 강사에게 알려 주세요.

**Q. 결과를 보니 한도가 너무 빡빡한 것 같아요. 바꿔도 되나요?**\
안 돼요. 대신 보고서의 "한계와 stress 분석"에 "한도가 X였다면 어떤 설정이 남았을지"를 기존 데이터로 분석해 적으면 좋아요. 발표 Q&A에서도 나오는 질문이에요.

**Q. 탐색에 쓴 seed를 본 실험에 또 쓰면 안 되나요?**\
쓰지 않는 게 원칙이에요. 후보를 고를 때 본 데이터로 다시 확인하면 "독립 확인"이 아니게 돼요. 이미 겹쳤다면 숨기지 말고 보고서에 적어요.

**Q. RTX 4090을 못 구했어요.** 다른 GPU도 runner는 돌아가지만, 절대 수치가 달라져 4090 기준의 예측과 예산이 맞지 않게 돼요. 착수 전에 강사와 상의하고, README 첫 줄에 GPU를 밝혀요.

**Q. 다른 트랙 친구와 이야기해도 되나요?**\
도구 사용법과 오류 해결은 함께 해도 돼요. 가설, 자기 후보, 해석은 각자 독립적으로 해요.

## 이번 주에 할 일

- [ ] 본인 트랙과 배정 seed를 확인한다
- [ ] `submissions/final/<github-id>/milestones.md`를 만들고 맨 위에 트랙과 seed를 적는다
- [ ] `final_projects/README.md`, 본인 트랙 예시(`final_projects/examples/<track>.md`), capstone 예시를 읽는다
- [ ] workload를 분석한다: 요청 수·길이·동시성, standard와 stress의 차이, 예상 병목
- [ ] 지난 과제(Session 2–4)의 자기 로그·그래프에서 가설의 근거를 찾는다
- [ ] 자기 후보를 설계한다: 바꿀 옵션과 값(허용 목록 안에서), 기대하는 변화의 방향과 크기
- [ ] 한도를 정하는 방식과 근거, baseline 예측값, 탐색 seed와 본 실험 seed를 `milestones.md`에 적는다. 한도 숫자는 M2에서 baseline을 잰 뒤 고정한다
- [ ] (권장) 로컬 mock pilot을 미리 돌려 도구가 돌아가는지 확인한다
- [ ] `[FINAL] <이름> 최종 프로젝트` 제목으로 PR을 열고 M1 내용을 올린다

궁금한 점은 수업 시간이나 과제 PR 댓글로 물어봐 주세요. 도구가 이상하게 동작하면 추측으로 우회하지 말고, 명령과 오류 출력을 그대로 공유해 주세요.
