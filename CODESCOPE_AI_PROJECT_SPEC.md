# CodeScope AI — Đặc tả dự án và thỏa thuận triển khai

**Trạng thái:** Bản thiết kế chuẩn v1.0 — 19/11/2026  
**Đối tượng:** Lập trình viên làm việc độc lập cùng Codex  
**Mục tiêu:** Dự án portfolio chủ lực cho vị trí Software Engineer tập trung AI, từ trình độ trung cấp đến nâng cao  
**Công nghệ:** Java/Spring Boot + Python/FastAPI + PostgreSQL + RabbitMQ + React/TypeScript  
**Khung kế hoạch:** 16 tuần, mang tính định hướng và không phải cam kết thời hạn giao sản phẩm

> **Quy tắc dành cho Codex:** File này là nguồn chuẩn về phạm vi dự án đã thống nhất. Không triển khai tất cả giai đoạn cùng lúc. Tuân thủ tiêu chí chuyển giai đoạn, ranh giới bảo mật và các định nghĩa bên dưới. Khi có lựa chọn chưa được quy định, đề xuất phương án nhỏ nhất có thể đáp ứng yêu cầu và ghi vào `docs/adr/` trước khi triển khai thay đổi lớn. Không coi điểm rủi ro heuristic là xác suất có lỗi. Không khẳng định một phát hiện đã được xác minh chỉ vì LLM tạo ra nó.

---

## 1. Tổng quan dự án

### 1.1 Vấn đề

Công cụ AI review PR thông thường tóm tắt code, nhận xét phong cách và đề xuất lỗi tiềm ẩn. CodeScope AI tập trung vào **phân tích tác động của thay đổi có bằng chứng**: với một Pull Request và snapshot commit bất biến cụ thể, xác định điều gì thay đổi, symbol hoặc điểm vào nào có thể bị ảnh hưởng, tín hiệu rủi ro nào tồn tại, test nào liên quan và điều gì đã thực sự được kiểm chứng.

### 1.2 Định hướng sản phẩm

**CodeScope AI** là nền tảng tích hợp GitHub, dùng phân tích cấu trúc code, đồ thị lời gọi/phụ thuộc, quy tắc rủi ro xác định và suy luận có LLM hỗ trợ để tạo báo cáo rủi ro Pull Request có thể giải thích; có thể bổ sung bằng chứng từ test được thực thi an toàn.

### 1.3 Người dùng mục tiêu và luồng sử dụng chính

Người dùng chính là kỹ sư backend Java duy trì dự án Maven trên GitHub. Người dùng mở/cập nhật PR, chờ phân tích bất đồng bộ, xem báo cáo gồm method/class thay đổi, tác động có thể xảy ra tới caller/API, phát hiện rủi ro và bằng chứng, rồi quyết định ưu tiên test hoặc review. Dịch vụ cung cấp thông tin; **không** tự merge, viết lại source hoặc phủ quyết triển khai dựa vào LLM.

### 1.4 Giá trị đối với portfolio kỹ sư phần mềm

Dự án thể hiện ranh giới dịch vụ, API contract, xác thực, GitHub webhook, job idempotent, queue đáng tin cậy, thiết kế dữ liệu quan hệ, phân tích cú pháp code, phân giải symbol, thuật toán đồ thị, ranh giới thực thi an toàn, đầu ra LLM có cấu trúc, đánh giá, khả năng quan sát hệ thống, CI/CD và tài liệu thiết kế phần mềm.

### 1.5 Những mục tiêu nằm ngoài MVP

- Không xây AI reviewer tổng quát để cạnh tranh từng tính năng với công cụ thương mại.
- Không hỗ trợ đa ngôn ngữ trong v1; **chỉ hỗ trợ source Java trong repository dùng Maven**.
- Không cho LLM tự chỉnh sửa code, merge hoặc tự thực thi terminal.
- Không tuyên bố phân tích ngữ nghĩa hoàn toàn chính xác: reflection, dynamic dispatch, dependency injection và code sinh tự động có thể tạo cạnh không phân giải được.
- Không triển khai nhóm agent tự trị, huấn luyện model riêng hoặc fine-tuning.
- MVP không có thanh toán theo tổ chức, multi-tenancy doanh nghiệp, phân tích xuyên repository, Neo4j hoặc Kubernetes.
- Không thực thi repository bên ngoài không tin cậy trên máy lập trình viên hoặc Docker daemon có đặc quyền.

## 2. Phạm vi và mức ưu tiên

### P0 — Luồng chức năng cốt lõi xuyên suốt, mục tiêu cuối tuần 8

1. Nhận và xác minh GitHub webhook `pull_request` với action `opened`, `synchronize`, `reopened`.
2. Lưu repository, PR, base/head SHA bất biến và analysis run đã xếp hàng.
3. Lấy snapshot repository có giới hạn; giai đoạn phát triển ban đầu chỉ xử lý repository an toàn/trong allowlist.
4. Parse file Java; xác định file, class, method thay đổi; báo rõ tình huống parse/phân giải chưa thành công.
5. Xây đồ thị lời gọi ở mức method với phạm vi giới hạn và duyệt ngược để tìm tác động.
6. Tạo tín hiệu rủi ro xác định từ thay đổi public interface, độ rộng caller phân giải được và việc không tìm thấy test liên quan bằng cơ chế khám phá hiện có.
7. **Tùy chọn** dùng LLM giải thích các ứng viên và đề xuất test bằng đầu ra có cấu trúc được kiểm tra schema.
8. Lưu findings/bằng chứng; cung cấp trạng thái và báo cáo chỉ đọc qua API. UI đơn giản là tùy chọn ở giai đoạn này.
9. Có unit/integration tests, fixture xác định, log có cấu trúc và xử lý lỗi.

