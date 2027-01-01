# Báo cáo bàn giao — Giai đoạn 2 đến 8

Ngày: 08–09/12/2026. Kế thừa Phase 1 (`phase-1-report.md`). Tài liệu cũ được coi là tham khảo; những chỗ đã sửa so với bản cũ được nêu ở mục "Sửa so với hiện trạng trước".

## Đối chiếu lộ trình đặc tả (§10)

| Giai đoạn | Tiêu chí kết thúc | Trạng thái | Bằng chứng |
|---|---|---|---|
| 1. Nền tảng | event hợp lệ tạo một job; bản lặp không tạo thêm | ✅ (từ trước, đã gia cố) | `WebhookIT` |
| 2. Lập chỉ mục Java | symbol ID ổn định, fixture có đầu ra dự kiến, lỗi thể hiện rõ | ✅ | `JavaIndexerTest` (13), ADR 0003 |
| 3. Đồ thị/tác động | fixture có đáp án, xử lý chu trình/overload | ✅ | `test_graph.py`, case `recursive-tiering`, `overload-specific-change` |
| 4. Rủi ro + AI | luồng PR → báo cáo hoàn chỉnh | ✅ (LLM tùy chọn, chưa gọi API thật) | smoke E2E 29 check, ADR 0004/0007 |
| 5. Test | không chạy test khi thiếu allowlist/cờ; lưu trạng thái | ⚠️ một phần: chọn test có; **runner chưa xây**, mọi test `SKIPPED`, DB/API từ chối kết quả "đã chạy" | `TEST_EXECUTION_DISABLED` trong `AnalysisLifecycleIT` |
| 6. Trải nghiệm | dashboard, GitHub Checks, phản hồi | ✅ UI + feedback; ⚠️ Checks chỉ kiểm với GitHub giả lập | `App.test.tsx`, `CheckRunPublisherTest`, `GitHubAppClientTest` |
| 7. Gia cố | so sánh phương án cơ sở, telemetry, test phục hồi/bảo mật | ✅ A vs B (C chưa chạy); metrics + alert; broker outage; IDOR; tarball độc hại | `benchmark-report.md`, `alerts.yml` |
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

Xem `docs/security/SECURITY.md` (rủi ro bảo mật), `benchmark-report.md` (độ chính xác), ADR 0003 (giới hạn phân giải Java), ADR 0005 (thứ tự webhook). Quan trọng nhất: chưa có đăng nhập production, chưa có runner test cô lập, bộ benchmark nhỏ và do chính dự án viết.

## Việc nhỏ nhất tiếp theo

1. Push lên GitHub theo `CI-CD.md` để có lần chạy CI/CD thật, chụp bằng chứng.
2. Tạo GitHub App thử nghiệm với một repo fixture riêng, bật `SOURCE_MODE=github` + `CHECKS_ENABLED=true` ở môi trường development.
3. ~~Mở rộng benchmark lên ≥ 50 case, thêm fixture thứ hai và tách tập kiểm tra~~ (31/12: 58 case, có holdout). Còn lại: fixture multi-module Maven + Spring DI, repo thật; thử bỏ tính bước dispatch vào độ sâu và đo trên holdout mới. (Cạnh đọc field: xong, 31/12.)
