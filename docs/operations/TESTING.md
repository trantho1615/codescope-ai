# Kiểm thử

## Tháp kiểm thử và số lượng (cập nhật 02/01/2027, đo trên máy phát triển Windows + Docker Desktop)

| Tầng | Bộ | Số test | Lệnh |
|---|---|---:|---|
| Unit Java | `java-indexer` (key ổn định, overload, nested, endpoint, override, record, hash bỏ qua format, truy cập field + hash từng field, shape hash, method reference, constructor rút gọn của record, khối khởi tạo, header class, parse lỗi, giới hạn, tất định, CLI) | 18 | `mvn -B verify` |
| Unit Java | backend (HMAC, payload, allowlist, JWT GitHub App, Check Run kể cả số test đã chạy, contract validator đọc mẫu do Python sinh, trace không mang nội dung exception) | 21 | `mvn -B verify` |
| Integration Java | PostgreSQL + RabbitMQ thật: khử trùng lặp đồng thời, supersede, rollback nguyên tử, broker sập rồi phục hồi, vòng đời start/result, event cũ, kết quả sai bị từ chối nguyên tử, test đã chạy lưu kèm baseline + digest, retry, IDOR, phân trang, feedback, nguồn `github-public` đúng hợp đồng, trace của webhook đi theo event tới RabbitMQ, PR quay lại head cũ, Check Run bị GitHub từ chối vĩnh viễn thì bị bỏ | 24 | `mvn -B verify -Pintegration` |
| Unit + integration Python | diff, đồ thị/BFS, rule, điểm v2, LLM (HTTP giả lập), giải nén tarball độc hại, worker (ack/DLQ/retry), indexer jar thật trên fixture, event do Java publish; runner: parse surefire (XML độc hại/quá cỡ, tham số hoá, nested), cấu hình sandbox từng cờ, timeout, dọn dẹp, API token/413/422/429, client, so với base; prompt injection trong repo không lọt vào prompt và không đổi được báo cáo; trace nối tiếp từ header AMQP, không chứa nội dung lỗi, tắt khi không cấu hình; GitHub từ chối token thì run thành `FAILED`; độ chính xác của từng rule, so với điểm rẽ nhánh, giữ bằng chứng mạnh khi cắt danh sách | 194 | `pytest` (coverage 94%, ngưỡng 80%) |
| Sandbox thật | Docker thật + image `test-sandbox`: fixture PASS, không có mạng (mở socket ra ngoài phải lỗi), timeout bị kill + không sót container/volume | 3 | `RUNNER_DOCKER_TESTS=true pytest -m docker` |
| Frontend | layout đồ thị, router, báo cáo run + feedback, thang điểm rủi ro và trạng thái run, kết quả test (badge, hồi quy, log thu gọn), tải thêm trang | 16 | `npm test` |
| Benchmark | 103 case có đáp án (17 `dev`, 44 `holdout`, 42 `holdout-2`), 3 fixture, phương án A vs B | 103 case | `python benchmark/run_benchmark.py` |
| E2E | stack container thật: webhook ký → outbox → RabbitMQ → worker → indexer → báo cáo → UI; tắt broker giữa chừng | 32 check | `python scripts/smoke.py --broker-outage` |
| E2E có runner | như trên, profile `runner` bật: `discount-body-change` làm hỏng `DiscountPolicyTest` → FAIL ở head, PASS ở base, `TEST_REGRESSION` mức `TEST_SUPPORTED`, có digest | 30 check | `RUNNER_ENABLED=true … python scripts/smoke.py` |
| Bảo mật image | Trivy, lỗ hổng CRITICAL có bản vá (CI), HIGH/CRITICAL (quét hàng tuần) | 4 image | CI job `images-e2e`, `security.yml` |

## Chạy toàn bộ trên máy

```powershell
.\scripts\dev.ps1 test        # Windows
```
```bash
bash scripts/dev.sh test       # Linux / WSL2
```

Integration test dùng schema `codescope_it` và vhost `codescope-it` riêng, chỉ xóa dữ liệu trong đó.

## Những gì cố ý KHÔNG được kiểm

- Test của repository chỉ chạy qua runner cô lập (ADR 0009), chỉ cho repo trong allowlist; mặc định tắt và khi đó mọi kết quả là `SKIPPED`. Benchmark vẫn chạy tĩnh (không thực thi test).
- Luồng `SOURCE_MODE=github` và Check Run được kiểm tự động với GitHub giả lập. Với GitHub App thật mới chạy tay một lần trên local (PR #59, 02/01/2027).
- Phương án C (có LLM) chỉ mới đo với model local; dịch vụ trả phí chưa gọi lần nào (cần API key). CI không gọi LLM.
- CI đã chạy trên GitHub và deploy development đã thành công trên self-hosted runner (09/12/2026); deploy production và rollback trên GitHub (không phải diễn tập cục bộ) chưa chạy.
- Giao diện đã được kiểm bằng trình duyệt ngày 09/12/2026 trên môi trường development đã deploy (repo → PR → báo cáo run, không có lỗi console); sau đó thay huy hiệu điểm/khung trạng thái có nền màu bằng chữ thường và thước đo 0–100 có vạch ngưỡng của ADR 0004 (màu chỉ dùng cho partial/failed và HIGH/CRITICAL), và đổi thanh thành phần rủi ro sang màu trung tính. Chưa có test tự động ở mức trình duyệt (E2E UI).