### P1 — Hoàn thiện chất lượng portfolio, tuần 9–16

1. Chọn test ứng viên và chạy trong runner được cô lập đúng cách, có cờ bật rõ ràng và allowlist repository đã biết an toàn.
2. Dashboard React chi tiết với đồ thị tác động và bằng chứng.
3. GitHub Check Runs có liên kết tới findings và số annotation giới hạn.
4. Phản hồi của lập trình viên về findings: `TRUE_POSITIVE`, `FALSE_POSITIVE`, `NEEDS_REVIEW`.
5. Bộ dữ liệu benchmark và đánh giá so với các phương án cơ sở.
6. Độ tin cậy vận hành: retry, DLQ, metrics, tracing, triển khai và tài liệu.

### P2 — Danh sách để sau, không bắt buộc để hoàn thành

Học từ dữ liệu lịch sử, phân tích nhiều repository, bổ sung ngôn ngữ, kho đồ thị nâng cao, quản lý chính sách doanh nghiệp và tự đề xuất bản vá.

## 3. Quyết định kiến trúc

### 3.1 Các thành phần

| Thành phần | Công nghệ | Trách nhiệm |
|---|---|---|
| `backend` | Java LTS + Spring Boot | REST API, xác thực GitHub App, xác minh webhook, repository, PR, điều phối phân tích, trạng thái, công bố báo cáo |
| `analyzer` | Python + FastAPI và tiến trình worker nền độc lập | Điều phối pipeline phân tích, duyệt đồ thị, tổng hợp rủi ro, truy xuất ngữ cảnh và gọi LLM |
| `java-indexer` | Java CLI/thư viện dùng JavaParser + Symbol Solver | Parse Java, tạo symbol key, tham chiếu lời gọi method; xuất artifact JSON có phiên bản |
| `database` | PostgreSQL | Nguồn chuẩn cho metadata, run, findings, snapshot đồ thị và phản hồi |
| `broker` | RabbitMQ | Chuyển job bất đồng bộ đáng tin cậy, retry có giới hạn và định tuyến dead-letter |
| `cache` | Redis, tùy chọn khi có nhu cầu | Cache có giới hạn và rate limiting; không được là nơi duy nhất lưu trạng thái job |
| `frontend` | React + TypeScript | Danh sách PR, trạng thái run, đồ thị tác động, findings và phản hồi |
| `runner` | Bộ thực thi cô lập, **chỉ thuộc P1** | Chạy JUnit/Maven có hạn chế và thu log có giới hạn |
| `observability` | OpenTelemetry + metrics/logging | Trace ID cho request/job xuyên dịch vụ và phân tích hiệu năng |

**Điều chỉnh quan trọng so với ý tưởng ban đầu:** Parse source Java và phân giải symbol thuộc `java-indexer`; không giả định Python trực tiếp phân giải ngữ nghĩa Java. Python gọi Java indexer dưới dạng tiến trình con có kiểm soát hoặc dịch vụ nội bộ. Với MVP, ưu tiên worker gọi Java CLI có timeout và đầu ra JSON máy đọc được. Chỉ thêm microservice qua mạng khi có nhu cầu cụ thể.

### 3.2 Luồng logic

```mermaid
flowchart TD
  GH[Webhook PR GitHub] --> API[API Spring Boot]
  API -->|xác minh HMAC, lưu event + run| PG[(PostgreSQL)]
  API -->|transactional outbox| OUT[Tiến trình publish outbox]
  OUT --> MQ[(RabbitMQ)]
  MQ --> WORK[Worker phân tích Python]
  WORK --> FETCH[Snapshot Git có giới hạn]
  FETCH --> INDEX[Java indexer: AST + phân giải symbol]
  INDEX --> GRAPH[Đồ thị + duyệt tác động]
  GRAPH --> RULES[Quy tắc rủi ro xác định]
  RULES --> LLM[LLM tùy chọn: giải thích + đề xuất test]
  LLM --> EVID[Kiểm tra + gắn bằng chứng]
  EVID --> PG
  WORK -. P1 và allowlist rõ ràng .-> TEST[Runner test cô lập]
  TEST --> PG
  API --> CHECKS[GitHub Checks / dashboard]
  PG --> API
```

### 3.3 Quy tắc về độ tin cậy

- Webhook đầu vào: xác minh chữ ký trên **raw request body** bằng HMAC-SHA256, so sánh trong thời gian hằng. Giữ delivery ID gốc để khử trùng lặp. Từ chối payload/chữ ký sai và giới hạn loại event/action được chấp nhận.
- Lưu webhook delivery, run và outbox event trong **một transaction database**. Publisher gửi event sang RabbitMQ rồi đánh dấu đã publish. Consumer xử lý theo cơ chế at-least-once; **bắt buộc idempotent**.
- Định danh phân tích: `(repository_id, pr_number, head_sha, base_sha, analyzer_config_hash)`; event tương đương lặp lại không được tạo công việc trùng.
- Run và findings bất biến theo snapshot commit; head mới nhất của PR có thể đổi khi run còn chạy. Đánh dấu run cũ `SUPERSEDED` hoặc hiển thị như lịch sử; không công bố kết quả cũ là hiện tại.
- Chỉ acknowledgment message sau khi hoàn tất/chuyển trạng thái đã được lưu bền vững. Retry lỗi tạm thời với backoff có giới hạn; lỗi vĩnh viễn đi DLQ.
- Database là nguồn chuẩn về trạng thái job, không phải Redis hoặc RabbitMQ.
- Không clone hoặc scan không giới hạn. Đặt trần dung lượng repository, số file, số dòng thay đổi và thời gian phân tích.

## 4. Mô hình nghiệp vụ và schema database

