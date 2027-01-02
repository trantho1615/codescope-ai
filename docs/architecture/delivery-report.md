# Báo cáo bàn giao — Giai đoạn 2 đến 8

Ngày: 08–09/12/2026. Kế thừa Phase 1 (`phase-1-report.md`). Tài liệu cũ được coi là tham khảo; những chỗ đã sửa so với bản cũ được nêu ở mục "Sửa so với hiện trạng trước".

## Đối chiếu lộ trình đặc tả (§10)

| Giai đoạn | Tiêu chí kết thúc | Trạng thái | Bằng chứng |
|---|---|---|---|
| 1. Nền tảng | event hợp lệ tạo một job; bản lặp không tạo thêm | ✅ (từ trước, đã gia cố) | `WebhookIT` |
| 2. Lập chỉ mục Java | symbol ID ổn định, fixture có đầu ra dự kiến, lỗi thể hiện rõ | ✅ | `JavaIndexerTest` (13), ADR 0003 |
| 3. Đồ thị/tác động | fixture có đáp án, xử lý chu trình/overload | ✅ | `test_graph.py`, case `recursive-tiering`, `overload-specific-change` |
| 4. Rủi ro + AI | luồng PR → báo cáo hoàn chỉnh | ✅ (LLM tùy chọn; đã chạy với model local, chưa gọi API trả phí) | smoke E2E 29 check, ADR 0004/0007 |
| 5. Test | không chạy test khi thiếu allowlist/cờ; lưu trạng thái | ✅ (01/01/2027) runner cô lập: tắt mặc định, chỉ repo trong allowlist, sandbox không mạng; so với base để tạo `TEST_REGRESSION`; test chưa chạy vẫn `SKIPPED` | ADR 0009, `test_sandbox*.py`, `test_execution.py`, `AnalysisLifecycleIT`, smoke có runner 27 check |
| 6. Trải nghiệm | dashboard, GitHub Checks, phản hồi | ✅ UI + feedback; Check Run thật trên PR #59 (local, 02/01/2027) | `App.test.tsx`, `CheckRunPublisherTest`, `GitHubAppClientTest` |
| 7. Gia cố | so sánh phương án cơ sở, telemetry, test phục hồi/bảo mật | ✅ A vs B, C đo với model local; metrics + alert; broker outage; IDOR; tarball độc hại | `benchmark-report.md`, `alerts.yml` |
| 8. Portfolio | CI/CD, triển khai, tài liệu | ✅ CI/CD viết xong, CD diễn tập cục bộ; ⚠️ **chưa chạy trên GitHub** (chưa có remote) | `CI-CD.md`, log diễn tập |

## Kiểm tra đã thực sự chạy (08–09/12/2026, Windows 11 + Docker Desktop 28.5)

| Lệnh | Kết quả |
|---|---|
| `mvn -B verify -Pintegration` | 11 indexer + 17 unit + 17 integration, 0 lỗi |
| `pytest` (CONTRACT_INTEGRATION=true) | 60 pass, 0 skip, coverage 88.95% |
| `npm run lint && npm run typecheck && npm test && npm run build` | 10 test pass, build OK |
| `ruff check` + `ruff format --check` | sạch |
| `python benchmark/run_benchmark.py` | 14/14 case đúng trạng thái/rule; impact recall 0.89, test recall 0.93, precision 1.00 (số liệu 08/12; xem cập nhật 31/12 bên dưới) |
| `docker compose build` + `up --wait` | 6 dịch vụ healthy |
| `scripts/smoke.py --broker-outage` | 29/29 check, chạy lại 2 lần liên tiếp vẫn xanh |
| Trivy (local) trên 3 image | 0 HIGH/CRITICAL có bản vá |
| Profile observability | Prometheus scrape 3/3 target `up`, 6 rule nạp, Grafana có dashboard |
| Diễn tập `scripts/deploy.sh` với registry cục bộ | deploy A thành công; B hỏng → tự rollback về A, exit 1 |

Cập nhật 09/12/2026: CI đã chạy trên GitHub (6 check xanh), deploy development thành công trên self-hosted runner (26 smoke check, tag `development-last-good`), UI đã kiểm bằng trình duyệt trên môi trường development.

Chưa chạy: deploy production; GitHub App thật; LLM thật; hướng dẫn trên host Linux thuần (runner chạy trong WSL2).

Cập nhật 31/12/2026 — benchmark mở rộng: thêm fixture `inventory-service` và 44 case **holdout** gán nhãn trước khi chạy (đáp án từ mô hình phụ thuộc viết tay `benchmark/labeling/inventory_labels.py`), tổng 58 case. `python benchmark/run_benchmark.py`: 58/58 đúng trạng thái/rule; trên holdout impact recall **0.79** (chưa đạt mục tiêu 0.85), test recall 0.88, endpoint recall 0.61, precision 1.00. Bỏ sót do độ sâu 3 (dispatch qua interface tốn một bước) và do đọc field không phải cạnh. Mặc định độ sâu giữ nguyên để holdout còn giá trị. Chi tiết: `benchmark-report.md`. `pytest` 63 pass; smoke 29/29.

