# Session 03 — KV Cache & Radix Cache

- GitHub ID: mynozgg-boop
- 실험일: 2026-12-07
- 분석일: 2026-12-08

## 1. 실험 환경

| 항목 | 설정 |
|---|---|
| GPU | NVIDIA GeForce RTX 4090 |
| VRAM | 24,564 MiB |
| Driver | 595.112.07 |
| SGLang | 0.5.23 |
| PyTorch | 2.14.1+cu130 |
| CUDA (PyTorch) | 13.0 |
| Model | Qwen/Qwen3-1.7B |
| KV Cache dtype | BF16 |
| KV Pool | 121,149 tokens |
| Chunked Prefill Size | 4096 |
| GPU 비용 | $0.661 |
| Storage 비용 | $0.005 |
| 총 청구 비용 | $0.666 |
| 과제 예산 | $1.20 |

12월 7일(UTC) RunPod 일별 청구 내역 기준 총 $0.666으로, 해당 일자에 다른 사용이 없다는 전제에서 과제 예산의 55.5%를 사용했다. Part C1만의 비용은 일별 청구 내역에서 따로 확인하지 못했다.

서버 시작 로그에서 K Cache와 V Cache가 각각 6.47GB 할당된 것을 확인했다. 로그의 GB를 GiB 기준으로 해석하면 토큰당 KV Cache 크기는 `(6.47 × 2 × 1024²) / 121149 ≈ 112 KiB`이다.

## Part A. Radix Tree 손 추적

강사님 안내에 따라 필수 제출 대상에서는 제외되었지만, 이미 진행한 학습 내용을 남겼다. KV Pool capacity는 16으로 설정했다.

### A-1. 손 추적 결과

| Request | Cached | New | Split | Eviction 예상 |
|---|---:|---:|---|---|
| SYSTEMHELLO | 0 | 11 | 없음 | 없음 |
| SYSTEMBYE | 6 | 3 | SYSTEMHELLO | 없음 |
| SYSTEMHELP | 9 | 1 | HELLO | 없음 |
| CHAT | 0 | 4 | 없음 | LO, BYE |
| SYSTEMBYEBYE | 6 | 6 | 없음 | P, HEL |

손 추적에서 예상한 트리 (괄호는 슬롯 수):

```text
1. ROOT → SYSTEMHELLO(11)
2. ROOT → SYSTEM(6) → {HELLO(5), BYE(3)}
3. ROOT → SYSTEM(6) → {BYE(3), HEL(3) → {LO(2), P(1)}}
4. ROOT → {CHAT(4), SYSTEM(6) → HEL(3) → P(1)}
5. ROOT → {CHAT(4), SYSTEM(6) → BYEBYE(6)}
```

### A-2. 시뮬레이터 결과

```bash
python3 session03_kvcache_radix/code/radix_sim.py SYSTEMHELLO SYSTEMBYE SYSTEMHELP CHAT SYSTEMBYEBYE --capacity 16
```

| Request | Cached | New | Eviction 실측 | 남은 슬롯 |
|---|---:|---:|---|---:|
| SYSTEMHELLO | 0 | 11 | 없음 | 5 |
| SYSTEMBYE | 6 | 3 | 없음 | 2 |
| SYSTEMHELP | 9 | 1 | 없음 | 1 |
| CHAT | 0 | 4 | BYE | 0 |
| SYSTEMBYEBYE | 6 | 6 | LO, P, HEL | 0 |

요청별 Radix Tree 구조와 KV 슬롯:

```text
Request 1
ROOT
└─ SYSTEMHELLO [0~10]

Request 2
ROOT
└─ SYSTEM [0~5]
   ├─ HELLO [6~10]
   └─ BYE [11~13]

Request 3
ROOT
└─ SYSTEM [0~5]
   ├─ BYE [11~13]
   └─ HEL [6~8]
      ├─ LO [9~10]
      └─ P [14]

Request 4
ROOT
├─ CHAT [15,11,12,13]
└─ SYSTEM [0~5]
   └─ HEL [6~8]
      ├─ LO [9~10]
      └─ P [14]

Request 5
ROOT
├─ CHAT [15,11,12,13]
└─ SYSTEM [0~5]
   └─ BYEBYE [9,10,14,6,7,8]
```

### A-3. 손 추적과 시뮬레이터의 차이

