# Ranh giới bảo mật Giai đoạn 1

Đây là bản dành cho phát triển local. Khởi động cần `LOCAL_DEV_ENABLED=true`, token đọc/worker riêng biệt dài ít nhất 24 ký tự và allowlist cặp installation/repository. Tất cả port Compose công bố ra host đều bind vào loopback. Chưa được triển khai công khai: chưa có đăng nhập GitHub, phân quyền theo người dùng, TLS, phân phối secrets production hoặc kiểm tra mức sẵn sàng production.

Webhook xác minh raw UTF-8 bytes bằng HMAC-SHA256 và so sánh digest trong thời gian hằng trước khi parse. Đọc body có giới hạn 1 MiB; callback có giới hạn 4 KiB. Chữ ký sai không tạo thao tác database. Định danh trong payload đã ký cũng phải khớp một cặp installation/repository trong allowlist. Kiểm tra SHA, ID và độ dài metadata trước khi ghi. Không lưu hoặc log body thô hay credentials. Correlation ID dùng UUID; không phản hồi nội dung header tùy ý.

Worker chỉ gửi callback completion giả lập có xác thực và idempotent. Callback không nhận chỉ dẫn shell, đường dẫn file, kết quả phân tích hoặc đầu ra LLM. Chưa có clone GitHub, phân giải dependency từ repository bên ngoài, gọi JavaParser, Maven runner hoặc LLM API. Việc build chính source của dự án tách biệt với thực thi code của repository được phân tích.

Giới hạn mặc định: webhook 1 MiB, event 16 KiB, callback 4 KiB, mỗi nhịp một giây xử lý một dòng outbox, mỗi worker tối đa một message chưa acknowledgment, queue tối đa 10.000 message và từ chối publish khi đầy. Timeout kết nối broker là 2 giây, chờ confirm 3 giây, callback 5 giây; callback được thử ba lần với backoff 1/2 giây. Retry outbox có độ trễ tối đa 60 giây và giữ các dòng chưa được confirm vô thời hạn. Chính sách lưu giữ metadata và rate limiting production đầy đủ thuộc công việc vận hành sau này.

Message publisher là persistent và có confirm; queue nguồn và DLQ đều durable. RabbitMQ local một node không phải hệ thống có độ sẵn sàng cao. Dead-lettering trên classic queue có giới hạn khi broker gặp sự cố; quorum queue policy, giám sát và replay tự động thuộc giai đoạn gia cố. Callback thất bại được chuyển DLQ sau số lần thử cho phép. Khi replay, người vận hành phải giữ nguyên eventId/runId, nhận confirm cho lần publish mới rồi mới acknowledgment message cũ.

Integration tests chỉ truncate PostgreSQL schema `codescope_it` và purge RabbitMQ virtual host `codescope-it`. Dành riêng các tài nguyên này cho test. Smoke test gián đoạn broker chỉ dừng broker local của dự án và luôn khởi động lại; chỉ chạy trên stack phát triển này.