Cập nhật 31/12/2026 — cạnh đọc field (indexer 0.3.0, analysis 0.3.0): holdout impact recall 0.80, endpoint 0.63, test 0.90, precision 1.00; mọi bỏ sót còn lại do độ sâu 3. `mvn verify` indexer 13 test; `pytest` 65 pass (coverage 89%).

Cập nhật 01/01/2027: thêm runner chạy test cô lập (ADR 0009, đặc tả §7 / P1-1).
- **Kiến trúc:** `test-runner` không giữ secret nào và gọi Docker qua `docker-socket-proxy`. Sandbox `test-sandbox` không có mạng, chạy Maven offline. Test FAIL được chạy lại trên base, rồi chấm điểm `heuristic-v2`.
- **Lệnh đã chạy trên Windows 11 + Docker Desktop, kèm kết quả:**
  - `mvn -B verify -Pintegration`: 13 indexer, 18 unit, 18 integration, 0 lỗi.
  - pytest: 122 pass, 3 skip (test Docker, chạy riêng), coverage 91%.
  - `RUNNER_DOCKER_TESTS=true pytest -m docker`: 3 pass (PASS, không mạng, timeout + dọn dẹp).
  - vitest: 15 pass. ruff, eslint, tsc, actionlint, hadolint đều sạch.
  - Benchmark: số liệu không đổi (chạy tĩnh).
  - Smoke trên DB mới: tắt runner 29/29 (kể cả mất broker), bật runner 27/27. `discount-body-change` làm `DiscountPolicyTest` FAIL ở head, PASS ở base, và được ghi `TEST_REGRESSION` mức `TEST_SUPPORTED`. Điểm 51 MEDIUM, `testRisk` 1.0, `complete=true`. Không còn container hay volume sandbox nào sót lại.
- **Sửa fixture:** pom của fixture trước đây không build được (thiếu JUnit, spring-web, micrometer), nên đã bổ sung. Nhãn và số liệu benchmark không đổi.
- **Chưa chạy:** CI/CD trên GitHub với runner, và bật runner ở môi trường development/production (cần biến `RUNNER_ENABLED`, secret `RUNNER_TOKEN`).

Cập nhật 02/01/2027: độ sâu tác động (ADR 0010), holdout mới và sửa lỗi triển khai.
- **Impact recall (đặc tả §9.2, §15):** thêm fixture `billing-service` (3 module Maven, DI kiểu Spring) và 42 case `holdout-2` gán nhãn trước. Lần chạy sạch đầu tiên đạt impact 0.81, endpoint 0.62, test 0.76, tức **chưa đạt** mục tiêu 0.85/0.80. Sau khi sửa 4 lỗi tìm được, cả 100 case đều đúng, nhưng trên dữ liệu đã thấy. Xem `benchmark-report.md`.
- **Độ trễ PR nhỏ (§9.3):** trung vị 71.4 s, lâu nhất 72.1 s (3 lần chạy) trên repo 52.560 dòng, 10 file đổi.
- **Prompt injection (§9.1):** thêm test với mã nguồn chứa chỉ dẫn độc hại trong comment, chuỗi, annotation và thân method. Không đoạn nào vào prompt; model có "nghe lời" cũng không đổi được điểm, trạng thái hay finding tĩnh.
- **Lỗi production phát hiện 02/01/2027:** RabbitMQ và Prometheus của v0.1.4 thoát mã 127 sau khi máy khởi động lại, vì cấu hình được mount từ thư mục checkout của runner trong WSL. Đã sửa bằng `compose.deploy.yaml` và một kiểm tra trong CI. Bản sửa **chưa lên production**; cách khôi phục tạm nằm trong RUNBOOK.
- **Backup trước deploy production** có thể bị bỏ qua âm thầm do `grep -q` với `pipefail`. Đã sửa.
- **Lệnh đã chạy (Windows 11 + Docker Desktop):**
  - `scripts/dev.ps1 test`: 15 indexer, 18 unit, 18 integration; pytest 130 pass, 3 skip (test Docker, chạy trong CI), coverage 91%; vitest 15; benchmark 100/100 đúng trạng thái và rule.
  - ruff, eslint, tsc, actionlint sạch; shellcheck `deploy.sh` sạch (3 cảnh báo cũ đã hết).
  - E2E trên project compose tạm, DB mới, dùng đúng `compose.deploy.yaml`, bật runner: smoke 27/27. Sau đó restart RabbitMQ, Prometheus, Grafana: cả ba và worker tự hồi phục, đủ 6 alert rule và dashboard.
