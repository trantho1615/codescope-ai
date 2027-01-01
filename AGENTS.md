# Quy ước phát triển CodeScope AI

Đọc `CODESCOPE_AI_PROJECT_SPEC.md` (bản thiết kế mục tiêu), `docs/architecture/ARCHITECTURE.md` (hệ thống đang chạy) và các ADR trước khi thay đổi. Khi triển khai khác đặc tả, ghi lý do vào ADR. Trạng thái hiện tại: `docs/architecture/delivery-report.md`.

## Phạm vi và ranh giới trách nhiệm

- Triển khai từng nhóm chức năng có thể kiểm thử, mỗi nhóm một PR nhỏ theo `docs/operations/CI-CD.md`.
- Backend Java sở hữu metadata, lưu trữ, phân quyền, điều phối, chuyển trạng thái và credentials GitHub App. Tổ chức theo miền nghiệp vụ (`github`, `analysis`, `repository`, `findings`, `outbox`, `auth`). Dùng constructor injection.
- `java-indexer` (CLI) chịu trách nhiệm AST và phân giải ngữ nghĩa Java. Không phân tích cú pháp Java bằng Python.
- Python (worker) lấy snapshot, gọi indexer, dựng đồ thị, áp quy tắc rủi ro và LLM tùy chọn; giao tiếp qua event/HTTP có phiên bản; không truy cập bảng của backend.
- Vẫn cấm: chạy code/test/Maven của repository được phân tích ngoài runner cô lập (ADR 0009) hoặc cho repository không nằm trong allowlist, gọi LLM khi `LLM_ENABLED=false`, công bố đánh giá hay "đã xác minh" không có bằng chứng, thêm dịch vụ mới (Redis, vector DB, Kubernetes…) khi chưa có ADR.

## Ngôn ngữ tài liệu

- Toàn bộ tài liệu hiện có và tài liệu tạo về sau phải viết bằng tiếng Việt, bao gồm đặc tả, kế hoạch, ADR, báo cáo, hướng dẫn bảo mật và phần mô tả API dành cho người đọc.
- Các file `README.md`, kể cả README trong thư mục con, giữ bằng tiếng Anh.
- Code, identifiers, tên trường, endpoint, giá trị enum, lệnh, comments trong code và contract máy đọc giữ bằng tiếng Anh khi phù hợp. Giữ nguyên đầu ra công cụ được lưu làm bằng chứng, chẳng hạn cây dependency; phần giải thích đi kèm viết bằng tiếng Việt.
- Thảo luận và giải thích với người dùng bằng tiếng Việt. Quy tắc này thay thế yêu cầu cũ về tài liệu kỹ thuật bằng tiếng Anh.

## Code và contract

- Biên dịch Java với release target 25; Python 3.13+. Giữ hàm nhỏ, rõ ràng và có thể kiểm thử độc lập. Ưu tiên quy tắc xác định và thư viện chuẩn.
- Flyway quản lý thay đổi schema. Không dùng ORM tự tạo DDL. PostgreSQL constraints bảo vệ định danh và khóa ngoại.
- Ghi nhận thay đổi kiến trúc/schema/API trong ADR và contract trước khi mở rộng triển khai. Gắn phiên bản cho JSON Schema giữa các tiến trình; từ chối phiên bản không hỗ trợ và trường không xác định.
- HMAC webhook phải dùng raw bytes và so sánh thời gian hằng trước khi parse JSON. Giới hạn kích thước đầu vào. Không log payload thô, credentials hoặc nội dung exception tùy ý.
- Xác thực API người dùng và callback worker bằng credentials riêng. Giới hạn cặp installation/repository theo allowlist cấu hình. Token local chỉ dành cho phát triển; chưa hỗ trợ triển khai công khai.
- Database là nguồn chuẩn về trạng thái. Lưu delivery/run/outbox trong cùng transaction. Publish với confirm, mandatory routing và message persistent. Luôn xử lý khả năng delivery/message lặp; không hứa hẹn truyền tải exactly-once.
- Không bịa điểm rủi ro, findings, kết quả test hay trạng thái xác minh: test chưa chạy luôn là `SKIPPED`, test đã chạy luôn kèm digest image sandbox, finding từ LLM luôn là `HYPOTHESIS`, điểm luôn ghi rõ `complete=false` khi thiếu dữ liệu.
- Dùng timestamp UTC và UUID cho định danh nội bộ. Secrets chỉ lấy qua biến môi trường. `.env.example` chỉ chứa giá trị mẫu.

## Kiểm chứng và bàn giao

- Viết unit/contract tests và integration tests PostgreSQL/RabbitMQ có ý nghĩa. Kiểm tra khử trùng lặp, rollback transaction, HMAC sai, phân quyền và phục hồi broker.
- Chạy `scripts/dev.sh test` (hoặc `dev.ps1 test`), `scripts/dev.sh lint` và `scripts/smoke.py` khi thay đổi hành vi runtime. Integration tests cần Docker; phải nêu rõ kiểm tra bị bỏ qua hoặc không chạy được.
- Không khẳng định kiểm tra đã pass nếu chưa chạy. Cuối mỗi đợt bàn giao, đối chiếu tiêu chí của giai đoạn và ghi lệnh, số lượng test, kết quả, giới hạn tại `docs/architecture/delivery-report.md`.
- Không chạy code từ repository tùy ý. Chỉ build dự án này và fixture do mình kiểm soát. Không tạo sub-agent trừ khi người dùng yêu cầu phân công rõ ràng.

## DevOps

- Image bất biến theo commit SHA; không build trên máy deploy. Migration Flyway phải tương thích ngược với release trước (expand/contract) vì rollback chỉ đổi image.
- Pin phiên bản (image theo bản vá, GitHub Action theo SHA, dependency Python bằng lock file). CI chặn CVE CRITICAL có bản vá.
- Không commit `.env`, khóa, log deploy. Người dùng tự commit/push; agent chỉ đưa lệnh.
