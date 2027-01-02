# ADR 0006: Lấy source snapshot và tích hợp GitHub App

Trạng thái: Đã chấp nhận — 08/12/2026

## Quyết định

- `SOURCE_MODE=fixture` (mặc định): worker dựng snapshot từ fixture do dự án sở hữu (`benchmark/manifest.json` ánh xạ SHA giả lập → base + overlay). Dùng cho demo, CI, CD smoke.
- `SOURCE_MODE=github`: **backend** giữ private key của GitHub App, ký JWT RS256 bằng JDK, xin installation token **chỉ cho một repository** với quyền `contents: read`, trả cho worker trong response `start`. Worker tải tarball của **commit SHA bất biến**, giới hạn 100 MB nén / 200 MB giải nén, chỉ giải nén file thường `.java` và `pom.xml`, bỏ symlink/hardlink/đường dẫn `..`/thư mục `target`, `build`, `vendor`.
- `SOURCE_MODE=github-public` (thêm 02/01/2027): worker tải ẩn danh tarball của repo **công khai** trong allowlist, không cần GitHub App. Hợp đồng `analysis-start-v1` có loại nguồn riêng, nên chế độ `github` thiếu token vẫn bị từ chối.
- `ANALYSIS_EXCLUDED_PATHS` do người vận hành đặt, không đọc từ repository: nếu PR tự khai báo được thì có thể giấu thay đổi của chính nó. Báo cáo luôn ghi các thư mục bị bỏ.
- Không build, không chạy Maven, không thực thi gì từ repository.
- `CHECKS_ENABLED=true`: sau khi lưu kết quả, backend ghi outbox `CheckRunRequestedV1`; relay outbox gọi GitHub tạo Check Run với token `checks: write`. Conclusion luôn `neutral`, tối đa 50 annotation.

## Vì sao

- Vì chỉ backend giữ private key và token cấp cho worker bị thu hẹp (một repo, chỉ đọc, hết hạn sau 1 giờ) nên worker bị chiếm quyền cũng không đọc được repo khác hay ghi được gì; thay vì đưa private key cho worker. Đây là cách tách credentials theo đặc tả §8.
- Vì tarball theo SHA là snapshot bất biến, một request, không cần git trong image; thay vì `git clone` (nặng, có hook/config) hoặc Contents API từng file (rate limit).
- Vì Check Run đi qua cùng outbox nên có retry/backoff và không mất khi GitHub lỗi tạm thời; thay vì gọi đồng bộ trong transaction ghi kết quả.
- `neutral` vì đặc tả nói dịch vụ chỉ cung cấp thông tin, không phủ quyết merge.

## Chưa kiểm chứng

`github-public` đã chạy với PR #55 và #57 thật của chính repo này (02/01/2027).

Luồng `github` đã có unit test với GitHub giả lập (JDK HttpServer) và test giải nén tarball độc hại, và đã chạy tay với GitHub App thật trên local (PR #59, 02/01/2027); webhook do script gửi, chưa nhận trực tiếp từ GitHub.