- **Chưa chạy:** `deploy.sh` trên GitHub với cấu hình mới; rollback về bản cũ bằng cấu hình mới.

Cập nhật 02/01/2027 (tiếp): LLM hai cấu hình và PR thật.
- **LLM:** cấu hình `cloud` và `local`, chỉ cần điền model và API key (ADR 0007). Đã chạy thật với Ollama: 12/12 câu trả lời đúng hợp đồng. Giá trị thêm của model 7B là chưa thấy, xem `benchmark-report.md`.
- **PR thật:** `SOURCE_MODE=github-public` và `scripts/analyze_pr.py` đã phân tích PR #55, #57 của chính repo này.
- **Lỗi có sẵn đã sửa:** worker gặp lỗi hợp đồng để run kẹt `RUNNING` vĩnh viễn, nay thành `FAILED` và retry được; bật LLM cho PR đã phân tích trả lại kết quả cũ.
- **Đã chạy:** backend 18 unit + 20 integration; pytest 140 pass, 3 skip (test Docker), coverage 91%; benchmark 100/100; smoke fixture 26/26 (LLM và runner tắt); ruff, actionlint sạch.
- **Chưa chạy:** API LLM trả phí; GitHub App và Check Run thật; các biến mới trên môi trường deploy.

Cập nhật 02/01/2027 (tiếp): distributed tracing (ADR 0011).
- **Kết quả:** một trace duy nhất 11 span đi từ webhook qua outbox, RabbitMQ, worker tới lúc ghi kết quả, xem được trong Grafana. Ở fixture nhỏ, 2.6 trên 2.9 giây nằm ở hai bước index.
- **Lỗi có sẵn đã sửa:** khi GitHub từ chối cấp token (ví dụ sai khóa App), run kẹt `RUNNING` vĩnh viễn. Nay thành `FAILED` với mã `GITHUB_UNAVAILABLE` và retry được.
- **Đã chạy:** backend 19 unit + 20 integration; pytest 148 pass, 3 skip (test Docker), coverage 92%; benchmark 100 case; ruff, actionlint sạch. Trên project compose tạm dùng `compose.deploy.yaml`: smoke 26/26 (runner tắt), 4/4 target Prometheus `up`, truy vấn của bảng trace trên dashboard trả đủ dữ liệu, tắt Tempo thì backend và worker vẫn xử lý event.
- **Kiểm tra nội dung trace:** không có secret cấu hình, message hay stack trace của exception trong mọi span đã thu.
- **Chưa chạy:** trace của bước gọi LLM, bước chạy test trong sandbox và bước tạo Check Run trên stack thật; `deploy.sh` với Tempo trên GitHub.

Cập nhật 02/01/2027 (tiếp): GitHub App thật và một cảnh báo sai.
- **GitHub App thật, chạy trên máy local:** `scripts/analyze_pr.py 59` lấy source bằng installation token và tạo Check Run `neutral` với 7 chú thích trên PR #59, hết khoảng 9 giây, gửi thành công ngay lần đầu. App chỉ có quyền ghi Checks, còn lại chỉ đọc. Webhook do script gửi, chưa nhận trực tiếp từ GitHub. Chưa bật ở development/production.
- **Cảnh báo sai tìm được nhờ PR thật:** `INTERFACE_METHOD_ADDED` báo cả method của interface vừa tạo và method `private`. Đã sửa (analysis 0.5.1). Benchmark trước đó chỉ kiểm tra rule bắt buộc có mặt nên không bắt được, nay có thêm `absentFindings`.