Tất cả ID chính dùng UUID, trừ ID nhà cung cấp bên ngoài cần `BIGINT`. Tất cả timestamp dùng `TIMESTAMPTZ` theo UTC. Ưu tiên Flyway migration và constraint tường minh. Enum có thể lưu dạng chuỗi kèm check constraint để dễ migration.

### 4.1 Bảng và cột thiết yếu

**`users`**: `id PK`, `github_user_id UNIQUE`, `login`, `created_at`, `updated_at`.

**`github_installations`**: `id PK`, `github_installation_id BIGINT UNIQUE`, `account_login`, `created_at`, `updated_at`.

**`repositories`**: `id PK`, `github_repo_id BIGINT UNIQUE`, `installation_id FK`, `owner_user_id FK NULL`, `full_name`, `default_branch`, `active`, `created_at`, `updated_at`.

**`pull_requests`**: `id PK`, `repository_id FK`, `pr_number`, `title`, `state`, `latest_head_sha`, `latest_base_sha`, `updated_at`, `UNIQUE(repository_id, pr_number)`.

**`webhook_deliveries`**: `id PK`, `github_delivery_id UNIQUE`, `event_type`, `action`, `received_at`, `processing_status`, `error_code NULL`. Mặc định tránh giữ toàn bộ body thô có thể chứa secrets/thông tin nhận dạng cá nhân.

**`analysis_runs`**: `id PK`, `pull_request_id FK`, `base_sha`, `head_sha`, `analyzer_config_hash`, `status` (`QUEUED`, `RUNNING`, `COMPLETED`, `PARTIAL`, `FAILED`, `SUPERSEDED`), `risk_score SMALLINT NULL`, `risk_level NULL`, `scoring_version`, `started_at`, `completed_at`, `error_code`, `error_message_sanitized`, `created_at`; khóa duy nhất khử trùng lặp theo PR/base/head/config.

**`outbox_events`**: `id PK`, `aggregate_type`, `aggregate_id`, `event_type`, `payload JSONB`, `created_at`, `published_at NULL`, `attempts`; có index cho event chưa publish.

**`code_changes`**: `id PK`, `analysis_run_id FK`, `file_path`, `change_type` (`ADD`, `MODIFY`, `DELETE`, `RENAME`), `symbol_key NULL`, `symbol_type NULL`, `old_signature NULL`, `new_signature NULL`, `start_line NULL`, `end_line NULL`, `resolution_status`.

**`graph_nodes`**: `id PK`, `analysis_run_id FK`, `symbol_key`, `node_type` (`METHOD`, `CLASS`, `ENTRYPOINT`, `TEST`), `file_path`, `metadata JSONB`; duy nhất theo `(analysis_run_id, symbol_key)`.

**`graph_edges`**: `id PK`, `analysis_run_id FK`, `source_node_id FK`, `target_node_id FK`, `edge_type` (`CALLS`, `CONTAINS`, `TESTS`, `DEPENDS_ON`), `resolution_status` (`RESOLVED`, `POSSIBLE`), `metadata JSONB`; xác minh cả hai node thuộc cùng run.

**`findings`**: `id PK`, `analysis_run_id FK`, `rule_id NULL`, `title`, `description`, `severity` (`INFO`, `LOW`, `MEDIUM`, `HIGH`, `CRITICAL`), `confidence_label` (`LOW`, `MEDIUM`, `HIGH`), `verification_status` (`HYPOTHESIS`, `STATIC_SUPPORTED`, `TEST_SUPPORTED`, `DISPROVED`, `UNKNOWN`), `file_path NULL`, `line_start NULL`, `line_end NULL`, `source` (`RULE`, `LLM`, `COMBINED`), `created_at`.

**`evidence`**: `id PK`, `finding_id FK`, `evidence_type` (`DIFF`, `GRAPH_PATH`, `STATIC_RULE`, `TEST_RESULT`, `LLM_RATIONALE`), `source_ref`, `payload JSONB`, `created_at`. Phân biệt suy luận với bằng chứng được máy kiểm chứng.

**`test_executions`**: `id PK`, `analysis_run_id FK`, `test_identifier`, `status` (`PASS`, `FAIL`, `ERROR`, `TIMEOUT`, `SKIPPED`), `duration_ms`, `exit_code NULL`, `log_excerpt_sanitized`, `runner_image_digest`, `created_at`.

**`finding_feedback`**: `id PK`, `finding_id FK`, `user_id FK`, `decision`, `comment NULL`, `created_at`; giữ lịch sử phục vụ kiểm toán, không âm thầm ghi đè.

**`llm_invocations`**: `id PK`, `analysis_run_id FK`, `provider`, `model_id`, `prompt_version`, `input_tokens NULL`, `output_tokens NULL`, `latency_ms`, `status`, `estimated_cost_usd NULL`, `created_at`. Không lưu credentials hoặc toàn bộ nội dung repository riêng tư trong log.

### 4.2 Index và tính nhất quán

- `analysis_runs(pull_request_id, created_at DESC)`; khóa duy nhất để khử trùng lặp.
- `findings(analysis_run_id, severity)`.
- `graph_edges(analysis_run_id, source_node_id)` và `(analysis_run_id, target_node_id)`.
- `code_changes(analysis_run_id, file_path)`.
- `outbox_events(published_at, created_at)` là partial index cho các event chưa publish.
- Bảo vệ tính nhất quán khóa ngoại của đồ thị bằng khóa ghép hoặc xác minh trong transaction có kiểm soát; không chỉ kiểm tra ở UI.
- Có test migration; không để Hibernate âm thầm tạo bảng production.

## 5. API công khai v1

