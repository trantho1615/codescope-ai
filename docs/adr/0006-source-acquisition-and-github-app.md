# ADR 0006: Lấy source snapshot và tích hợp GitHub App

Trạng thái: Đã chấp nhận — 08/12/2026

## Quyết định

- `SOURCE_MODE=fixture` (mặc định): worker dựng snapshot từ fixture do dự án sở hữu (`benchmark/manifest.json` ánh xạ SHA giả lập → base + overlay). Dùng cho demo, CI, CD smoke.
- `SOURCE_MODE=github`: **backend** giữ private key của GitHub App, ký JWT RS256 bằng JDK, xin installation token **chỉ cho một repository** với quyền `contents: read`, trả cho worker trong response `start`. Worker tải tarball của **commit SHA bất biến**, giới hạn 100 MB nén / 200 MB giải nén, chỉ giải nén file thường `.java` và `pom.xml`, bỏ symlink/hardlink/đường dẫn `..`/thư mục `target`, `build`, `vendor`.
- `SOURCE_MODE=github-public` (thêm 02/01/2027): worker tải ẩn danh tarball của repo **công khai** trong allowlist, không cần GitHub App. Hợp đồng `analysis-start-v1` có loại nguồn riêng, nên chế độ `github` thiếu token vẫn bị từ chối.
- `ANALYSIS_EXCLUDED_PATHS` do người vận hành đặt, không đọc từ repository: nếu PR tự khai báo được thì có thể giấu thay đổi của chính nó. Báo cáo luôn ghi các thư mục bị bỏ.
- **Base để so sánh là điểm rẽ nhánh (merge base)**, không phải `pull_request.base.sha` (sửa 02/01/2027). Worker hỏi endpoint compare của GitHub, ghi SHA đã dùng vào `summary.mergeBaseSha`. Không hỏi được thì dùng `base.sha` và cảnh báo `MERGE_BASE_UNAVAILABLE`.
- Thư mục `target`, `build`, `vendor`, `generated` chỉ bị bỏ khi nằm **ngoài** `src/main/java` và `src/test/java`; package `com.acme.vendor` vẫn được phân tích. Thư mục bị bỏ mà có file Java được ghi `PATH_EXCLUDED:<thư mục>`.
- Không build, không chạy Maven, không thực thi gì từ repository.
- `CHECKS_ENABLED=true`: sau khi lưu kết quả, backend ghi outbox `CheckRunRequestedV1`; relay outbox gọi GitHub tạo Check Run với token `checks: write`. Conclusion luôn `neutral`, tối đa 50 annotation.

## Vì sao

- Vì chỉ backend giữ private key và token cấp cho worker bị thu hẹp (một repo, chỉ đọc, hết hạn sau 1 giờ) nên worker bị chiếm quyền cũng không đọc được repo khác hay ghi được gì; thay vì đưa private key cho worker. Đây là cách tách credentials theo đặc tả §8.
- Vì tarball theo SHA là snapshot bất biến, một request, không cần git trong image; thay vì `git clone` (nặng, có hook/config) hoặc Contents API từng file (rate limit).
- Vì Check Run đi qua cùng outbox nên có retry/backoff và không mất khi GitHub lỗi tạm thời; thay vì gọi đồng bộ trong transaction ghi kết quả.
- `neutral` vì đặc tả nói dịch vụ chỉ cung cấp thông tin, không phủ quyết merge.

- Vì `base.sha` là một commit của nhánh base và có thể mới hơn điểm rẽ nhánh, so với nó sẽ hiện các commit mới của base dưới dạng bị đảo ngược. Ví dụ: `develop` vừa thêm method public `A`, PR chưa cập nhật nhánh, báo cáo nói PR xóa `A`. So với điểm rẽ nhánh cũng là cách GitHub hiện tab "Files changed". PR #58, #59, #60 của chính repo này đều có `base.sha` khác điểm rẽ nhánh.
- Check Run mà GitHub từ chối vì không hợp lệ (400, 404, 410, 422) bị bỏ sau 10 lần gửi, có alert `CheckRunAbandoned`. Lỗi 401, 403, 429 và 5xx vẫn được thử lại mãi, vì người vận hành hoặc thời gian có thể sửa được.
- Tiêu đề finding chứa chữ lấy từ repository (route, tên method), nên Check Run đặt nó trong code span để tác giả PR không chèn được Markdown dưới tên của app.

## Giới hạn khối lượng (đặc tả §3.3, §8)

Không có trần riêng cho số file hay số dòng đổi, và cờ `max_changed_files` chưa bao giờ được dùng nên đã bỏ. Khối lượng đã bị chặn bởi: kích thước archive và giải nén, 5.000 file / 50 MB của indexer, 2.000 node tác động, timeout indexer. Diff theo symbol nên không đếm dòng. Khi chạm trần, báo cáo có cảnh báo `..._TRUNCATED` hoặc thành `PARTIAL`.

## Chưa kiểm chứng

`github-public` đã chạy với PR #55 và #57 thật của chính repo này (02/01/2027).

Luồng `github` đã có unit test với GitHub giả lập (JDK HttpServer) và test giải nén tarball độc hại, và đã chạy tay với GitHub App thật trên local (PR #59, 02/01/2027); webhook do script gửi, chưa nhận trực tiếp từ GitHub.