Cập nhật 02/01/2027 (tiếp): rà soát toàn bộ theo đặc tả, analysis 0.6.0, indexer 0.5.0.
- **Smoke từng pass giả.** Smoke dùng số PR cố định, nên lần deploy thứ hai trên cùng DB nhận lại run cũ mà worker mới không phải làm gì. Nay mỗi lần dùng số PR mới và kiểm tra run được tạo mới. Chạy hai lần liên tiếp trên cùng DB: 29/29 cả hai lần, số run tăng từ 3 lên 6.
- **Sai kết quả phân tích:** so với `base.sha` thay vì điểm rẽ nhánh (ADR 0006); thay đổi ở route của class, constructor rút gọn, khối khởi tạo bị bỏ sót (ADR 0003); nhiều cảnh báo sai hoặc thiếu (ADR 0004); package tên `vendor`, `build` bị bỏ qua; test ném exception không được tính là hồi quy (ADR 0009).
- **Mất kết quả hoặc kẹt:** PR quay lại head cũ không được phân tích (ADR 0005); retry sau khi Check Run đã có trả HTTP 500; một Check Run bị từ chối vĩnh viễn được gửi lại mãi và làm chậm các sự kiện sau nó trong outbox (ADR 0006); lỗi ngoài dự kiến trong worker khiến event lặp mãi.
- **Bảo mật:** log của httpx có thể chứa token trong URL tải archive của repo riêng tư; tiêu đề finding cho phép chèn Markdown vào Check Run.
- **Giao diện:** repository, PR và finding chỉ hiện trang đầu, nay có nút tải thêm.
- **Đã chạy (Windows 11 + Docker Desktop):**
  - Indexer 18 test; backend 21 unit + 24 integration; pytest 194 pass, 4 skip, coverage 94%; vitest 16; ruff, eslint, tsc sạch; benchmark 103/103.
  - Bốn integration test mới của backend fail trên code cũ và pass trên code mới.
  - Project compose tạm với `compose.deploy.yaml`, image build từ code này (trừ một sửa nhỏ sau đó ở rule `INTERFACE_METHOD_ADDED`, đã có unit test): smoke 29/29 hai lần, 32/32 khi tắt broker giữa chừng; A → B → A qua webhook ký cho run A `COMPLETED`, attempt 2, B `SUPERSEDED`.
  - `promtool check rules`: 8 rule hợp lệ, gồm `CheckRunAbandoned`.
  - PR #58, #59, #60 của repo này có `base.sha` khác điểm rẽ nhánh; đã phân tích lại #59 và #60.
- **Đã deploy lên development trước đợt này:** PR #59 và #60.
- **Chưa chạy trên máy:** smoke có runner và sandbox thật với bản này (CI chạy trên PR); alert `CheckRunAbandoned` chưa từng kêu thật.
- **Giới hạn đã biết:** nếu worker chết hẳn (ví dụ hết bộ nhớ) khi đang xử lý, message được giao lại mà không có giới hạn số lần; độ phủ Java chưa đo (đặc tả §15); precision của finding chưa đo.

## Sửa so với hiện trạng trước (đã kiểm chứng là lỗi/thiếu sót thật)

- `/actuator/health` cũ luôn trả `UP` dù DB/broker chết → thay bằng Actuator liveness/readiness thật (DB + RabbitMQ), Prometheus metrics, healthcheck cho mọi container.
- Worker tìm `contracts/` bằng `parents[3]` (đúng do trùng hợp đường dẫn) → biến `CODESCOPE_CONTRACTS_DIR` + tìm ngược.
- Worker xử lý trong callback IOLoop → phân tích dài sẽ chặn heartbeat RabbitMQ → chuyển sang thread riêng.
- Regex tên repo chấp nhận `../x` (cả Java và schema) → siết lại, có test.
- RabbitMQ không cố định hostname → tạo lại container làm mất vhost/queue durable (phát hiện khi chạy lại integration test) → `hostname: rabbitmq`.
- Base image có CVE CRITICAL/HIGH đã có bản vá; `amqp-client` 5.30 và `guava` 33.6 có HIGH → vá.
- CI cũ chạy trên mọi push, 1 job, không build/scan image, không CD → pipeline đầy đủ (ADR 0008).
- Smoke không idempotent khi chạy lại (kịch bản outage dùng lại PR cũ) → PR ngẫu nhiên.
- nginx của UI phân giải `backend` một lần lúc khởi động → khi container backend được tạo lại (IP mới), `/api` trả 502 cho tới khi restart UI (phát hiện 31/12 khi smoke) → phân giải qua DNS của Docker theo từng request (`resolver 127.0.0.11`).

## Giới hạn còn lại

Xem `docs/security/SECURITY.md` (rủi ro bảo mật), `benchmark-report.md` (độ chính xác), ADR 0003 (giới hạn phân giải Java), ADR 0005 (thứ tự webhook). Quan trọng nhất: chưa có đăng nhập production, runner test chỉ cô lập ở mức container (ADR 0009), bộ benchmark nhỏ và do chính dự án viết.

## Việc nhỏ nhất tiếp theo

1. Push lên GitHub theo `CI-CD.md` để có lần chạy CI/CD thật, chụp bằng chứng.
2. Tạo GitHub App thử nghiệm với một repo fixture riêng, bật `SOURCE_MODE=github` + `CHECKS_ENABLED=true` ở môi trường development. Hướng dẫn từng bước: `docs/operations/SETUP.md`.
3. ~~Mở rộng benchmark lên ≥ 50 case, thêm fixture thứ hai và tách tập kiểm tra~~ (31/12: 58 case, có holdout). Còn lại: repo thật do người khác viết, gán nhãn độc lập. (Cạnh đọc field: xong, 31/12. Multi-module + Spring DI, dispatch miễn phí, holdout mới: xong, 02/01/2027.)
4. ~~Distributed tracing (đặc tả P1-6)~~ (02/01/2027, ADR 0011).
