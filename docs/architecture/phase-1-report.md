# Báo cáo bàn giao Giai đoạn 1

Ngày: 19/11/2026. Phạm vi: xây dựng nền tảng. Đã đọc đủ 16 mục đặc tả trước khi triển khai ứng dụng; kế hoạch kiến trúc và ADR được viết trước khi thay đổi logic nghiệp vụ.

## Đã triển khai

- Monorepo Maven: backend Java 25 / Spring Boot và module Java indexer được dành sẵn, chưa có code.
- API liveness Python FastAPI và RabbitMQ worker giả lập độc lập, dùng adapter hỗ trợ nhiều luồng của Pika.
- PostgreSQL 18.6, Flyway V1 với sáu bảng Giai đoạn 1, constraint unique/check/FK rõ ràng và timestamp UTC.
- Tiếp nhận HMAC trên raw body; allowlist cặp installation/repository; kiểm tra và giới hạn metadata/payload; khử trùng lặp delivery/snapshot; rollback nguyên tử.
- Transactional outbox; publish message persistent với mandatory routing và confirm; độ trễ retry có mức trần; queue/DLQ durable; consumer acknowledgment thủ công sau callback được lưu bền vững.
- Callback completion giả lập có xác thực, idempotent và API trạng thái có xác thực. Kết quả luôn ghi STUB, risk bằng null và chưa chạy test. Không tích hợp thực thi code bên ngoài hoặc LLM.
- JSON Schema có phiên bản cho event/callback, OpenAPI, hai ADR, quy tắc AGENTS, hướng dẫn Windows/Linux, Dockerfile/Compose, fixture, demo, smoke script và CI workflow.
- Đã khởi tạo metadata Git local; chưa tạo commit hoặc remote. `.env` chứa credentials sinh riêng cho local và được ignore. `.env.example` chỉ chứa giá trị mẫu.

## Kiểm tra đã thực sự chạy

| Lệnh | Kết quả quan sát được |
|---|---|
| `mvn -B -q verify` | Kiểm tra unit/build pass, không cần dịch vụ đang chạy sau khi tách Failsafe vào profile integration |
| `./scripts/dev.ps1 test` | Pass: 8 Java unit tests, 10 integration tests PostgreSQL/RabbitMQ, 16 Python tests gồm kiểm tra event thực sự do Java tạo; Ruff pass |
| `docker compose config --quiet` | Pass với `.env` local đã sinh; trước đó cũng kiểm tra bằng biến môi trường chứa giá trị mẫu tạm thời |
| `docker compose build backend analyzer-api worker` và `docker compose up -d --build` | Build Linux container và khởi động dịch vụ pass |
| `./scripts/dev.ps1 demo` | Fixture có chữ ký và delivery lặp pass; quan sát run đã lưu với `COMPLETED`, `executionMode=STUB`, `risk=null`, `testsExecuted=false` |
| `.venv/Scripts/python scripts/smoke.py` | Pass cả luồng xuyên dịch vụ và dừng/khởi động RabbitMQ thật; outbox pending với các lần publish thất bại vẫn được giữ, cùng run hoàn tất sau khi broker chạy lại |
| `.venv/Scripts/python -m pip check` | Không phát hiện dependency không tương thích |
| `git check-ignore .env .venv backend/target` | Cả ba đường dẫn được loại trừ đúng |

Integration tests bao phủ: delivery tương đương đến đồng thời; thay đổi snapshot; HMAC sai/thiếu hoặc body bị sửa; payload/ID không hợp lệ; repository ngoài allowlist; request quá lớn; bỏ qua event/action có chữ ký nhưng không hỗ trợ; cưỡng bức ghi outbox thất bại để kiểm tra rollback cả sáu bảng; chạy lại migration; unique constraint PR/run; giữ outbox khi mất kết nối rồi giao message có confirm qua broker thật; tách credentials đọc/worker; quyền xem trạng thái; correlation cho lỗi; kiểm tra định danh/phiên bản completion và tính idempotent.

Python tests bao phủ: nhãn health; từ chối phiên bản/trường/SHA/UUID/timestamp/kích thước sai; định danh và correlation callback; thứ tự acknowledgment; lỗi callback vĩnh viễn và tạm thời; retry có giới hạn; đưa message không hợp lệ vào DLQ; kiểm tra event thật của Java. Khi chạy Python độc lập, bài kiểm tra giữa hai ngôn ngữ được bỏ qua nếu không đặt `CONTRACT_INTEGRATION=true`; helper đầy đủ đã chạy bài này và không có test bị bỏ qua.

