# ADR 0005: Vòng đời run, event V2, supersede và retry

Trạng thái: Đã chấp nhận — 08/12/2026. Thay thế phần STUB của ADR 0002 (phần xác thực bằng token vẫn giữ).

## Quyết định

- Event `AnalysisRequestedV2` (thêm `repositoryFullName`, `attempt`, bỏ `executionMode: STUB`). V1 không còn consumer: migration V2 đánh dấu event V1 chưa publish là `RETIRED_V1` và run STUB đang chờ là `FAILED/STUB_RETIRED`, thay vì để chúng rơi âm thầm vào DLQ.
- Worker gọi `POST /internal/v1/analyses/{id}/start` (QUEUED→RUNNING) rồi `POST .../result` (RUNNING→COMPLETED|PARTIAL|FAILED). Mọi lời gọi gắn với `current_event_id` của run: event cũ → `409 STALE_EVENT`; `start` lặp khi RUNNING được chấp nhận (redelivery sau crash); `result` lặp → 204 không ghi lại.
- Khi webhook tạo run cho head mới, các run QUEUED/RUNNING khác của PR thành `SUPERSEDED`, `pull_requests.latest_run_id` trỏ tới run mới; kết quả của run bị supersede bị từ chối (`409`), nên kết quả cũ không bao giờ được công bố là hiện tại.
- **PR quay lại head cũ** (A → B → A, sửa 02/01/2027): webhook trỏ PR về run của A và supersede B. Nếu run A đã bị supersede khi chưa xong thì nó được xếp hàng lại (attempt+1); nếu đã có kết quả thì dùng lại kết quả đó. Trước đó PR vẫn trỏ vào B và run A không thể chạy lại bằng bất kỳ cách nào.
- Retry: `POST /api/v1/pulls/{id}/analyses` chỉ xếp hàng lại run `FAILED` của head hiện tại (attempt+1, event mới, tối đa 5). Event chưa publish của attempt cũ được đánh dấu `SUPERSEDED_BY_RETRY`. Partial unique index đảm bảo mỗi run có tối đa một event đang chờ.
- `run_transitions` ghi lịch sử chuyển trạng thái (actor, lý do) để kiểm toán.
- Worker xử lý phân tích ngoài IOLoop thread của Pika (`prefetch=1`, ack/nack thread-safe), vì phân tích có thể dài hơn heartbeat; thay vì xử lý trong callback như bản Phase 1.

## Đánh đổi

Thứ tự webhook không đảm bảo: một delivery của head cũ đến muộn có thể supersede run của head mới. Vì GitHub gửi `synchronize` gần như theo thứ tự, và sự kiện kế tiếp của PR (push hoặc reopen) sẽ đưa head đúng trở lại, chấp nhận rủi ro này thay vì gọi GitHub API để đối chiếu head mỗi lần (cần credentials, rate limit). Đã ghi trong giới hạn.