API ứng dụng nằm dưới `/api/v1`. Lỗi dùng cấu trúc thống nhất gồm `code`, `message`, `correlationId`; endpoint danh sách phải phân trang. Truy cập production cần phân quyền. Chế độ phát triển MVP có thể dùng một người dùng test với cờ được ghi rõ; không triển khai công khai khi chưa xác thực.

| Phương thức | Endpoint | Hành vi |
|---|---|---|
| `POST` | `/webhooks/github` | Tiếp nhận nội bộ event GitHub có chữ ký; không dùng xác thực người dùng thông thường, **bắt buộc HMAC** |
| `GET` | `/api/v1/repositories` | Danh sách repository người dùng có quyền |
| `GET` | `/api/v1/repositories/{repoId}/pulls` | Danh sách PR có phân trang |
| `GET` | `/api/v1/pulls/{prId}` | Metadata PR và phân tích mới nhất |
| `POST` | `/api/v1/pulls/{prId}/analyses` | Lên lịch phân tích, có ngữ nghĩa idempotent; trả `202 Accepted` |
| `GET` | `/api/v1/analyses/{runId}` | Trạng thái run, rủi ro và tóm tắt |
| `GET` | `/api/v1/analyses/{runId}/changes` | Các symbol thay đổi |
| `GET` | `/api/v1/analyses/{runId}/impact` | Đồ thị symbol chịu tác động và tham chiếu chưa phân giải |
| `GET` | `/api/v1/analyses/{runId}/findings` | Findings kèm bằng chứng, có phân trang |
| `GET` | `/api/v1/analyses/{runId}/tests` | Kết quả chọn/chạy test |
| `POST` | `/api/v1/findings/{findingId}/feedback` | Phản hồi, yêu cầu người dùng có quyền |
| `GET` | `/actuator/health` | Health nội bộ, được bảo vệ trong production |

**Ví dụ `GET /api/v1/analyses/{runId}`** dưới đây chỉ minh họa, không phải kết quả đã quan sát:

```json
{
  "id": "e559a2f1-c585-47a5-b633-7cc4cf32e830",
  "headSha": "a1b2c3d",
  "baseSha": "d4e5f6a",
  "status": "COMPLETED",
  "risk": {
    "score": 72,
    "level": "HIGH",
    "scoringVersion": "heuristic-v1",
    "components": {"impact": 0.8, "complexity": 0.6, "testRisk": 0.8, "staticSeverity": 0.6}
  },
  "summary": {"changedSymbols": 3, "potentiallyImpactedSymbols": 12, "unresolvedReferences": 2, "findings": 4, "testSupportedFindings": 1}
}
```

Bảo mật: backend lọc mọi repository, PR, run và finding theo quyền GitHub installation/repository của người dùng. Không dùng việc ẩn nút trên UI thay cho phân quyền.

## 6. Thuật toán phân tích MVP

### 6.1 Đầu vào và contract đầu ra

Đầu vào: định danh repository, base/head SHA, số PR, phiên bản cấu hình phân tích và đường dẫn được phép. Đầu ra: `AnalysisArtifact` có phiên bản, gồm symbol thay đổi, node/cạnh đồ thị, lời gọi chưa phân giải, symbol có thể chịu tác động, ứng viên rủi ro xác định và cảnh báo xử lý. Mọi artifact phải có source SHA và phiên bản phân tích.

### 6.2 Xử lý repository và diff

- Xác định base/head SHA của PR qua GitHub API có xác thực, lấy đúng commit bất biến và kiểm tra head khớp giá trị dự kiến.
- Chỉ lấy file Java và `pom.xml` liên quan; bỏ đầu ra sinh tự động/build như `target`, file nhị phân, thư mục vendor và symlink trỏ ra ngoài workspace.
- Thu thập dòng thay đổi và thao tác đổi tên; parse bản trước/sau để ánh xạ khoảng dòng thay đổi tới symbol thực tế.
- Ghi lỗi parse thành kết quả một phần, không giả thành kết quả rỗng thành công.

### 6.3 Lập chỉ mục Java

Dùng JavaParser AST và Symbol Solver với các source root và thông tin kiểu sẵn có. Định nghĩa method key ổn định là `package.Class#method(parameterType1,parameterType2)`, kèm constructor (`<init>`), không chỉ dùng tên method. Fixture phải hỗ trợ overload, import và lớp lồng nhau. Khi không phân giải được lời gọi, xuất `UNKNOWN`/`POSSIBLE` và lưu lý do. **Không giả định đã phân giải đầy đủ dynamic dispatch, reflection, proxy hoặc DI.**

### 6.4 Mô hình đồ thị và cách duyệt

Định nghĩa cạnh `caller --CALLS--> callee`. Tìm tác động có thể xảy ra từ method thay đổi bằng cách duyệt cạnh `CALLS` đi vào/đảo chiều với BFS có giới hạn; độ sâu tối đa cấu hình được, mặc định 3. Loại node trùng và phát hiện chu trình. Không diễn đạt `potentiallyImpacted` thành chắc chắn bị lỗi. Ánh xạ điểm vào từ annotation Spring MVC được tìm thấy đáng tin cậy và method endpoint cụ thể; ghi độ bất định khi gặp composed/meta annotation.

### 6.5 Cơ sở chấm điểm rủi ro xác định

Công thức đề xuất là giả thuyết, cần hiệu chỉnh sau:

`risk = round(100 * (0.30 * I + 0.25 * C + 0.25 * T + 0.20 * S))`, giới hạn trong `0..100`.

- `I`: độ rộng tác động phân giải được, đã chuẩn hóa.
- `C`: độ phức tạp thay đổi đã chuẩn hóa và có giới hạn, chẳng hạn số symbol/nhánh thay đổi.
- `T`: bằng chứng thiếu hoặc thất bại ở test liên quan; không coi không khám phá được test là bằng chứng không có test.
- `S`: mức nghiêm trọng của tín hiệu phân tích tĩnh đã chuẩn hóa.

