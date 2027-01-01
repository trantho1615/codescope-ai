# Kiểm thử

## Tháp kiểm thử và số lượng (đo ngày 08–09/12/2026 trên máy phát triển Windows + Docker Desktop)

| Tầng | Bộ | Số test | Lệnh |
|---|---|---:|---|
| Unit Java | `java-indexer` (key ổn định, overload, nested, endpoint, override, record, hash bỏ qua format, truy cập field + hash từng field, parse lỗi, giới hạn, tất định, CLI) | 13 | `mvn -B verify` |
| Unit Java | backend (HMAC, payload, allowlist, JWT GitHub App, Check Run, contract validator đọc mẫu do Python sinh) | 17 | `mvn -B verify` |
| Integration Java | PostgreSQL + RabbitMQ thật: khử trùng lặp đồng thời, supersede, rollback nguyên tử, broker sập rồi phục hồi, vòng đời start/result, event cũ, kết quả sai bị từ chối nguyên tử, retry, IDOR, phân trang, feedback | 17 | `mvn -B verify -Pintegration` |
| Unit + integration Python | diff, đồ thị/BFS, rule, điểm, LLM (HTTP giả lập), giải nén tarball độc hại, worker (ack/DLQ/retry), indexer jar thật trên fixture, event do Java publish | 65 | `pytest` (coverage 89%, ngưỡng 80%) |
| Frontend | layout đồ thị, router, báo cáo run + feedback, thang điểm rủi ro và trạng thái run | 10 | `npm test` |
| Benchmark | 58 case có đáp án (14 `dev`, 44 `holdout`), 2 fixture, phương án A vs B | 58 case | `python benchmark/run_benchmark.py` |
| E2E | stack container thật: webhook ký → outbox → RabbitMQ → worker → indexer → báo cáo → UI; tắt broker giữa chừng | 29 check | `python scripts/smoke.py --broker-outage` |
| Bảo mật image | Trivy, lỗ hổng HIGH/CRITICAL có bản vá | 0 / 3 image | CI job `images-e2e` |

## Chạy toàn bộ trên máy

```powershell
.\scripts\dev.ps1 test        # Windows
```
```bash
bash scripts/dev.sh test       # Linux / WSL2
```

Integration test dùng schema `codescope_it` và vhost `codescope-it` riêng, chỉ xóa dữ liệu trong đó.

## Những gì cố ý KHÔNG được kiểm

- Không chạy test của repository được phân tích (chưa có runner cô lập, đặc tả §7). Mọi kết quả test là `SKIPPED`.
- Luồng `SOURCE_MODE=github` và Check Run chỉ được kiểm với GitHub giả lập, chưa với GitHub App thật.
- Phương án C (có LLM) của benchmark chưa chạy (cần API key, tốn chi phí).
- CI đã chạy trên GitHub và deploy development đã thành công trên self-hosted runner (09/12/2026); deploy production và rollback trên GitHub (không phải diễn tập cục bộ) chưa chạy.
- Giao diện đã được kiểm bằng trình duyệt ngày 09/12/2026 trên môi trường development đã deploy (repo → PR → báo cáo run, không có lỗi console); sau đó thay huy hiệu điểm/khung trạng thái có nền màu bằng chữ thường và thước đo 0–100 có vạch ngưỡng của ADR 0004 (màu chỉ dùng cho partial/failed và HIGH/CRITICAL), và đổi thanh thành phần rủi ro sang màu trung tính. Chưa có test tự động ở mức trình duyệt (E2E UI).
