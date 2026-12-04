# Session 02 - Architecture & Batching

## 0. 실험 요약

이 grid에서 관측한 최고 통과점은 A1 동시성 32, A2 동시성 8이었다.
입력이 512에서 2048 토큰으로 길어지면서 SLO를 만족하는 동시성이 줄었다.
두 경계점의 반복 실험에서도 통과와 실패 판정이 동일했다.
Open-loop에서는 두 요청률 모두 SLO를 만족했지만 짧은 실험이므로 실제 최대 용량이라고 볼 수는 없다.

## 1. 실험 환경

- GPU: NVIDIA RTX 4090 (24564 MiB)
- Driver: 595.112.07
- SGLang: 0.5.23
- PyTorch: 2.14.1+cu130
- CUDA: 13.0
- Model: Qwen/Qwen3-1.7B
- Docker: lmsysorg/sglang:v0.5.23-runtime
- 실험일: 2026-12-02
- Seed: 7

### Lab 2

| 항목 | 측정값 |
|---|---:|
| Input tokens | 2000 |
| Cached tokens | 0 |
| Output tokens | 200 |
| TTFT | 58.32 ms |
| Median ITL | 4.44 ms |
| E2E | 941.64 ms |

## 2. 실험 전 예상

- A1에서는 동시성 128에서 처음 SLO를 실패할 것이라고 예상했다. 당시에는 정확한 근거가 없었다.
- Open-loop에서는 요청이 계속 들어오면서 prefill 작업이 쌓여 TTFT가 증가할 것이라고 예상했다.

## 3. 실험 설계

- SLO: p95 TTFT <= 500ms, p95 ITL <= 50ms
- A1: input 512 / output 256
- A2: input 2048 / output 256
- Closed-loop concurrency: 1, 8, 32, 64, 128
- 마지막 통과점과 첫 실패점을 각각 2회 추가 측정
- Open-loop: A1 마지막 통과점 req/s의 50%, 100%
- Open-loop 각 64개 요청
- 고정 입력/출력 길이 및 cache flush 적용
- A3는 선택 실험이므로 생략

## 4. 실험 결과

### A1: Input 512

| 부하 | 완료 요청 | req/s | output tok/s | p95 TTFT(ms) | p95 ITL(ms) | SLO |
|---:|---:|---:|---:|---:|---:|:---:|
| 1 | 32 | 0.89 | 227.34 | 28.5 | 4.4 | PASS |
| 8 | 32 | 5.26 | 1346.03 | 189.9 | 5.6 | PASS |
| 32 | 128 | 13.36 | 3420.08 | 471.5 | 8.1 | PASS |
| 64 | 256 | 11.88 | 3040.36 | 761.7 | 19.3 | FAIL |
| 128 | 512 | 20.28 | 5190.85 | 1484.7 | 20.6 | FAIL |

### A2: Input 2048

| 부하 | 완료 요청 | req/s | output tok/s | p95 TTFT(ms) | p95 ITL(ms) | SLO |
|---:|---:|---:|---:|---:|---:|:---:|
| 1 | 32 | 0.83 | 211.31 | 79.6 | 4.6 | PASS |
| 8 | 32 | 3.60 | 922.23 | 418.7 | 7.3 | PASS |
| 32 | 128 | 6.20 | 1588.23 | 1578.4 | 14.3 | FAIL |
| 64 | 256 | 6.41 | 1640.66 | 8127.7 | 21.1 | FAIL |
| 128 | 512 | 6.49 | 1661.76 | 16519.2 | 21.0 | FAIL |

### SLO 경계 비교

| 실험 | 최고 통과 동시성 | 출력 tok/s | 첫 실패 동시성 | 실패 항목 |
|---|---:|---:|---:|---|
| A1 | 32 | 3420.08 | 64 | TTFT |
| A2 | 8 | 922.23 | 32 | TTFT |

![Concurrency throughput](figures/s02_concurrency_throughput.png)

![Throughput TTFT](figures/s02_throughput_ttft.png)

### 반복 실험

