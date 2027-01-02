# ADR 0011: Trace xuyên dịch vụ bằng OpenTelemetry và Tempo

Trạng thái: Đã chấp nhận — 02/01/2027. Thực hiện phần `observability` của đặc tả (§4, "Trace ID cho request/job xuyên dịch vụ và phân tích hiệu năng").

## Bối cảnh

Correlation ID đã nối được log giữa backend và worker, nhưng không cho biết một phân tích 70 giây tốn thời gian ở đâu. Phần khó là đoạn bất đồng bộ: request webhook kết thúc ngay sau khi ghi outbox, còn tiến trình relay publish event sau đó, ở một thread khác. Thư viện tự động không nối được hai đầu này.

## Quyết định

1. **Chuẩn OpenTelemetry, truyền bằng W3C `traceparent`.** Backend dùng starter của Spring Boot. Worker dùng SDK Python với span đặt tay ở các bước có ý nghĩa: `fetch snapshots`, `index base`, `index head`, `analyze impact`, `run tests`, `explain with model` và các lời gọi về backend.
2. **Trace đi cùng event qua outbox.** Cột `outbox_events.traceparent` (Flyway V4, nullable) lưu trace của request tạo event. Relay tiếp tục trace đó và gửi nó trong **header AMQP**. Payload `AnalysisRequestedV2` không đổi, nên worker bản cũ vẫn đọc được event và chỉ bỏ qua header.
3. **Lưu trace bằng Grafana Tempo** (một tiến trình, đĩa cục bộ, giữ 3 ngày), nằm trong profile `observability`. Tempo không mở cổng ra host; người dùng xem qua Grafana.
4. **Chỉ xuất khi có `OTLP_TRACES_ENDPOINT`.** `deploy.sh` và lệnh `observability` của dev script tự đặt biến này. Khi trống, không có gì được gửi đi. Tempo sập thì span bị bỏ, phân tích vẫn chạy.
5. **Span chỉ chứa định danh, số đếm và mã lỗi.** Micrometer mặc định ghi cả message và stack trace của exception, có thể chứa SQL hoặc payload. `RedactingSpanExporter` bỏ chúng trước khi gửi. Worker tắt việc ghi exception. `traceparent` chỉ gửi về backend của mình, không gửi tới GitHub hay dịch vụ model.
6. **Lấy mẫu 100%**, vì mỗi phân tích đều đáng xem và lưu lượng thấp. Request tới `/actuator` và vòng quét outbox mỗi giây không tạo trace.

## Phương án đã loại

- **Jaeger:** thêm một giao diện riêng, trong khi Grafana đã có sẵn.
- **OpenTelemetry Collector ở giữa:** chỉ có hai nguồn và một đích, nên thêm một tiến trình mà không thêm khả năng nào.
- **Đặt `traceparent` trong payload event:** contract v2 cấm trường lạ, nên phải tăng phiên bản contract chỉ vì một dữ liệu vận hành.
- **Tự động instrument cho Python:** sinh nhiều span cho từng lời gọi HTTP, kể cả tới GitHub, và gửi header trace ra ngoài.

## Hệ quả và giới hạn

- Thêm khoảng 12 gói Python và các thư viện OpenTelemetry cho Java; thêm một container giới hạn 384 MB cho mỗi môi trường bật `observability`.
- Trace của lần publish lại (broker sập rồi phục hồi) có nhiều span publish trong cùng một trace. Đó là chủ ý: nhìn thấy được số lần thử.
- `test-runner` không tạo span riêng vì mạng của nó cố ý không tới được Tempo. Span `run tests` ở worker bao trọn thời gian chạy sandbox.
- Trình duyệt không tạo trace; trace bắt đầu ở backend.
- Run tạo trước khi nâng cấp không có trace. Rollback về bản cũ an toàn vì cột mới nullable.