Cached 토큰 수와 신규 토큰 수는 예상과 일치했지만 Eviction 순서가 달랐다. 처음에는 LO가 가장 오래된 노드라고 생각했다. 하지만 `radix_sim.py`의 match 과정에서 기존 child의 `last_access`를 먼저 갱신한 다음 split을 수행하고 있었다. HELLO에서 분리된 LO에도 갱신된 접근 시간이 남아 BYE가 먼저 제거됐다. 시뮬레이터 구현 기준으로 BYE가 먼저 제거되는 결과가 맞다.

Eviction은 leaf 노드이면서 `lock_ref == 0`인 노드 중 가장 오래된 것을 대상으로 수행한다. 이 시뮬레이터는 순차 요청만 처리하며 마지막 매칭 노드의 lock만 관리하는 등 실제 서버보다 단순화되어 있다. 마지막 입력 토큰을 매칭에서 제외하는 것은 다음 토큰을 생성할 logits를 얻기 위해 마지막 토큰의 forward가 필요하기 때문이다.

## Part B. Prefix 공유 비율에 따른 성능 변화

### B-1. 실험 전 가설

공유 Prefix 비율이 증가하면 Cache Hit Rate와 처리량이 증가할 것으로 예상했다. TTFT는 Prefill에서 새로 계산하는 토큰이 줄어들기 때문에 감소할 것으로 생각했다. 반면 Decode에서는 기존 KV를 계속 읽어야 하므로 ITL은 크게 변하지 않을 것으로 예상했다. 또한 TTFT의 상대적 개선 폭이 처리량보다 클 것으로 예상했다.

### B-2. 실험 조건

- 전체 요청 수 64, Concurrency 16, 전체 입력 길이 2048 tokens, 출력 길이 128 tokens
- 각 실험 전 Cache Flush 수행

| 공유 비율 | Shared Prefix | Suffix |
|---|---:|---:|
| 0% | 0 | 2048 |
| 50% | 1024 | 1024 |
| 75% | 1536 | 512 |

### B-3. 실험 결과

| 지표 | 공유 0% | 공유 50% | 공유 75% |
|---|---:|---:|---:|
| Cache Hit Rate | 0% | 47.66% | 71.48% |
| Cached Tokens | 0 | 62,464 | 93,696 |
| 신규 계산 Tokens | 131,072 | 68,608 | 37,376 |
| Throughput (tok/s) | 1045.89 | 1575.56 | 2031.98 |
| TTFT p50 (ms) | 428.19 | 262.37 | 180.09 |
| TTFT p95 (ms) | 769.74 | 413.18 | 282.92 |
| ITL p50 (ms) | 8.64 | 6.82 | 5.94 |
| ITL p95 (ms) | 12.11 | 9.91 | 9.29 |
| E2E p50 (ms) | 1899.84 | 1289.69 | 989.79 |
| Wall Time (s) | 7.83 | 5.20 | 4.03 |
| Errors | 0 | 0 | 0 |

![Prefix sharing benchmark](figures/s03_share.png)

원본 데이터: [s03_share.csv](results/s03_share.csv)

공유 0%와 75%를 비교하면 처리량은 약 1.94배로 증가했고 TTFT p50은 약 57.9% 감소했다.

### B-4. 이론적 Cache Hit Rate와 실제 결과

첫 번째 요청만 Cache Miss이고 이후 63개 요청이 공유 Prefix 전체를 재사용한다고 가정하면 공유 Prefix에 의한 Hit Rate 상한은 `공유 비율 × 63 / 64`이다.

| 공유 비율 | 이론적 상한 | 실제 측정값 |
|---|---:|---:|
| 0% | 0% | 0% |
| 50% | 49.22% | 47.66% |
| 75% | 73.83% | 71.48% |

처음에는 Concurrency가 16이므로 첫 16개 요청이 모두 Cache Miss일 수도 있다고 생각했다. 하지만 로그를 확인해 보니 공유 50%와 75% 모두 첫 번째 Prefill에서 1개, 두 번째 Prefill에서 2개 요청이 Cache Miss였다. 세 번째 Prefill부터 공유 Prefix 재사용이 발생했다.

전체 로그에서 나머지 61개 요청에 해당하는 공유 토큰 재사용이 확인되었고 CSV와도 일치했다.

- 공유 50%: `0.5 × 61 / 64 = 47.65625%`
- 공유 75%: `0.75 × 61 / 64 = 71.484375%`

### B-5. 전체 서버 로그 분석

Cache Flush 시점을 기준으로 실험 구간을 나눴다. 시간은 UTC 기준이다.

| 공유 비율 | Flush 시각 | 로그 줄 번호 | 본 실험 관측 시간 |
|---|---|---|---|
| 0% | 12:52:05 | 71~188 | 12:52:06~13 |
| 50% | 12:52:14 | 189~291 | 12:52:14~19 |
| 75% | 12:52:19 | 292~이후 | 12:52:19~23 |