Duy trì `scoringVersion`, hiển thị từng thành phần và không coi điểm là xác suất đã hiệu chỉnh. Mọi thành phần chưa có dữ liệu cần chính sách rõ ràng, ví dụ phân bổ lại trọng số cho thành phần đã biết hoặc đánh dấu điểm chưa đầy đủ. Chọn và ghi chính sách này trong ADR.

### 6.6 Tích hợp LLM

LLM là **trợ lý suy luận và giải thích**; bộ parse, bộ thực thi và nguồn dữ liệu chuẩn vẫn do các thành phần xác định đảm nhiệm. Cấp ngữ cảnh có giới hạn và đã che thông tin nhạy cảm: symbol thay đổi, diff cắt ngắn, đường đi đồ thị liên quan, findings tĩnh và test liên quan. Dùng schema đầu ra có cấu trúc nghiêm ngặt gồm `title`, `hypothesis`, `affectedSymbols`, `suggestedTests`, `supportingRefs`, `limitations`, `confidenceLabel`. Đối chiếu mọi tham chiếu symbol/file/dòng với artifact thật, từ chối tham chiếu bịa. Khi gọi model thất bại, hệ thống vẫn tạo được báo cáo từ logic xác định. Ghi phiên bản prompt/model, token, độ trễ và chi phí. Dùng cấu hình xác định hoặc temperature thấp nếu được hỗ trợ; không coi độ tự tin của model là xác suất đã hiệu chỉnh.

### 6.7 Mức bằng chứng và xác minh

- `HYPOTHESIS`: heuristic/LLM đề xuất, chưa được đối chiếu chứng thực.
- `STATIC_SUPPORTED`: có quy tắc tĩnh tái lập được hoặc dữ kiện đồ thị hỗ trợ; chưa chứng minh lỗi runtime.
- `TEST_SUPPORTED`: test thể hiện lỗi được nêu **và có quan hệ truy vết được với thay đổi**; một test thất bại ngẫu nhiên không chứng minh quan hệ nhân quả.
- `DISPROVED`: xác minh trong phạm vi phù hợp bác bỏ giả thuyết cụ thể, không chứng minh toàn bộ code không có lỗi.
- `UNKNOWN`: phân giải hoặc thực thi đang bị chặn.

Mọi finding có tham chiếu bằng chứng và giới hạn. Báo cáo phải phân biệt “test chưa chạy” với “test đã pass”.

## 7. Thực thi test an toàn — P1, ban đầu tắt

**Giai đoạn phát triển ban đầu không được chạy code GitHub tùy ý.** Trước hết triển khai đề xuất chọn test và runner giả lập. Về sau chỉ bật thực thi **cho repository fixture do mình sở hữu/trong allowlist**, trên worker/VM cô lập riêng, không có credentials production hoặc Docker socket của host. Dùng runtime rootless hoặc ranh giới cô lập phù hợp, người dùng không phải root, không bật privileged, tắt mạng khi thực thi, filesystem chỉ đọc trừ workspace tạm được kiểm soát, seccomp/AppArmor mặc định, giới hạn tài nguyên/thời gian/PID và giới hạn artifact/log. Cài trước dependency đã kiểm tra vào image được kiểm soát. Build/plugin Maven có thể thực thi code tùy ý; không được coi phân giải dependency/build là vô hại. Các biện pháp này giảm rủi ro; chỉ dùng container chưa bảo đảm an toàn. Nếu không có môi trường cô lập phù hợp, giữ xác minh runtime ở trạng thái tắt và đánh dấu test `SKIPPED`.

## 8. Bảo mật, riêng tư và kiểm soát lạm dụng

- GitHub App dùng quyền tối thiểu: đọc metadata, contents và pull requests; chỉ cấp checks write khi bật công bố check. Xin token theo installation; không lưu token vào database/log.
- Xác minh GitHub webhook HMAC-SHA256 trên raw body bằng secret cấu hình và so sánh thời gian hằng; xác thực ngữ cảnh người gửi qua installation/repository ID.
- Phân quyền theo repository trên mọi API người dùng; ngăn IDOR.
- Coi file repository, tiêu đề/mô tả PR, bình luận và code comment là **dữ liệu** không tin cậy. Không để prompt injection ghi đè quyền hệ thống/công cụ.
- Che secrets đã phát hiện trước khi gọi LLM; cho phép `LLM_ENABLED=false` để không tiết lộ dữ liệu ra ngoài; ghi rõ cách nhà cung cấp model thứ ba xử lý dữ liệu.
- Giới hạn dung lượng repository, số file thay đổi, node/cạnh đồ thị, token LLM, mức đồng thời queue, kích thước request và thời hạn thực thi.
- Không ghép lệnh shell tùy ý từ đầu ra LLM hoặc đầu vào người dùng.
- Tách credentials giữa dịch vụ webhook, phân tích và worker chạy test; không mount Docker socket host vào worker tùy ý.
- Ghi nhật ký kiểm toán các chuyển trạng thái quan trọng và loại thông tin nhạy cảm khỏi phản hồi lỗi.

## 9. Chiến lược kiểm thử và đánh giá

### 9.1 Tháp kiểm thử

- **Unit:** trích xuất symbol khi parse, duyệt đồ thị, chấm điểm rủi ro, xác minh payload, phân quyền và logic nghiệp vụ thuần.
- **Integration:** migration/repository PostgreSQL, tính idempotent của outbox/consumer RabbitMQ, GitHub API client với phản hồi giả lập và worker Python dùng artifact fixture cố định.
- **Contract:** JSON Schema giữa backend và indexer/worker Python, tương thích phiên bản.
- **E2E:** PR GitHub mẫu được kiểm soát từ mở PR → event → run → báo cáo; synchronize PR lần tiếp theo tạo run mới; delivery lặp không tạo run trùng.
- **Bảo mật:** HMAC sai, truy cập repository không có quyền, đường dẫn độc hại, fixture prompt injection, đầu vào quá lớn và bảo đảm không vượt qua được cờ bật thực thi test.

