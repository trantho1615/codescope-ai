# Runbook vận hành

Mỗi môi trường là một project compose `codescope-<env>` trên host chạy self-hosted runner. Lệnh dưới đây chạy trong thư mục làm việc của runner (hoặc bản checkout repo) với env file của môi trường đó:

```bash
export ENV=production P=codescope-production ENV_FILE=~/.codescope/prod.env   # tự tạo từ secret
dc() { IMAGE_TAG=sha-$(git rev-list -n1 $ENV-last-good) docker compose -p $P --env-file $ENV_FILE "$@"; }
```

`dc` ở trên chỉ dùng để xem, `exec`, `start`/`stop`/`restart`. Đừng `dc up` với riêng `compose.yaml`: container sẽ được tạo lại với cấu hình mount từ thư mục checkout. Muốn tạo lại container thì chạy `scripts/deploy.sh` (nó thêm `compose.deploy.yaml`).

## Kiểm tra nhanh

| Câu hỏi | Lệnh |
|---|---|
| Đang chạy phiên bản nào? | `git rev-list -n1 production-last-good`; `dc ps` |
| Có khỏe không? | `curl -fsS 127.0.0.1:${BACKEND_PORT}/actuator/health/readiness` |
| Run nào đang kẹt? | `dc exec -T postgres psql -U codescope -c "SELECT status,count(*) FROM analysis_runs GROUP BY 1"` |
| Outbox có tồn đọng? | `... -c "SELECT event_type,count(*),max(attempts),max(last_error) FROM outbox_events WHERE published_at IS NULL GROUP BY 1"` |
| Log theo correlation ID | `dc logs backend worker | grep <correlationId>` |
| Một phân tích chậm ở bước nào? | Grafana → dashboard CodeScope → bảng "Recent analyses" → mở trace. Hoặc Explore → Tempo, truy vấn `{span.codescope.run_id="<runId>"}` |

## Cảnh báo → hành động

| Alert (Prometheus) | Ý nghĩa | Làm gì |
|---|---|---|
| BackendDown | backend không scrape được 2 phút | `dc logs --tail 200 backend`; thường do DB/broker; `dc start rabbitmq postgres` rồi `dc restart backend worker` |
| WorkerNotConsuming | không worker nào sẵn sàng | `dc logs worker`; worker tự thoát khi mất broker và được restart; kiểm tra RabbitMQ |
| OutboxBacklog | > 20 event chưa publish trong 10 phút | xem `last_error`: `ConnectException` = broker sập; `GitHubException` = GitHub/credentials. Outbox tự retry, backoff tối đa 5 phút |
| CheckRunAbandoned | GitHub từ chối một Check Run 10 lần với 400/404/410/422 nên outbox đã bỏ | `SELECT aggregate_id, last_error FROM outbox_events WHERE last_error LIKE 'GAVE_UP%'`. 404: App chưa cài trên repo; 422: nội dung sai, báo lỗi cho người phát triển. Alert tắt khi backend khởi động lại |
| AnalysisFailureRateHigh | > 20% phân tích FAILED/DLQ | `error_code` của run: `INDEXER_TIMEOUT` (repo quá lớn, tăng `INDEXER_TIMEOUT_SECONDS`), `SOURCE_*` (GitHub/quyền), `INDEXER_KILLED_9` (hết bộ nhớ), `ANALYSIS_ERROR` (lỗi trong worker, xem `analysis_error` trong log) |
| DeadLetterQueueNotEmpty | có message trong `codescope.analysis.dlq` | xem bên dưới |
| TraceStoreDown | Tempo không scrape được 10 phút | phân tích không bị ảnh hưởng, chỉ mất trace mới; `dc logs --tail 50 tempo`, `dc restart tempo` |
| Http5xxRate | backend trả 5xx | tìm `request_failed` trong log, lấy `errorType` + `correlationId` |

Alertmanager chưa được triển khai: alert xem tại `http://127.0.0.1:${PROMETHEUS_PORT}/alerts`.

## RabbitMQ/Prometheus thoát mã 127 sau khi khởi động lại máy

- **Dấu hiệu:** `docker inspect <container> --format '{{.State.Error}}'` báo `not a directory: Are you trying to mount a directory onto a file`. Worker restart liên tục, backend `unhealthy`.
- **Nguyên nhân (02/01/2027, production v0.1.4):** các bản tới v0.1.4 mount file cấu hình từ thư mục làm việc của runner trong WSL. Docker Desktop khởi động trước khi WSL sẵn sàng nên nguồn mount chưa tồn tại. Thư mục đó còn bị lần deploy kế tiếp của môi trường khác ghi đè.
- **Khôi phục tạm trên bản cũ:** mở WSL, rồi `docker restart codescope-production-rabbitmq-1 codescope-production-prometheus-1 codescope-production-grafana-1`. Nếu vẫn lỗi mount thì chạy lại workflow Deploy cho SHA đang chạy.
- **Sửa dứt điểm:** `compose.deploy.yaml` chép cấu hình vào trong container lúc tạo. CI chặn mọi bind mount từ host trong bản deploy, trừ Docker socket (`scripts/ci/check_deploy_mounts.py`).

## Xử lý DLQ

Message vào DLQ khi worker không gọi được backend sau 3 lần, hoặc event sai contract. Run vẫn ở `QUEUED`/`RUNNING`.

1. Sửa nguyên nhân (log worker có `analysis_dead_lettered runId=... reason=...`).
2. Cách đơn giản nhất: đánh dấu run lỗi rồi yêu cầu phân tích lại qua API (tạo event mới, an toàn với at-least-once):
   ```sql
   UPDATE analysis_runs SET status='FAILED', error_code='OPERATOR_RESET', completed_at=now() WHERE id='<runId>' AND status IN ('QUEUED','RUNNING');
   ```
   ```bash
   curl -X POST -H "Authorization: Bearer $DEV_API_TOKEN" 127.0.0.1:$BACKEND_PORT/api/v1/pulls/<prId>/analyses
   ```
3. Xóa message trong DLQ qua giao diện RabbitMQ (`127.0.0.1:${RABBITMQ_MGMT_PORT}`). Message cũ nếu lỡ được replay sẽ bị backend từ chối `STALE_EVENT` và worker acknowledge — không gây xử lý trùng.

## Rollback

- Tự động: deploy thất bại → `scripts/deploy.sh` quay về `<env>-last-good`.
- Thủ công: Actions → Deploy → Run workflow (`environment`, `ref` = SHA cũ).
- Không có GitHub: `ENV_FILE=... IMAGE_REGISTRY=ghcr.io/<owner>/codescope bash scripts/deploy.sh production <sha>`.
- **Schema:** Flyway không rollback. Nếu bản lỗi đã chạy migration không tương thích với bản cũ, khôi phục backup:
  ```bash
  dc stop backend worker
  gunzip -c ~/codescope-backups/codescope-production-<thời điểm>.sql.gz | dc exec -T postgres psql -U codescope -d codescope_restore  # khôi phục vào DB mới, kiểm tra trước
  ```
  Quy tắc phòng ngừa: migration phải expand/contract (thêm cột nullable trước, bỏ cột ở release sau).

## Backup

Mỗi lần deploy production tạo `~/codescope-backups/codescope-production-<UTC>-<sha>.sql.gz`, giữ 10 bản. Backup chưa được sao ra máy khác; với dữ liệu quan trọng cần đồng bộ thư mục này ra ngoài host.

## Bằng chứng diễn tập

`docs/operations/evidence/cd-rollback-drill-2026-12-08.log` — release hỏng bị phát hiện và rollback tự động.