원본 로그: [server_baseline.log](logs/server_baseline.log)

각 구간의 Prefill/Decode 로그를 기록 순서대로 비교했다. 본 실험과 길이가 다른 32토큰 초기 요청은 제외했다. 로그의 초 단위 타임스탬프만으로 정확한 배치 간 시간은 알 수 없다.

| 지표 | 공유 0% | 공유 50% | 공유 75% |
|---|---:|---:|---:|
| Prefill 배치 수 | 36 | 21 | 16 |
| 최대 Prefill 신규 요청 수 | 2 | 4 | 8 |
| 최대 관측 KV 사용률 | 29% | 16% | 10% |
| 관측 Decode 요청 수 | 16 | 16 | 16 |
| 본 실험 로그 CUDA Graph | True | True | True |

세 실험 모두 16개 요청 단위의 처리 패턴이 4번 관측됐다. 아래는 각 구간의 Prefill 시작 사용률에서 해당 Decode 구간 최대 관측값까지의 흐름이다.

| 구간 | 공유 0% | 공유 50% | 공유 75% |
|---|---|---|---|
| 1차 | 5% → 29% | 5% → 16% | 5% → 10% |
| 2차 | 5% → 29% | 5% → 16% | 2% → 10% |
| 3차 | 2% → 28% | 4% → 16% | 2% → 9% |
| 4차 | 2% → 28% | 5% → 16% | 2% → 9% |

각 조건에서 사용률이 상승한 뒤 다음 Prefill 구간에서 낮아지는 흐름이 반복되었다. 종료된 요청의 KV가 재사용 가능하거나 반환 가능한 상태로 전환되면서 사용률이 낮아지는 것으로 해석했다. 로그의 `token usage`는 GPU 전체 VRAM 사용률이 아니며, 이 로그만으로 모든 KV가 실제 삭제되었다고 볼 수 없다.

#### Prefill 배치 수가 감소한 이유

처음에는 Concurrency가 16인데 왜 Prefill에서 요청을 2개씩만 처리하는지 이해하기 어려웠다. 하지만 `chunked_prefill_size`가 4096이고 요청당 신규 계산 토큰이 공유 비율에 따라 달라진다는 것을 확인했다.

| 공유 비율 | Cache Hit 이후 요청당 신규 토큰 | 4096토큰 예산으로 처리 가능한 요청 |
|---|---:|---:|
| 0% | 2048 | 2 |
| 50% | 1024 | 4 |
| 75% | 512 | 8 |

50%의 12:52:14 로그에서 두 번째와 세 번째 Prefill을 비교했다.

| Prefill | 신규 요청 | 신규 토큰 | Cached 토큰 | 전체 입력 토큰 |
|---|---:|---:|---:|---:|
| 두 번째 | 2 | 4096 | 0 | 4096 |
| 세 번째 | 4 | 4096 | 4096 | 8192 |

같은 신규 토큰 계산 예산으로 더 많은 요청을 처리할 수 있다는 것을 이해했다. 기존 KV를 읽는 비용이 남아 있으므로 신규 토큰 수가 같다고 실제 GPU 연산 시간이 같다는 의미는 아니다.

#### KV Cache 사용률 분석

입력 길이와 동시 요청 수가 같은데도 공유 비율이 높아질수록 KV 사용률이 감소했다. 공통 Prefix를 요청마다 별도로 저장하지 않고 여러 요청이 함께 참조하기 때문이다.

| 공유 비율 | 입력 KV 계산식 | 저장량 |
|---|---|---:|
| 0% | 2048 × 16 | 32,768 |
| 50% | 1024 + 1024 × 16 | 17,408 |
| 75% | 1536 + 512 × 16 | 9,728 |

궁금했던 점은 세 조건 모두 입력 KV 이론 사용률과 실제 최대 관측 사용률 사이에 약 2%p 차이가 있었다는 것이다. 출력 토큰 수가 같으므로 Decode 과정에서 추가되는 KV도 비슷할 것이라고 생각했다.

`16 × 128 / 121149 × 100 ≈ 1.69%p`

| 공유 비율 | 입력 KV 이론값 | 출력 포함 근사값 | 실제 최대 관측값 |
|---|---:|---:|---:|
| 0% | 27.05% | 28.74% | 29% |
| 50% | 14.37% | 16.06% | 16% |
| 75% | 8.03% | 9.72% | 10% |

