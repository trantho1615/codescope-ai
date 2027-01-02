# Kiến trúc CodeScope AI

Tài liệu mô tả hệ thống **đang chạy** (tháng 12/2026). Đặc tả gốc ở `CODESCOPE_AI_PROJECT_SPEC.md` là bản thiết kế mục tiêu; các chỗ triển khai khác đặc tả được ghi trong ADR.

## Luồng tổng thể

```mermaid
flowchart LR
  GH[GitHub / fixture webhook] -->|HMAC raw body| BE[Backend Spring Boot]
  BE -->|1 transaction: delivery + PR + run + outbox| PG[(PostgreSQL)]
  BE -->|outbox relay, confirm, persistent| MQ[(RabbitMQ)]
  MQ -->|AnalysisRequestedV2| W[Worker Python]
  W -->|start: QUEUED->RUNNING, nhận nguồn| BE
  W -->|tarball theo SHA hoặc fixture| SRC[Snapshot base + head]
  W -->|subprocess, timeout| IDX[java-indexer CLI<br/>JavaParser + Symbol Solver]
  IDX --> DIFF[Diff theo bodyHash] --> GRAPH[Đồ thị + duyệt ngược 5 lời gọi]
  GRAPH --> RULES[Quy tắc xác định + heuristic-v2]
  W -.RUNNER_ENABLED + allowlist.-> TR[test-runner]
  TR -->|Engine API qua socket-proxy| SB[Sandbox không mạng<br/>mvn -o test]
  RULES -.LLM_ENABLED.-> LLM[LLM có kiểm tham chiếu]
  RULES --> W
  W -->|AnalysisResultV1| BE --> PG
  BE -->|CheckRunRequestedV1 qua outbox| CHK[GitHub Check Run, neutral]
  UI[React UI qua nginx] -->|/api/v1 + token| BE
  PROM[Prometheus/Grafana] --> BE & W & MQ
  BE & W -.OTLP trace.-> TEMPO[Tempo] --> PROM
```

## Thành phần

| Thành phần | Công nghệ | Trách nhiệm | Không làm |
|---|---|---|---|
| `backend` | Java 25, Spring Boot 4.1, JDBC, Flyway | webhook HMAC, lưu trữ, phân quyền, điều phối, chuyển trạng thái, API đọc, GitHub App (token, Check Run) | không parse code bên ngoài |
| `java-indexer` | JavaParser 3.28.2 | AST, khóa symbol, lời gọi, override, endpoint Spring | không chạy build/test |
| `analyzer` (worker + API) | Python 3.13 | lấy snapshot, gọi indexer, diff, đồ thị, rule, điểm, LLM tùy chọn | không sở hữu bảng DB, không phân giải Java |
| `test-runner` (profile `runner`) | Python 3.13 (image analyzer) + `docker-socket-proxy` | chạy test được chọn trong sandbox `test-sandbox` không mạng, parse báo cáo surefire (ADR 0009) | không giữ secret, không truy cập DB, không chạy repo ngoài allowlist |
| `frontend` | React 19 + TS, nginx | danh sách repo/PR, báo cáo run, đồ thị tác động, feedback | không có đăng nhập production |
| PostgreSQL 18 | | nguồn chuẩn trạng thái | |
| RabbitMQ 4.4 | | giao event at-least-once, DLQ | không phải nguồn trạng thái |

## Vòng đời run

```mermaid
stateDiagram-v2
  [*] --> QUEUED: webhook / yêu cầu phân tích
  QUEUED --> RUNNING: start (event hiện tại)
  RUNNING --> COMPLETED: result
  RUNNING --> PARTIAL: result (file parse lỗi / giới hạn)
  RUNNING --> FAILED: result (lỗi nguồn / indexer)
  QUEUED --> SUPERSEDED: head mới của PR
  RUNNING --> SUPERSEDED: head mới của PR
  FAILED --> QUEUED: retry (attempt+1, event mới)
```

Mọi chuyển trạng thái ghi vào `run_transitions`. Chi tiết: ADR 0005.

## Dữ liệu

Flyway `V1` (6 bảng Phase 1) và `V2` (kết quả phân tích): `code_changes`, `graph_nodes`, `graph_edges` (khóa ngoại ghép đảm bảo hai đầu cạnh cùng run), `findings`, `evidence`, `test_executions` (PASS/FAIL/ERROR/TIMEOUT chỉ khi có digest image sandbox — có CHECK; `V3` thêm `baseline_status`), `finding_feedback` (append-only), `llm_invocations`, `users`, `run_transitions`. Chỉ lưu **đồ thị con chịu tác động** của mỗi run, không lưu cả đồ thị repository, để kết quả có giới hạn (≤ 5 000 node).

## Contract giữa tiến trình

| File | Hướng | Kiểm bằng |
|---|---|---|
| `contracts/analysis-requested-v2.schema.json` | backend → worker (RabbitMQ) | Python validator; test Python đọc event do Java thật publish |
| `contracts/analysis-start-v1.schema.json` | backend → worker (HTTP) | Python validator |
| `contracts/analysis-result-v1.schema.json` | worker → backend (HTTP) | Python trước khi gửi, Java (networknt) khi nhận — **cùng một file** đóng gói vào jar |
| `contracts/java-index-artifact-v1.schema.json` | indexer → worker | Python validator |
| `contracts/examples/analysis-result-v1.json` | mẫu do pipeline Python thật sinh | test Java nạp mẫu này; CI kiểm mẫu tái lập được |

## Thuật toán phân tích (tóm tắt)

1. Index base và head (ADR 0003). 2. Diff theo `bodyHash` → ADD/MODIFY/DELETE; file parse lỗi → UNPARSED. 3. Đồ thị: cạnh `CALLS` (phân giải), `DEPENDS_ON` (mức kiểu), `POSSIBLE` (override, khớp tên+số tham số ≤ 3 ứng viên). 4. Duyệt ngược từ symbol đổi, tối đa 5 lời gọi (bước dispatch qua interface miễn phí, ADR 0010) và 2 000 node, chống chu trình. 5. Rule: `PUBLIC_API_SIGNATURE_CHANGED`, `INTERFACE_METHOD_ADDED`, `ENTRYPOINT_IMPACTED`, `WIDE_IMPACT`, `NO_RELATED_TESTS_DISCOVERED`, `UNPARSED_FILES`, `UNRESOLVED_REFERENCES`. 6. Điểm heuristic-v2 (ADR 0004). 7. LLM tùy chọn (ADR 0007).

## Quan sát

- **Metrics:** Prometheus scrape backend, worker, RabbitMQ, Tempo; Grafana có dashboard và 7 alert rule.
- **Trace (ADR 0011):** một trace đi từ webhook qua outbox, RabbitMQ, worker tới lúc ghi kết quả và tạo Check Run. `traceparent` nằm ở cột `outbox_events.traceparent` rồi ở header AMQP.
- **Log:** log backend phát sinh trong một request có `correlationId` và `traceId`; log worker có `traceId` ở dòng `analysis_started`.

## Triển khai

Xem `docs/operations/CI-CD.md` và ADR 0008. Image bất biến theo commit, self-hosted runner, hai môi trường trên cùng host, rollback tự động về `<env>-last-good`.