Smoke test với dịch vụ thật chỉ dùng commit định danh tổng hợp và metadata fixture do dự án kiểm soát. Không tải repository hoặc thực thi test của repository được phân tích. Lúc ứng dụng khởi động, migration đã chạy trên schema `public` sạch; integration tests dùng schema `codescope_it` và broker virtual host `codescope-it` riêng.

## Đối chiếu Definition of Done

| Tiêu chí | Kết quả |
|---|---|
| Hướng dẫn Windows + Linux/WSL2, không cần key bên ngoài | Đã viết; đã chạy quy trình trên Windows host và build Linux container. Chưa chạy hướng dẫn trực tiếp trên Linux/WSL2 host tại đây. |
| Event local có chữ ký → một job bền vững → queue/trạng thái giả lập | Đã kiểm chứng với stack Compose đang chạy và fixture có chữ ký. Dùng `COMPLETED` kèm `executionMode=STUB`, được ghi trong ADR 0002. |
| Chữ ký sai, delivery lặp, rollback, phục hồi khi queue gián đoạn | Integration tests và smoke test dừng/khởi động broker thật đều pass. |
| ADR và CI workflow cho backend/analyzer | Đã tạo. Chưa chạy GitHub Actions trên hạ tầng GitHub; chưa cấu hình remote/push. |
| Không gọi LLM thật hoặc thực thi source không tin cậy | Chưa triển khai code path hoặc SDK thực hiện các việc này. Chỉ build dự án và chạy fixture được kiểm soát. |

Các tiêu chí nghiệm thu local của Giai đoạn 1 đã đạt. Kết quả này chưa chứng minh mức sẵn sàng triển khai production hoặc hoàn tất tính năng phân tích P0.

## Lỗi đã phát hiện và sửa

- JDBC kế thừa `Asia/Saigon`, bị PostgreSQL image này từ chối: đặt timezone JVM của ứng dụng/test thành UTC và kiểm tra lại migration/integration tests.
- Khung Spring ban đầu chưa có main class nên đóng gói executable thất bại: thêm entry point Spring Boot, sau đó build pass.
- Maven kế thừa execution Failsafe khi thêm plugin ngoài profile: chuyển cấu hình dùng chung vào plugin management để kiểm tra unit độc lập với hạ tầng.
- Kiểm tra format tùy chọn của JSON Schema ban đầu không từ chối timestamp sai: bổ sung kiểm tra timestamp có timezone và xác minh lại trường hợp thất bại.
- Cập nhật fixture/parser theo dạng `installation-lite` thực tế của webhook PR GitHub và metadata hiển thị của repository owner. Phân quyền allowlist vẫn dựa vào ID.
- Adapter Pika ban đầu phát cảnh báo deprecated: thay bằng `Connection` của Pika 1.5 và kiểm chứng lại phục hồi broker thật.

## Giới hạn còn lại

- Bearer token local và allowlist cặp ID chỉ dành cho phát triển. Chưa có đăng nhập production, quyền installation theo người dùng, TLS và gia cố vận hành.
- Không bảo đảm head mới nhất theo thứ tự webhook. Run là lịch sử bất biến; cột PR `latest_*` mới được khởi tạo, dành cho bước đối chiếu có xác thực sau này.
- Luồng tiếp nhận outbox được tuần tự hóa có chủ đích; publisher xử lý một dòng mỗi nhịp, chờ broker có giới hạn trong transaction database. Chưa công bố thông lượng, percentile độ trễ hoặc phần trăm coverage.
- Run có callback vào DLQ vẫn giữ QUEUED, chờ người vận hành sửa lỗi/replay. Chưa tự động đối chiếu run thất bại hoặc có UI replay DLQ.
- RabbitMQ classic queue một node là nền tảng phát triển, chưa bảo đảm HA/dead-lettering bền vững trong mọi tình huống lỗi. Quorum policy và đo độ phục hồi thuộc công việc sau này.
- Java tests phát cảnh báo dynamic agent của Mockito trên JDK 25; module indexer dành sẵn phát cảnh báo JAR rỗng như dự kiến. Test pass và các cảnh báo được ghi nhận.
- Đã khóa phiên bản Python và lưu kết quả resolve Maven BOM. Docker base tag có thể thay đổi; chưa thực hiện vulnerability scan, kiểm toán chuỗi cung ứng hoặc có kết quả CI trên GitHub.