### 9.2 Benchmark

Xây dựng 50–100 trường hợp đã gắn nhãn **là mục tiêu**, không giả định bộ dữ liệu đã tồn tại. Bao gồm dự án fixture Java có symbol thay đổi, cạnh, caller chịu tác động, test liên quan, lỗi thật và thay đổi không gây lỗi đã biết. Chia tập đánh giá trước khi tinh chỉnh prompt/quy tắc và giữ một tập kiểm tra riêng không dùng để tinh chỉnh. Các phương án cơ sở:

- A: diff + quy tắc phân tích tĩnh xác định.
- B: phương án A + phân tích tác động qua đồ thị.
- C: phương án B + LLM giải thích/đề xuất test + xác minh khi đủ điều kiện.

Đo precision/recall/F1 về tác động tới method/điểm vào; precision/recall/false positive của findings; recall khi chọn test; tỷ lệ khẳng định không có bằng chứng; độ trễ p50/p95; lượng token; chi phí ước tính; tỷ lệ thành công/thất bại. Theo dõi theo phiên bản dataset, commit và phiên bản prompt. Mục tiêu tạm thời: impact recall ≥85% và selected-test recall ≥80% trên tập con fixture được hỗ trợ; p95 ≤120 giây trong môi trường đo PR nhỏ đã định nghĩa; coverage test phần lõi ≥80%. **Báo cáo số đo thật kể cả khi thấp hơn mục tiêu.**

### 9.3 Giới hạn vận hành

Một PR nhỏ dùng cho đo lặp lại có thể gồm: ≤10 file Java thay đổi, ≤500 dòng thay đổi, tổng source Java ≤50.000 dòng, dependency đã chuẩn bị sẵn và máy đo được mô tả cụ thể. Đây là **định nghĩa benchmark cần hoàn thiện**, không phải cam kết hiệu năng cố định. Khi triển khai phải chọn timeout và giới hạn kích thước đầu vào rõ ràng.

## 10. Lộ trình bàn giao — 16 tuần

| Giai đoạn | Tuần | Sản phẩm bàn giao | Tiêu chí kết thúc |
|---|---|---|---|
| 1. Nền tảng | 1–2 | Khung repository, Spring Boot, PostgreSQL/Flyway, GitHub App webhook, khung outbox/RabbitMQ | Event có chữ ký hợp lệ tạo một job đã lưu; bản lặp không tạo thêm công việc |
| 2. Lập chỉ mục Java | 3–4 | Java indexer, ánh xạ thay đổi tới symbol, bộ fixture | Symbol ID ổn định, fixture cho đầu ra dự kiến, lỗi được thể hiện rõ |
| 3. Đồ thị/tác động | 5–6 | Lưu đồ thị, BFS đảo chiều, điểm vào chịu tác động | Pass fixture đồ thị có đáp án chuẩn, xử lý chu trình/overload |
| 4. Rủi ro + AI | 7–8 | Heuristic cơ sở, bằng chứng, LLM giải thích tùy chọn có kiểm tra, API báo cáo chỉ đọc | Có luồng PR → báo cáo hoàn chỉnh đầu tiên |
| 5. Test | 9–10 | Chọn test và runner xác minh an toàn cho fixture sở hữu | Không chạy test khi thiếu allowlist/cờ bật; lưu trạng thái |
| 6. Trải nghiệm | 11–12 | Báo cáo/dashboard React, GitHub Checks và phản hồi | Demo xuyên suốt trên GitHub |
| 7. Gia cố | 13–14 | Benchmark đánh giá, telemetry, test độ phục hồi và bảo mật | Tái lập được so sánh phương án cơ sở, ghi rõ giới hạn |
| 8. Portfolio | 15–16 | CI/CD, triển khai, README, ADR, demo và báo cáo hiệu năng | Lập trình viên khác build, chạy và hiểu được dự án |

Nếu Giai đoạn 4 chậm, **hoãn mở rộng UI/runner thuộc P1**; vẫn duy trì kiểm thử và nền tảng. Ưu tiên một luồng chức năng hẹp nhưng hoàn chỉnh trước khi mở rộng nhiều tính năng rời rạc.

## 11. Cấu trúc repository

```text
codescope-ai/
├── AGENTS.md
├── README.md
├── .env.example
├── .gitignore
├── backend/                    # Backend lõi Java Spring Boot
│   ├── pom.xml
│   └── src/
├── java-indexer/               # CLI/thư viện JavaParser + Symbol Solver
│   ├── pom.xml
│   └── src/
├── analyzer/                   # Python API + worker + graph/risk/llm
│   ├── pyproject.toml
│   ├── app/
│   │   ├── api/
│   │   ├── worker/
│   │   ├── indexing/
│   │   ├── graph/
│   │   ├── risk/
│   │   ├── llm/
│   │   └── contracts/
│   └── tests/
├── frontend/                   # React + TypeScript, thuộc P1
├── contracts/                  # JSON Schema có phiên bản giữa các dịch vụ
├── benchmark/                  # fixtures/ground_truth/evaluation
├── infrastructure/             # Compose, Dockerfile, metrics, chính sách sandbox
├── docs/
│   ├── adr/
│   ├── architecture/
│   ├── api/
│   ├── security/
│   └── evaluation/
├── .github/workflows/
└── compose.yaml
```

### Nguyên tắc phát triển

