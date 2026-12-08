# Ranh giới bảo mật (cập nhật 08/12/2026)

Bổ sung cho `phase-1.md`. Hệ thống **chưa sẵn sàng triển khai công khai**: chưa có đăng nhập người dùng thật.

## Mô hình tin cậy

| Thành phần | Tin cậy | Kiểm soát |
|---|---|---|
| Webhook GitHub | không tin cậy | HMAC-SHA256 trên raw body, so sánh thời gian hằng, ≤ 1 MiB, allowlist cặp installation/repository, chỉ 3 action |
| Source repository, tên symbol, tiêu đề PR | không tin cậy, chỉ là dữ liệu | không build/chạy; giải nén chỉ `.java`/`pom.xml`, bỏ link/`..`; giới hạn kích thước; indexer là tiến trình con argv cố định, timeout, `-Xmx1g`; không log thông báo parser (trích source) |
| Worker | tin cậy một phần | token riêng chỉ cho `/internal/**`; token GitHub nhận được chỉ đọc 1 repo, 1 giờ; không truy cập DB |
| Kết quả worker | kiểm tra lại | validate cùng JSON Schema ở backend; từ chối test không phải SKIPPED, finding LLM tự nhận đã xác minh, cạnh đồ thị trỏ ra ngoài run; ghi nguyên tử |
| LLM | không tin cậy | mặc định tắt; chỉ gửi khóa/chữ ký/đường đi, che secret; đầu ra sai schema hoặc trích tham chiếu không tồn tại bị loại toàn bộ; luôn là HYPOTHESIS |
| Người dùng API | dev token | bearer token riêng với worker token; mọi truy vấn lọc theo allowlist **trong SQL** → ID đoán được vẫn trả 404 (đã test IDOR) |

## Container và triển khai

- Ứng dụng chạy user không phải root, `read_only` filesystem, `cap_drop: ALL`, `no-new-privileges`, giới hạn RAM, tmpfs cho `/tmp`.
- Mọi cổng bind `127.0.0.1`; nginx chỉ proxy `/api/`, không proxy `/internal`, `/webhooks`, `/actuator`. Header CSP, `X-Frame-Options: DENY`, `nosniff`, `no-referrer`.
- Probe `/actuator/health/*` không cần token nhưng không trả chi tiết; `/actuator/prometheus` không cần token (chỉ trong mạng nội bộ/loopback).
- Image: phiên bản pin cụ thể, vá OS lúc build, gỡ `pip/setuptools` khỏi runtime analyzer; Trivy chặn CRITICAL có bản vá trong CI; SBOM + provenance khi push; quét lại hàng tuần.
- Secret chỉ từ biến môi trường/GitHub Environment secrets; env file deploy quyền 600 trong thư mục tạm của runner và bị xóa sau job. GitHub Action pin theo SHA.
- Không mount Docker socket vào container ứng dụng.

## Rủi ro còn lại

- Chưa có OAuth GitHub/phân quyền theo người dùng; một token đọc toàn bộ repo trong allowlist.
- Chưa có TLS (giả định chạy loopback hoặc sau reverse proxy).
- Self-hosted runner có quyền Docker trên host: chỉ dùng cho repo riêng, không cho PR từ fork.
- Thứ tự webhook không được đối chiếu với GitHub API (ADR 0005).
- Backup DB nằm cùng host.
- Runner chạy test cô lập (đặc tả §7) chưa tồn tại; thực thi test vẫn tắt hoàn toàn.