Công việc nhỏ nhất tiếp theo, chỉ thực hiện khi bắt đầu Giai đoạn 2 rõ ràng: đọc lại đặc tả/AGENTS, kiểm tra triển khai hiện có, định nghĩa `JavaIndexArtifactV1` và fixture cho symbol key ổn định, rồi xây CLI indexer bằng JavaParser với đầu vào giới hạn. Graph traversal, risk/LLM và runner tiếp tục chờ đúng giai đoạn.

## Bổ sung: demo bị từ chối kết nối (19/11/2026)

Đã kiểm tra trạng thái runtime khi người dùng báo `WinError 10061`: backend, PostgreSQL, RabbitMQ và analyzer API đều dừng. Log backend thể hiện shutdown bình thường; lỗi xảy ra trước bước xử lý webhook/HMAC. Lệnh demo trước đây gửi webhook ngay, không tự khởi động container hoặc kiểm tra backend có truy cập được hay chưa.

Đã khởi động lại stack bằng `docker compose up -d`, giữ nguyên volume. Cập nhật `scripts/demo.py` để chờ backend HTTP có xác thực tối đa 30 giây trước khi tạo công việc. Lỗi xác thực dừng ngay; lỗi cấu hình/kết nối dự kiến hiển thị hướng xử lý đã loại thông tin nhạy cảm và trả exit code 1. Bước kiểm tra này chỉ xác nhận backend HTTP truy cập được, chưa xác nhận broker/worker sẵn sàng; completion giả lập vẫn được kiểm tra riêng. Tài liệu nêu rõ phải chạy `dev-up` trước `demo` khi stack đã dừng. Không cần thay đổi API/schema/kiến trúc.

Kiểm chứng sau bản sửa:

- `python -m pytest analyzer/tests/test_demo.py -q`: 4 trường hợp regression pass, gồm phục hồi sau connection refused/lúc khởi động, thời hạn chờ hữu hạn kèm lỗi có hướng xử lý và 401/403 dừng ngay trước khi gửi webhook. Dùng HTTPX mock transport và đồng hồ giả lập.
- `CONTRACT_INTEGRATION=true python -m pytest analyzer/tests -q`: 20 pass, gồm xác minh artifact Java từ lần integration test trước. Không chạy lại Java integration tests cho bản sửa chỉ tác động script này.
- `mvn -B -q verify`: kiểm tra Java unit/build pass, gồm 8 unit tests.
- Ruff cho analyzer và kiểm tra `scripts/demo.py` với `--config analyzer/pyproject.toml`: pass; kiểm tra định dạng các file Python thay đổi cũng pass.
- `docker compose config --quiet`: pass.
- `./scripts/dev.ps1 demo`: pass trên stack thật đã khởi động lại; quan sát run `762445a7-26f9-4bfa-b761-049765da22c6` có `COMPLETED`, `executionMode=STUB`, risk bằng null và chưa thực thi test.

## Cập nhật ngôn ngữ tài liệu — 19/11/2026

Theo yêu cầu người dùng, đã chuyển tài liệu hiện có sang tiếng Việt và cập nhật quy tắc cho tài liệu tạo về sau trong `AGENTS.md` cùng mục 13 của đặc tả. Các file README tiếp tục bằng tiếng Anh. Code, tên trường, endpoint, enum, lệnh và đầu ra công cụ được giữ nguyên khi phù hợp.

Đã chuyển 8 tài liệu: đặc tả, AGENTS, kế hoạch, báo cáo này, hai ADR, tài liệu bảo mật và phần mô tả OpenAPI. Kiểm chứng bằng snapshot/checksum xác nhận 63 file cần giữ nguyên không thay đổi, bao gồm toàn bộ 10 README và mã nguồn/cấu hình/contract máy đọc nằm ngoài phần mô tả OpenAPI. Đã đối chiếu đủ 16 mục và hệ thống đánh số của đặc tả, tham chiếu kỹ thuật trong dấu backtick, URL và ví dụ JSON với bản gốc. Dùng SnakeYAML sẵn có để parse OpenAPI trước/sau, xác nhận chỉ thay tiêu đề/mô tả dành cho người đọc, không đổi cấu trúc contract.

Không chạy lại test ứng dụng cho lần cập nhật chỉ tác động tài liệu này. Các kết quả test ở trên là kết quả lịch sử của những lần triển khai/sửa lỗi đã nêu.