| 실험 | 동시성 | 반복 | output tok/s | p95 TTFT(ms) | p95 ITL(ms) | SLO |
|---|---:|---:|---:|---:|---:|:---:|
| A1 | 32 | 1 | 3420.08 | 471.5 | 8.1 | PASS |
| A1 | 32 | 2 | 3497.01 | 396.9 | 8.0 | PASS |
| A1 | 32 | 3 | 3500.10 | 386.4 | 8.0 | PASS |
| A1 | 64 | 1 | 3040.36 | 761.7 | 19.3 | FAIL |
| A1 | 64 | 2 | 3013.47 | 758.4 | 19.7 | FAIL |
| A1 | 64 | 3 | 3052.26 | 763.6 | 19.1 | FAIL |
| A2 | 8 | 1 | 922.23 | 418.7 | 7.3 | PASS |
| A2 | 8 | 2 | 923.17 | 417.6 | 7.2 | PASS |
| A2 | 8 | 3 | 923.22 | 420.1 | 7.2 | PASS |
| A2 | 32 | 1 | 1588.23 | 1578.4 | 14.3 | FAIL |
| A2 | 32 | 2 | 1589.62 | 1567.4 | 14.4 | FAIL |
| A2 | 32 | 3 | 1588.75 | 1581.3 | 14.3 | FAIL |

![Repeat](figures/s02_repeat.png)

A1은 동시성 32에서 3회 통과, 64에서 3회 실패했다.
A2는 동시성 8에서 3회 통과, 32에서 3회 실패했다.

### Open-loop

| 부하 | 완료 요청 | req/s | output tok/s | p95 TTFT(ms) | p95 ITL(ms) | SLO |
|---:|---:|---:|---:|---:|---:|:---:|
| 6.67985 | 64 | 6.09 | 1560.10 | 40.1 | 12.8 | PASS |
| 13.3597 | 64 | 10.23 | 2619.37 | 53.5 | 15.3 | PASS |

![Open-loop](figures/s02_open_loop.png)

두 요청률에서 최대 동시 요청 수는 각각 20, 45였다.
두 조건 모두 64개 요청이 완료되었다.

서버 로그 요약에서는 prefill당 신규 요청이 평균 1.008개,
최대 2개였고 queue_req_max는 0, token_usage_max는 0.190이었다.

Closed-loop와 달리 요청이 나뉘어 들어오면서 대기가 적었던 것으로 해석했다.
설정 요청률과 완료 처리율의 차이에는 마지막 요청의 처리 완료 시간도 포함되므로
이 차이만으로 과부하라고 판단하지 않았다.

## 5. 결과 해석 및 추가 검증

### A2에서 처리량이 정체된 이유

A2에서 동시성을 32에서 128로 늘렸는데 출력 처리량은 약 4.6%만 증가했고,
p95 TTFT는 약 10.5배 증가했다.

처음에는 prefill 작업이 쌓여서 그런 것인지 생각했다.

서버 로그에서 두 가지 현상을 확인했다.

1. Prefill 처리 및 요청 수용 대기

   13:17:15 UTC에 대기 요청이 115개까지 증가했다.
   이때 KV Cache token usage는 약 22%였다.
   이후 4096 토큰 단위의 prefill 작업이 반복되었다.
   KV Cache가 아직 가득 차지 않았는데도 요청이 대기하고 있었다.

2. KV Cache 공간 압박

   13:17:18에 실행 중인 요청은 50개, 대기 요청은 78개였다.
   이후 13:18:07에는 사용 토큰 수가 121055/121149에 도달했다.
   새로운 요청을 바로 실행하기 어려운 상태로 해석했다.

![A2 log analysis](figures/s02_a2_log_analysis.png)

단순히 동시성을 늘린다고 처리량도 계속 증가하는 것은 아니었다.
다만 로그만으로 각 원인이 지연에 기여한 비율까지 구분할 수는 없다.

### CUDA Graph 추가 실험

A1에서 동시성 32보다 64의 출력 처리량이 낮은 현상이 반복되었다.
서버 로그에서 동시성 32는 CUDA Graph를 사용했지만
64에서는 사용하지 않는 것을 확인했다.

기본 decode CUDA Graph 최대 batch size가 48이었기 때문에
이를 64로 변경하여 같은 조건에서 추가 측정했다.

| 항목 | 기본 설정 | Graph max 64 |
|---|---:|---:|
| Output tok/s | 3040.36 | 4735.49 |
| Median ITL(ms) | 17.79 | 10.35 |
| p95 TTFT(ms) | 761.72 | 767.92 |
| SLO | FAIL | FAIL |

![CUDA Graph](figures/s02_cuda_graph.png)

출력 처리량은 약 55.8% 증가했고 median ITL은 약 41.8% 감소했다.
하지만 TTFT는 여전히 SLO를 만족하지 못했다.
CUDA Graph 사용 여부가 처리량 감소와 관련 있다는 가설을 지지하지만,
추가 실험이 1회뿐이므로 모든 차이가 CUDA Graph 때문이라고 단정하지 않았다.