- Tổ chức backend theo module nghiệp vụ (`github`, `repository`, `pullrequest`, `analysis`, `findings`, `auth`), tránh các nhóm `controller/service/repository` tổng quát quá lớn.
- Cấu hình bằng biến môi trường; không hardcode secrets. `.env.example` chỉ chứa giá trị mẫu.
- Có `make` target hoặc script cho `dev-up`, `test`, `lint`, `migrate`, `dev-down`; chấp nhận phương án tương đương chạy được trên Windows.
- Dùng OpenAPI cho Java REST và JSON Schema có phiên bản tại ranh giới artifact Java↔Python.
- Ưu tiên hàm đơn giản, có thể kiểm thử độc lập. Không trả thành công giả hoặc âm thầm nuốt exception.
- Đặt mọi tích hợp bên ngoài sau interface để có adapter giả lập local.

## 12. Kế hoạch chi tiết Giai đoạn 1 — công việc lập trình đầu tiên

### Story 1 — Khung dự án

Tạo thư mục monorepo, `README.md`, `AGENTS.md`, `.env.example`, `.gitignore`, `compose.yaml`; Maven module cho `backend` và `java-indexer`, trong đó indexer có thể chỉ dành sẵn đến Giai đoạn 2; Python `pyproject.toml`, health endpoint/worker cơ bản và schema tối thiểu trong `contracts/`. Chọn dependency stable đang được hỗ trợ và ghi phiên bản thực tế đã resolve; không mặc định dùng phiên bản được nhắc trong bản mô tả này.

**Nghiệm thu:** `docker compose config` thành công; backend build được và đã chạy lint/tests Python; không commit secrets.

### Story 2 — Nền tảng database

Thiết lập PostgreSQL/Flyway; tạo `repositories`, `pull_requests`, `webhook_deliveries`, `analysis_runs`, `outbox_events` và `github_installations` tối thiểu; bổ sung constraint và kiểm thử migration. Hoãn `graph_*`, `findings` và các bảng khác đến đúng giai đoạn, vẫn giữ schema mục tiêu trong đặc tả.

**Nghiệm thu:** database sạch tự migration; chạy lại migration an toàn; có test constraint ngăn PR/run trùng.

### Story 3 — Webhook có chữ ký

Triển khai `POST /webhooks/github` dùng raw body; xác minh header HMAC SHA-256 bằng so sánh thời gian hằng; parse loại event và action, chỉ xử lý `pull_request` với `opened|reopened|synchronize`; từ chối chữ ký sai; khử trùng lặp theo `X-GitHub-Delivery`. Lưu tham chiếu installation/repository đáng tin cậy từ event đã kiểm tra, không mặc định coi trường tùy ý trong payload là quyền truy cập.

**Nghiệm thu:** webhook fixture hợp lệ chỉ được lưu một lần; từ chối chữ ký sai/thiếu; delivery lặp không tạo thêm run.

### Story 4 — Xếp hàng trong transaction

Khi chấp nhận PR webhook, upsert repository/PR và tạo run theo định danh commit với trạng thái `QUEUED`, đồng thời tạo outbox event trong cùng transaction. Publisher gửi message `AnalysisRequestedV1` có phiên bản sang RabbitMQ. Ban đầu Python worker có thể nhận và acknowledgment bằng kết quả hoàn tất giả lập xác định, phải gắn nhãn `STUB` và không được thể hiện như phân tích thật.

**Nghiệm thu:** delivery/event lặp chỉ tạo một run; khi broker không truy cập được vẫn giữ outbox và publish sau phục hồi; worker log correlation ID.

### Story 5 — API trạng thái và kiểm thử

Triển khai `GET /api/v1/analyses/{runId}` có xác thực hoặc chế độ phát triển chỉ local được ghi rõ; health endpoint và correlation ID. Bổ sung JUnit tests, pytest Python, integration tests PostgreSQL/RabbitMQ với Testcontainers nếu phù hợp, và fixture GitHub API/webhook.

**Nghiệm thu:** tái lập được demo bằng curl và webhook local có chữ ký; các kiểm tra chất lượng code pass.

### Definition of Done cho Giai đoạn 1

- Có hướng dẫn thiết lập Windows + WSL2/Docker và Linux; luồng giả lập local không cần API key bên ngoài.
- Từ checkout sạch: cấu hình `.env`, chạy Compose/migration, gửi fixture webhook có chữ ký và truy vấn một analysis run `QUEUED`/`STUB_COMPLETED`.
- Test chữ ký sai, delivery lặp, rollback database và phục hồi queue đều pass.
- Có ít nhất một ADR kiến trúc và CI workflow chạy test backend/analyzer.
- Giai đoạn 1 không thực thi code từ xa hoặc gọi LLM thật.

## 13. Quy ước lập trình và phối hợp với Codex

**Thỏa thuận làm việc**

1. Trước mỗi giai đoạn, Codex đọc file này và `AGENTS.md`, kiểm tra repository, trình bày kế hoạch ngắn cùng các file sẽ thay đổi.
2. Làm theo từng luồng chức năng nhỏ; không triển khai nhiều giai đoạn trong một thay đổi chưa được review.
3. Định nghĩa contract và test trước khi có thể; triển khai, chạy test tập trung rồi mới chạy integration tests.
4. Sau thay đổi, báo cáo chính xác lệnh đã chạy, kết quả, file đổi, rủi ro còn lại và công việc nhỏ nhất tiếp theo. Chỉ nói đã chạy test khi thực sự thực hiện.
5. Không thêm framework AI agent, vector database, Neo4j, Kubernetes hoặc dịch vụ bổ sung khi chưa chứng minh nhu cầu cụ thể và đề xuất ADR.
6. Nếu tính năng yêu cầu thực thi không an toàn hoặc thiếu quyền, triển khai interface/mock và giải thích giới hạn; không vượt qua ranh giới bảo mật.
7. Ghi quyết định kỹ thuật và thay đổi không tương thích vào tài liệu; không âm thầm đổi schema/API.
8. Tài liệu cũ và tài liệu tạo về sau viết bằng tiếng Việt. Các file README, kể cả trong thư mục con, giữ bằng tiếng Anh. Code, identifiers, comments trong code, lệnh và contract máy đọc giữ tiếng Anh khi phù hợp; đầu ra công cụ làm bằng chứng giữ nguyên. Quy tắc ngôn ngữ này được cập nhật theo yêu cầu người dùng ngày 19/11/2026, không thay đổi phạm vi kỹ thuật.

