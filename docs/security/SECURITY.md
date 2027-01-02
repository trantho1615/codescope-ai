# Ranh giới bảo mật (cập nhật 01/01/2027)

Bổ sung cho `phase-1.md`. Hệ thống **chưa sẵn sàng triển khai công khai**: chưa có đăng nhập người dùng thật.

## Mô hình tin cậy

| Thành phần | Tin cậy | Kiểm soát |
|---|---|---|
| Webhook GitHub | không tin cậy | HMAC-SHA256 trên raw body, so sánh thời gian hằng, ≤ 1 MiB, allowlist cặp installation/repository, chỉ 3 action |
| Source repository, tên symbol, tiêu đề PR | không tin cậy, chỉ là dữ liệu | không build/chạy; giải nén chỉ `.java`/`pom.xml`, bỏ link/`..`; giới hạn kích thước; indexer là tiến trình con argv cố định, timeout, `-Xmx1g`; không log thông báo parser (trích source) |
| Worker | tin cậy một phần | token riêng chỉ cho `/internal/**`; token GitHub nhận được chỉ đọc 1 repo, 1 giờ; không truy cập DB |
| Kết quả worker | kiểm tra lại | validate cùng JSON Schema ở backend; test đã chạy phải có digest image sandbox (contract + backend + DB CHECK); từ chối finding LLM tự nhận đã xác minh, cạnh đồ thị trỏ ra ngoài run; ghi nguyên tử |
| Test runner (ADR 0009) | tin cậy một phần, bề mặt nhỏ | tắt mặc định; chỉ repo trong allowlist; không giữ DB/broker/GitHub credentials, không ở mạng `default`; token riêng; gọi Docker qua socket-proxy chỉ mở containers/volumes/images |
| Code test chạy trong sandbox | không tin cậy | container mới mỗi lần: không mạng, rootfs read-only, `CapDrop=ALL`, `no-new-privileges`, user 10001, 256 PID, 1 GB, 1 CPU, 180 s, không mount host; Maven offline từ repository read-only trong image; báo cáo parse bằng `defusedxml`, có giới hạn kích thước; log lọc ký tự điều khiển, ≤ 4000 ký tự |
| LLM | không tin cậy | mặc định tắt; chỉ gửi khóa/chữ ký/đường đi, che secret; schema chỉ cho trích ID đã gửi, sai là loại toàn bộ; key trả phí chỉ gửi tới URL HTTPS của cấu hình `cloud`; luôn là HYPOTHESIS |
| Trace (ADR 0011) | dữ liệu vận hành | span chỉ có định danh, số đếm, mã lỗi; message và stack trace của exception bị bỏ trước khi gửi; `traceparent` không gửi tới GitHub hay dịch vụ model; Tempo không mở cổng ra host |
| Người dùng API | dev token | bearer token riêng với worker token; mọi truy vấn lọc theo allowlist **trong SQL** → ID đoán được vẫn trả 404 (đã test IDOR) |

## Container và triển khai

- Ứng dụng chạy user không phải root, `read_only` filesystem, `cap_drop: ALL`, `no-new-privileges`, giới hạn RAM, tmpfs cho `/tmp`.
- Mọi cổng bind `127.0.0.1`; nginx chỉ proxy `/api/`, không proxy `/internal`, `/webhooks`, `/actuator`. Header CSP, `X-Frame-Options: DENY`, `nosniff`, `no-referrer`.
- Probe `/actuator/health/*` không cần token nhưng không trả chi tiết; `/actuator/prometheus` không cần token (chỉ trong mạng nội bộ/loopback).
- Image: phiên bản pin cụ thể, vá OS lúc build, gỡ `pip/setuptools` khỏi runtime analyzer; Trivy chặn CRITICAL có bản vá trong CI; SBOM + provenance khi push; quét lại hàng tuần.
- Secret chỉ từ biến môi trường/GitHub Environment secrets; env file deploy quyền 600 trong thư mục tạm của runner và bị xóa sau job. GitHub Action pin theo SHA.
- Không mount Docker socket vào container ứng dụng. Ngoại lệ duy nhất là `docker-socket-proxy` (profile `runner`, mount read-only, mạng nội bộ) mà chỉ `test-runner` gọi tới.

## Rủi ro còn lại

- Chưa có OAuth GitHub/phân quyền theo người dùng; một token đọc toàn bộ repo trong allowlist.
- Chưa có TLS (giả định chạy loopback hoặc sau reverse proxy).
- Self-hosted runner có quyền Docker trên host: chỉ dùng cho repo riêng, không cho PR từ fork.
- Thứ tự webhook không được đối chiếu với GitHub API (ADR 0005).
- Backup DB nằm cùng host.
- Runner chạy test (ADR 0009): socket-proxy không lọc nội dung lệnh tạo container, nên nếu `test-runner` bị chiếm thì vẫn tạo được container privileged. Ranh giới cô lập là container `runc` trong VM WSL2, không phải gVisor/VM riêng. Chỉ đưa repo mình sở hữu vào allowlist, và không nhận PR từ fork của người lạ: test trong PR từ fork cũng được chạy.