## 6. Part C - SGLang 코드 추적

### 요청 처리 흐름

```mermaid
flowchart TD
    C["Client"]
    subgraph P1["Process 1: HTTP / TokenizerManager"]
        H["POST /generate"]
        T["Tokenize and send request"]
        R["Receive response"]
    end
    subgraph P2["Process 2: Scheduler"]
        Q["Waiting queue"]
        B["get_next_batch_to_run"]
        G["GPU: Prefill / Decode"]
    end
    subgraph P3["Process 3: DetokenizerManager"]
        D["Token IDs to text"]
    end
    C -->|HTTP request| H
    H --> T
    T -->|ZeroMQ IPC| Q
    Q --> B
    B --> G
    G -->|Generated token IDs / IPC| D
    D -->|ZeroMQ IPC| R
    R -->|SSE streaming response| C
```

TTFT는 클라이언트가 요청을 보낸 시점부터 첫 토큰을 받을 때까지이다.
ITL은 이후 연속된 출력 토큰을 받는 시점 사이의 간격이다.

### 실제 소스에서 확인한 함수

| 파일 | 함수 및 시작 줄 | 역할 |
|---|---|---|
| managers/tokenizer_manager.py | generate_request (895) | 요청 정규화, 토큰화, Scheduler에 전송하고 응답 대기 |
| managers/scheduler.py | get_next_batch_to_run (3894) | Prefill 및 Decode batch 선택 |
| managers/detokenizer_manager.py | handle_batch_token_id_out (450) | 생성된 token ID를 문자열로 변환하여 BatchStrOutput 반환 |

추가로 entrypoints/http_server.py의 generate_request(933)와
serve_generate_request에서 요청 검증 및 SSE 응답 흐름을 확인했다.

TokenizerManager와 DetokenizerManager의 zmq.PUSH/PULL 소켓으로
프로세스 간 IPC 통신을 확인했다.

get_next_batch_to_run은 prefill을 실행할 수 있으면 우선 선택하고,
그렇지 않으면 실행 중인 요청의 decode batch를 선택한다.
Prefill을 미루는 조건도 존재한다.

## 7. 재현 방법

저장소 루트에서 실행한다.

```bash
bash common/stop.sh
bash common/launch.sh s02_base
bash session02_architecture_batching/code/sweep_concurrency.sh base "1 8 32 64 128" 512 256
python3 session02_architecture_batching/code/bench_to_csv.py results/s02_base.jsonl --tag base

bash common/stop.sh
bash common/launch.sh s02_in2k
bash session02_architecture_batching/code/sweep_concurrency.sh in2k "1 8 32 64 128" 2048 256
python3 session02_architecture_batching/code/bench_to_csv.py results/s02_in2k.jsonl --tag in2k
```

반복 실험은 base_r2, base_r3에 "32 64",
in2k_r2, in2k_r3에 "8 32" grid를 사용한다.
각 반복은 별도로 서버를 실행했다.

```bash
bash common/stop.sh
bash common/launch.sh s02_open
bash session02_architecture_batching/code/sweep_rate.sh open "6.67985 13.3597" 512 256 64
python3 session02_architecture_batching/code/bench_to_csv.py results/s02_open.jsonl --tag open
python3 session02_architecture_batching/code/find_capacity.py results/s02_open.csv --x request_rate --slo p95_ttft_ms=500 --slo p95_itl_ms=50

bash common/stop.sh
bash common/launch.sh s02_graph64 --cuda-graph-max-bs-decode 64
bash session02_architecture_batching/code/sweep_concurrency.sh graph64 "64" 512 256
python3 session02_architecture_batching/code/bench_to_csv.py results/s02_graph64.jsonl --tag graph64
bash common/stop.sh
```

## 8. 한계

- 측정한 grid 안에서의 최고 통과점이며 실제 최대 동시성은 아니다.
- A1 첫 sweep 도중 중단 후 같은 tag로 재실행했다. 서버 로그에는 중단된 실험 기록도 포함될 수 있다.
- Open-loop는 각 조건에서 64개 요청만 사용했다.
- CUDA Graph 변경 실험은 1회 측정했다.
- 단일 GPU와 단일 모델에 대한 결과이다.

## 9. GPU 비용

별도 gpu_usage_log.md에 기록.