**Yêu cầu Codex ban đầu, có thể sao chép để sử dụng:**

```text
Bạn là kỹ sư phần mềm cấp cao và đối tác triển khai CodeScope AI của tôi.
Đọc toàn bộ CODESCOPE_AI_PROJECT_SPEC.md và coi đó là thỏa thuận triển khai.
Chỉ bắt đầu Giai đoạn 1 (tuần 1–2). Chưa triển khai phân tích cú pháp code, LLM,
runner chạy test, frontend hoặc GitHub Checks.

Trước tiên, kiểm tra repository và đề xuất:
1) cấu trúc monorepo tối thiểu và phiên bản dependency được hỗ trợ cụ thể,
2) thiết kế Giai đoạn 1 với ranh giới transaction và contract outbox/event,
3) danh sách file cần tạo và các test nghiệm thu,
4) rủi ro, giả định và ADR cần thiết.

Sau đó triển khai từng bước luồng chức năng nhỏ nhất có thể chạy:
Spring Boot + PostgreSQL/Flyway + GitHub PR webhook có chữ ký + tạo run idempotent
+ transactional outbox + RabbitMQ + Python worker giả lập + API trạng thái phân tích.
Dùng fixture webhook giả lập; không yêu cầu credentials GitHub thật hoặc LLM API key.
Xác minh HMAC-SHA256 trên raw webhook body bằng so sánh thời gian hằng và kiểm tra
hành vi khi nhận delivery lặp.

Sau mỗi bước, chạy test phù hợp khi công cụ khả dụng và báo cáo lệnh/kết quả thật.
Giữ thay đổi đúng phạm vi; không nói kiểm tra chưa chạy đã pass.
```

## 14. Câu hỏi cần quyết định bằng ADR

1. Đăng nhập GitHub App OAuth hay bỏ qua bằng người dùng local duy nhất: **đề xuất chế độ chỉ dành cho phát triển trước**; production cần phân quyền thật và truy cập theo installation.
2. Java parser là CLI độc lập hay thư viện trong backend: **đề xuất Java CLI** thuộc `java-indexer`, do Python gọi với timeout nghiêm ngặt; ghi các đánh đổi.
3. Lấy source bằng Git archive/clone giới hạn có xác thực hay GitHub content/diff API: chọn theo nhu cầu snapshot bất biến, giới hạn dung lượng và rate limit.
4. Chính sách thiếu dữ liệu khi chấm rủi ro: nếu chưa chạy test hoặc phân giải đồ thị mới một phần, tránh điểm cao/thấp sai lệch và gắn nhãn điểm chưa đầy đủ.
5. Ngữ nghĩa giao message: dùng transactional outbox và consumer at-least-once; không hứa xử lý exactly-once.
6. Bảo mật runner: giữ tắt đến khi có môi trường cô lập riêng đã chứng minh an toàn.
7. Nhà cung cấp LLM: interface cấu hình được, API key tùy chọn; luồng xác định P0 không phụ thuộc API trả phí.

## 15. Tiêu chí thành công cho portfolio công khai

**Phải trình diễn được:** webhook PR GitHub thật hoặc mô phỏng local → job → thay đổi code → tác động đồ thị → findings xác định → suy luận LLM tùy chọn → báo cáo bằng chứng; demo xuyên suốt với fixture tái lập được; benchmark thực tế; giải thích kiến trúc; kiểm soát bảo mật; test/CI/tài liệu triển khai.

**Mục tiêu đo lường, chưa phải thành tích đã đạt:** impact recall ≥85% trên fixture được hỗ trợ; test-selection recall ≥80%; p95 phân tích PR nhỏ ≤120 giây trên phần cứng xác định; automated coverage của miền nghiệp vụ lõi ≥80%; test idempotency và replay đáng tin cậy. Công bố số liệu quan sát thật, ca thất bại, giới hạn và chi phí.

**Câu hỏi phỏng vấn có giá trị:** Vì sao dùng Java + Python? Vì sao không dùng toàn Python? Vì sao cần queue? Tránh xử lý lặp như thế nào? AST không cho biết điều gì? Tránh xác minh dương tính giả ra sao? Vì sao dùng PostgreSQL thay vì Neo4j? LLM ngừng hoạt động thì sao? Cô lập Maven thế nào? Đánh giá AI có thêm giá trị so với logic xác định bằng cách nào?

---

## 16. Nguồn tham khảo chính

- Xác minh chữ ký webhook GitHub: https://docs.github.com/en/webhooks/using-webhooks/validating-webhook-deliveries
- API GitHub Check Runs: https://docs.github.com/en/rest/checks/runs
- JavaParser + Symbol Solver: https://github.com/javaparser/javaparser
- Bảo mật Docker rootless: https://docs.docker.com/engine/security/rootless/
- Bảo mật Docker theo OWASP: https://cheatsheetseries.owasp.org/cheatsheets/Docker_Security_Cheat_Sheet.html

**Tài liệu là bản thiết kế chuẩn, không phải bằng chứng các tính năng đã được triển khai.**