75%의 입력 KV 사용률이 약 8%이므로 출력까지 포함하면 10% 정도일 것으로 예상했고, 실제 로그 최대 관측값도 10%였다. 이 계산은 공통 KV가 정상적으로 공유되고 최대 출력 토큰에 해당하는 공간을 추가한 근사 모델이다. 실제 로그 기록 시점, 마지막 토큰의 KV 생성 여부, 반올림 등에 따라 달라질 수 있다.

#### ITL이 감소한 이유에 대한 가설

실험 전에는 ITL이 크게 변하지 않을 것으로 예상했지만 실제로는 8.6405ms에서 5.942ms로 약 31.2% 감소했다.

Prefill에서 신규 계산량이 감소하면 기존 Decode 요청이 새로운 Prefill 때문에 기다리는 시간도 줄어들 수 있다고 생각했다. 또한 각 조건의 첫 번째 Decode 구간에서 두 번째 처리량 로그를 비교했다.

| 공유 비율 | 시각 (UTC) | Decode 처리량 관측 예시 (tok/s) |
|---|---|---:|
| 0% | 12:52:07 | 1844.62 |
| 50% | 12:52:15 | 2335.87 |
| 75% | 12:52:20 | 2692.00 |

이 값은 전체 평균이 아니라 로그 구간의 관측 예시다. 동일하게 Decode 요청 16개, CUDA Graph True인 구간에서도 처리량이 증가했다. 공통 Prefix KV를 함께 참조하면서 GPU 내부 캐시의 데이터 재사용 효율이 높아졌을 가능성도 있다. 하지만 GPU 메모리 대역폭, 하드웨어 캐시 적중률, 배치별 실제 실행 시간은 측정하지 않았으므로 두 가설의 기여도를 확정할 수 없다.

### B-6. Cache ON/OFF 대조 실험

공유 Prefix를 75%로 유지하고 `--disable-radix-cache` 옵션을 적용했다.

| 지표 | 75% Cache ON | 75% Cache OFF |
|---|---:|---:|
| Cache Hit Rate | 71.48% | 0% |
| Throughput (tok/s) | 2031.98 | 1102.11 |
| TTFT p50 (ms) | 180.09 | 431.71 |
| TTFT p95 (ms) | 282.92 | 717.99 |
| ITL p50 (ms) | 5.94 | 8.66 |
| Prefill 배치 수 | 16 | 36 |
| 최대 Prefill 신규 요청 수 | 8 | 2 |
| 최대 관측 KV 사용률 | 10% | 29% |

Cache OFF 로그에서는 Flush 이후 12:58:36~43까지 Prefill과 Decode 패턴이 4차례 반복됐다. 공유 0% 실험과 거의 동일한 패턴이었다. 공통 Prefix가 존재하는 것 자체보다 실제 KV Cache를 재사용하는 것이 중요하다는 것을 이해했다. Radix Cache OFF에서도 현재 요청의 Decode에 필요한 KV Cache 자체가 없어지는 것은 아니다.

원본: [s03_noradix.csv](results/s03_noradix.csv), [server_noradix.log](logs/server_noradix.log)

### B-7. 가설 검증

| 실험 전 가설 | 실제 결과 |
|---|---|
| Cache Hit Rate 증가 | 일치 |
| TTFT 감소 | 일치 |
| ITL 큰 변화 없음 | 예상과 다름 |
| Throughput 증가 | 일치 |
| TTFT 개선 폭이 더 클 것 | 개선 배수 기준 일치 |

TTFT 개선 배수는 `428.19 / 180.09 ≈ 2.38`, 처리량 개선 배수는 `2031.98 / 1045.89 ≈ 1.94`였다. 실험 후 비교 기준을 개선 배수로 명시했다. 단순 감소율과 증가율을 비교하면 각각 57.9%, 94.3%로 판단이 달라질 수 있다.

## Part C1. Page Size 실험

`--page-size 16`을 적용한 서버에서 `prefix_basics.py`를 실행하고 기본 Page Size 결과와 비교했다.

| 요청 | Prompt | Page Size 1 Cached | Page Size 16 Cached | 감소량 |
|---|---:|---:|---:|---:|
| P + Q1 | 1050 | 0 | 0 | 0 |
| P + Q2 | 1050 | 1000 | 992 | 8 |
| 동일 요청 | 1050 | 1049 | 1040 | 9 |
| P만 요청 | 1000 | 999 | 992 | 7 |
| OTHER | 1050 | 0 | 0 | 0 |
| 이전 출력 포함 | 1116 | 1065 | 1056 | 9 |

