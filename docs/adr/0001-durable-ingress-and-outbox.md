# ADR 0001: PostgreSQL quản lý điều phối và transactional outbox

Trạng thái: Đã chấp nhận — 19/11/2026

Dùng Spring JDBC, Flyway và PostgreSQL. Trong cùng transaction: thêm delivery với delivery ID duy nhất; upsert installation/repository/PR; thêm run bất biến với khóa duy nhất PR/base/head/config; chỉ tạo outbox event có phiên bản khi có run mới. Advisory transaction lock với thời gian chờ giới hạn tuần tự hóa luồng tiếp nhận ở Giai đoạn 1. Cách này đơn giản cho môi trường phát triển ít lưu lượng; cần đo đạc trước khi mở rộng tải.

Publisher định kỳ khóa một dòng chưa publish bằng `FOR UPDATE SKIP LOCKED`, gửi message persistent với mandatory routing, chờ publisher confirm trong thời hạn xác định rồi mới cập nhật `published_at`. Khi thất bại, tăng số lần thử và đặt lịch retry theo cấp số nhân với mức trần. Transaction database vẫn mở trong thời gian chờ broker có giới hạn; lựa chọn này chấp nhận giảm thông lượng để có triển khai nhỏ và dễ kiểm tra. Publish thành công nhưng commit database thất bại có thể tạo message lặp. Không cam kết truyền tải exactly-once.

Python chỉ gửi acknowledgment thủ công sau khi backend đã lưu completion giả lập theo cách idempotent. Message không hợp lệ đi vào DLQ bền vững. Lỗi callback tạm thời được thử tối đa ba lần trong một lượt xử lý rồi chuyển DLQ; có tài liệu hướng dẫn người vận hành replay. Mất kết nối khiến tiến trình thoát và khởi động lại để broker giao lại message. Không dùng Celery hoặc dịch vụ kết quả bổ sung.

Integration tests sử dụng PostgreSQL schema `codescope_it` và RabbitMQ virtual host `codescope-it` riêng, được tạo bằng script chuẩn bị test. Test chỉ được truncate/purge các tài nguyên dành riêng này. Dùng hạ tầng thật qua Compose thay cho Testcontainers để giảm khác biệt về Docker provider trên Windows và giữ lệnh local/CI giống nhau. Không integration test nào được purge virtual host mặc định của ứng dụng.

Dùng adapter `Connection` hỗ trợ nhiều luồng của Pika 1.5 thay cho `BlockingConnection` đã deprecated. Heartbeat chạy độc lập với các lần retry HTTP có giới hạn. Callback consumer vẫn xử lý tuần tự với prefetch bằng một. Mất connection hoặc channel khiến tiến trình thoát để Compose khởi động lại và broker giao lại message; lỗi callback ngoài dự kiến đóng connection để tránh giữ message chưa acknowledgment vô thời hạn.
