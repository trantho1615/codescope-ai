# ADR 0002: Gắn nhãn kết quả giả lập và giới hạn truy cập local

> Cập nhật 08/12/2026: phần kết quả STUB đã được thay bằng ADR 0005; mô hình bearer token và allowlist vẫn áp dụng.

Trạng thái: Đã chấp nhận — 19/11/2026

Giữ bộ trạng thái của mô hình nghiệp vụ. Giai đoạn 1 chuyển `QUEUED -> COMPLETED`, lưu `execution_mode=STUB`, luôn trả risk bằng null và `testsExecuted=false`. Cách này giải quyết cách diễn đạt minh họa `STUB_COMPLETED` mà vẫn phân biệt công việc giả lập với phân tích thật. Analyzer thật không được sử dụng callback này. Event gắn kết event/run/repository/PR/base/head/config; callback chứa event ID và chế độ STUB, được kiểm tra với outbox record đã lưu bền vững.

Dùng bearer token riêng qua biến môi trường cho API đọc và callback worker. Chỉ khởi động ứng dụng Giai đoạn 1 khi có `LOCAL_DEV_ENABLED=true`; nếu không, từ chối khởi động. Compose bind các port phát triển công bố ra host vào 127.0.0.1. Allowlist cặp installation/repository kiểm soát thao tác ghi từ webhook và đọc run. Chữ ký hợp lệ là điều kiện cần nhưng không cấp quyền truy cập repository tùy ý. Chưa hỗ trợ production trước khi triển khai xác thực GitHub và phân quyền repository theo người dùng.

Không giữ lại payload webhook. Chỉ chấp nhận metadata đã kiểm tra và có giới hạn kích thước cùng commit SHA chính xác 40 ký tự hexadecimal viết thường. Event/action có chữ ký nhưng không hỗ trợ trả 204 và không tạo công việc; payload sai định dạng của action được hỗ trợ trả 400. Không có GitHub API key, tải source, thực thi code hoặc LLM client. Các run lịch sử vẫn truy cập được theo định danh bất biến; giai đoạn này không công bố run mới nhất vì thứ tự nhận webhook không đáng tin cậy.

Payload PR của GitHub chứa [installation dạng rút gọn](https://github.com/octokit/webhooks/blob/main/payload-schemas/api.github.com/common/installation-lite.schema.json), không chứa đầy đủ tài khoản installation. Đọc `installation.id` để kiểm tra allowlist; khởi tạo metadata hiển thị `account_login` từ `repository.owner.login` trong payload đã xác minh chữ ký. Không dùng login hiển thị để cấp quyền. Chi tiết installation sẽ được đối chiếu qua GitHub API có xác thực ở giai đoạn sau.
