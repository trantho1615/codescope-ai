# Đánh giá kiến trúc và kế hoạch triển khai Giai đoạn 1

Đã đọc đủ 16 mục của đặc tả thiết kế ngày 19/11/2026. Tại thời điểm bắt đầu, thư mục chỉ có đặc tả và README trống; chưa có ứng dụng hoặc metadata Git.

## Quyết định và dependency

Backend Spring được tổ chức theo module, sở hữu database và mọi chuyển trạng thái run. Spring JDBC giúp thể hiện rõ các thao tác ghi nguyên tử và constraint PostgreSQL, tránh đưa thêm độ phức tạp của vòng đời entity trong ORM. Python nhận event bền vững và gọi endpoint completion nội bộ có giới hạn quyền. Cách này giữ quyền sở hữu schema ở Java và chưa cần queue kết quả thứ hai cho giai đoạn giả lập. Java indexer là Maven module riêng, chưa có triển khai cho đến Giai đoạn 2.

Dependency đã chọn tại thời điểm review: Java 25 LTS (máy đang cài 25.0.1), Maven 3.9.16 (đã cài), Spring Boot 4.1.2 (đã xác nhận artifact stable trên Maven Central; 4.2 tại đó vẫn là RC), Python 3.13 (máy đang cài 3.13.0), FastAPI 0.163.1, Pika 1.5.0, Uvicorn 0.54.0, HTTPX 0.28.1, JSON Schema 4.26.0, pytest 9.2.0, Ruff 0.17.5. Pin dependency Python trực tiếp và ghi lại toàn bộ phiên bản được resolve sau khi cài. Spring Boot BOM quản lý phiên bản Spring/JDBC/Flyway/RabbitMQ/JUnit/Testcontainers; lưu cây dependency thực tế thay vì ghi đè BOM đã được kiểm thử.

Compose dùng PostgreSQL 18.6 và RabbitMQ 4.4.1-management: các nhánh đang được hỗ trợ theo trang vòng đời chính thức tại thời điểm review. Không dùng thư viện prerelease. Hoãn JavaParser đến Giai đoạn 2 và đánh giá lại lúc đó. Nâng bản vá phải chạy test; phiên bản vá Java/Python đang cài chỉ phản ánh công cụ local, không phải khuyến nghị giữ nguyên các bản vá bảo mật cũ.

Tham khảo: [Yêu cầu Spring](https://docs.spring.io/spring-boot/system-requirements.html), [Các nhánh Spring được hỗ trợ](https://github.com/spring-projects/spring-boot/wiki), [Vòng đời PostgreSQL](https://www.postgresql.org/support/versioning/), [Vòng đời RabbitMQ](https://www.rabbitmq.com/release-information), [Các bản phát hành FastAPI](https://fastapi.tiangolo.com/release-notes/), [Chữ ký GitHub](https://docs.github.com/en/webhooks/using-webhooks/validating-webhook-deliveries), [Confirm của RabbitMQ](https://www.rabbitmq.com/docs/confirms). Kiểm tra registry artifact độc lập vì tài liệu và kết quả tìm kiếm có thể khác nhau về bản vá mới nhất.

## Chi tiết còn thiếu và rủi ro

- Đặc tả dùng `STUB_COMPLETED` trong Definition of Done nhưng không đưa vào bộ trạng thái nghiệp vụ. Dùng `COMPLETED`, kèm `executionMode=STUB` riêng và risk bằng null; xem ADR 0002.
- HMAC không tự cấp quyền repository. Bắt buộc có allowlist cặp installation/repository; Giai đoạn 1 chưa xác thực GitHub thật hoặc lấy token.
- GitHub retry có thể đến đồng thời và sai thứ tự. Tuần tự hóa thao tác ghi metadata trong transaction, bảo vệ hai định danh khử trùng lặp bằng PostgreSQL và cung cấp run lịch sử bất biến. Không coi thứ tự nhận webhook là bằng chứng về head GitHub hiện tại. Bước tải source ở Giai đoạn 2 phải xác minh SHA bất biến qua API có xác thực.
- Publisher dừng sau confirm nhưng trước commit database có thể tạo message lặp. Completion phải có điều kiện và idempotent. Broker ngừng hoạt động không rollback webhook đã được chấp nhận.
- Callback worker thất bại cần số lần thử giới hạn và DLQ. Không retry vô hạn message sai vĩnh viễn. Giai đoạn 1 replay DLQ thủ công.
- Ban đầu Docker Engine chưa chạy. Không thay integration tests PostgreSQL bằng H2 hoặc khẳng định broker phục hồi khi chưa có broker đang chạy.
- Bearer token local chỉ là ranh giới cho môi trường phát triển. OAuth production và quyền người dùng theo installation vẫn là điều kiện còn thiếu trước khi triển khai công khai.

## Công việc theo từng bước và vùng thay đổi

1. Tài liệu/contract/khung dự án: `AGENTS.md`, `README.md`, ADR, POM gốc/module, dự án Python, Compose, `.env.example`, script và CI. Nghiệm thu: build, health test/lint Python và kiểm tra cấu hình Compose.
2. Tiếp nhận có chữ ký và lưu bền vững: migration cho sáu bảng Giai đoạn 1, `backend/.../github`, `auth`, `analysis`, fixture và integration tests. Nghiệm thu: HMAC, allowlist, một run khi delivery/event tương đương bị lặp, delivery đồng thời, rollback và chạy lại migration.
3. Xử lý giả lập bất đồng bộ: `backend/.../outbox`, `analyzer/app/worker`, event schema và callback contract. Nghiệm thu: publish có confirm, giữ outbox khi broker ngừng, callback idempotent, từ chối contract sai, DLQ và correlation log.
4. Trạng thái/demo có thể kiểm chứng: status API/OpenAPI, script, CI và báo cáo. Nghiệm thu: fixture có chữ ký đi qua RabbitMQ tới kết quả giả lập được gắn nhãn, từ chối truy cập không có quyền, ghi kết quả test thật và đối chiếu Definition of Done.

Chỉ triển khai và kiểm tra một nhóm trước khi sang nhóm tiếp theo. Chưa tạo bảng graph/findings, triển khai indexer, AI client, tải source, UI hoặc runner.

## Bổ sung: phục hồi demo khi stack đã dừng

Sau lần kiểm chứng local ban đầu, quan sát thấy container backend, database và broker đã dừng; vì thế `demo` báo connection refused. Phạm vi sửa chỉ gồm script phát triển và tài liệu, không đổi kiến trúc, API hoặc schema.

1. Khởi động lại stack Compose hiện có, giữ nguyên dữ liệu.
2. Thêm bước chờ backend có xác thực với thời hạn rõ ràng trước khi gửi webhook; hiển thị lỗi CLI đã loại thông tin nhạy cảm và có hướng xử lý khi dịch vụ dừng hoặc credentials sai.
3. Kiểm tra phục hồi lúc khởi động, hết thời hạn chờ và lỗi xác thực mà không truy cập mạng; chạy lại demo có chữ ký với dịch vụ thật và ghi kết quả.