기존 Cached 토큰 수를 16의 배수로 내림한 값과 실측 결과가 일치했다. 예를 들어 1000을 16으로 나눈 몫은 62, 나머지는 8이다. 992개를 재사용하고 공유 부분의 나머지 8개는 다시 계산해야 한다.

Page Size를 크게 하면 페이지 단위 관리로 메모리 관리 부담을 줄일 수 있지만, 완전한 페이지를 구성하지 못한 부분의 재사용 기회를 잃을 수 있다. 짧고 다양한 Prefix보다 길고 공통된 Prefix를 사용하는 서비스에서 큰 Page Size가 상대적으로 유리할 수 있다고 생각했다.

이번 실험은 재사용 정밀도의 차이를 확인한 것이다. 메모리 관리 오버헤드를 직접 측정하지 않았기 때문에 Page Size 16이 항상 더 빠르다고 결론 내릴 수 없다. C2는 Chat Template을 읽는 데까지 진행했으며 GPU 비교 실험은 하지 않았다. C3는 미진행했다.

원본: [기본 실험](logs/prefix_basics.txt), [Page Size 16](logs/prefix_basics_page16.txt), [서버 로그](logs/server_page16.log)

## Part D. 코드 리딩

SGLang v0.5.23 소스 코드 기준이다.

### D-1. 기본 Cache 클래스

`python/sglang/srt/mem_cache/registry.py`의 `default_radix_cache_factory`를 확인했다. 일반 Dense 모델인 Qwen3-1.7B의 기본 설정에서는 `UnifiedRadixCache`가 선택된다. `--disable-radix-cache`를 적용한 경우에도 해당 조건에서는 같은 클래스를 생성하지만 Prefix 재사용을 비활성화한다.

### D-2. Cache OFF 상태의 match_prefix

`python/sglang/srt/mem_cache/unified_radix_cache.py`의 `match_prefix`는 일반 요청에서 `_match_tree`로 이어지며 `self.disable`이 True이면 `self.tree_core.empty_match_result`를 반환한다.

`python/sglang/srt/mem_cache/unified_cache/unified_tree_core.py` 538번째 줄 부근에서 빈 매칭 결과는 `device_prefix_len=0`, 마지막 노드 및 best match는 root ID, `cache_actions=[]`로 설정된다. 재사용할 Prefix 토큰이 없다는 뜻이며 실제 Cache OFF 실험에서도 Hit Rate가 0%였다.

### D-3. 노드 분할 시 lock_ref 복사

`python/sglang/srt/mem_cache/radix_cache.py`의 `_split_node` 684번째 줄:

```python
new_node.lock_ref = child.lock_ref
```

기존 노드를 3개 요청이 사용 중이라면 분할된 공통 Prefix와 기존 Suffix 모두 기존 참조 상태를 유지해야 한다. 새로운 노드의 `lock_ref`를 0으로 설정하면 실제 사용 중인 요청과 기록된 참조 횟수가 일치하지 않는다. 사용 중인 KV의 보호 상태와 메모리 관리에 문제가 생길 수 있으므로 참조 횟수를 복사하는 것으로 이해했다.

이 부분은 과제에서 지정한 `radix_cache.py` 구현이며, 기본 `UnifiedRadixCache` 구현과 구분했다.

## 2. 실험 한계 및 느낀 점

각 조건은 한 번씩 측정했으므로 반복 실험에 따른 편차는 확인하지 못했다. GPU 하드웨어 캐시와 메모리 대역폭을 직접 측정하지 않아 Decode 성능 개선의 세부 원인은 가설로 남겼다.

이번 실험을 통해 Prefix Cache가 TTFT뿐 아니라 Prefill 배치당 요청 수와 KV 저장 공간에도 영향을 준다는 것을 이해했다. 특히 지난 세션에서는 특정 시점의 로그를 중심으로 분석했지만 이번에는 Cache Flush 시점부터 전체 Prefill과 Decode 흐름을 확인하고 반복되는 패턴을 비교했다.

## 3. 제출 파일

```text
submissions/session03/mynozgg-boop/
├── README.md
├── figures/
│   └── s03_share.png
├── logs/
│   ├── env.txt
│   ├── prefix_basics.txt
│   ├── prefix_basics_page16.txt
│   ├── server_baseline.log
│   ├── server_noradix.log
│   └── server_page16.log
└── results/
    ├── s03_share.csv
    └── s03_noradix.csv
```

GPU Pod는 실험 결과를 로컬에 다운로드하고 압축 파일의 무결성을 확인한 후 Terminate했다.
