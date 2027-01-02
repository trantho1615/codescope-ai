# Cài đặt và chạy local (≤ 30 phút)

Yêu cầu: Docker Desktop (Windows, bật WSL2) hoặc Docker Engine + Compose v2 (Linux). Chỉ để chạy test trên host: JDK 25, Maven 3.9, Python 3.13, Node 24. Không cần API key nào.

## 1. Cấu hình

```bash
cp .env.example .env
# Thay mọi giá trị "replace-..." bằng chuỗi ngẫu nhiên ≥ 24 ký tự, API và worker token phải khác nhau:
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

## 2. Chạy stack

```powershell
.\scripts\dev.ps1 dev-up          # Windows PowerShell
```
```bash
bash scripts/dev.sh dev-up         # Linux / WSL2
```

Lần đầu build mất ~5–10 phút. Kết quả mong đợi: 6 container `healthy` (`docker compose ps`).

## 3. Thử một PR mẫu

```bash
python -m venv .venv && .venv/bin/pip install -r analyzer/requirements-dev.txt   # Windows: .venv\Scripts\pip
.venv/bin/python scripts/demo.py discount-body-change
```

Script ký webhook bằng secret local, chờ phân tích xong, in đường dẫn báo cáo `http://127.0.0.1:3000/runs/<id>`. Mở link, nhập `DEV_API_TOKEN` trong `.env`. Các case khác: thư mục `benchmark/cases/`.

## 4. Kiểm tra toàn bộ

```bash
bash scripts/dev.sh test                    # Java + Python + frontend + benchmark
.venv/bin/python scripts/smoke.py --broker-outage   # E2E trên stack đang chạy (tạm dừng RabbitMQ)
bash scripts/dev.sh observability           # Prometheus 127.0.0.1:9090, Grafana 127.0.0.1:3001
```

## Cổng (đều bind 127.0.0.1)

| Dịch vụ | Cổng |
|---|---|
| UI | 3000 |
| Backend API | 8080 |
| Analyzer API | 8000 |
| PostgreSQL / RabbitMQ / quản trị RabbitMQ | 5432 / 5672 / 15672 |
| Prometheus / Grafana (profile observability) | 9090 / 3001 |

## Chế độ tùy chọn

| Biến | Mặc định | Tác dụng |
|---|---|---|
| `SOURCE_MODE` | `fixture` | `github`: tải tarball qua GitHub App (cần `GITHUB_APP_ID`, `GITHUB_APP_PRIVATE_KEY` dạng một dòng với `\n`). `github-public`: tải ẩn danh repo công khai trong allowlist, không cần App |
| `CHECKS_ENABLED` | `false` | tạo GitHub Check Run (neutral) sau mỗi phân tích |
| `RUNNER_ENABLED` | `false` | chạy test được chọn trong sandbox cô lập (ADR 0009). Cần `RUNNER_TOKEN` (≥ 16 ký tự), `RUNNER_REPOSITORY_ALLOWLIST` (`fixture:*` hoặc `owner/repo`), profile `runner` và image sandbox: `docker build -f infrastructure/test-sandbox.Dockerfile -t codescope/test-sandbox:local .` rồi `docker compose --profile runner up -d`. Tùy chọn `RUNNER_MAX_TESTS` (20), `RUNNER_TIMEOUT_SECONDS` (180) |
| `LLM_ENABLED` / `LLM_PROVIDER` | `false` / `local` | `cloud` (API trả phí) hoặc `local` (model trên máy), xem mục dưới; `fake` để thử luồng |
| `ANALYSIS_EXCLUDED_PATHS` | trống | thư mục bỏ qua khi lấy source từ GitHub, ngăn cách bằng dấu phẩy. Báo cáo ghi `PATH_EXCLUDED:<thư mục>` |

Với `SOURCE_MODE=github`, cặp `installationId:repositoryId` của repo phải nằm trong `ALLOWED_GITHUB_PAIRS`, và webhook GitHub phải tới được backend (vd. qua tunnel) — không mở cổng backend trực tiếp ra Internet vì chưa có đăng nhập production.

## Bật LLM: chỉ điền model và API key

Hai cấu hình có sẵn trong `.env` (chép từ `.env.example`). Điền cả hai cũng được, `LLM_PROVIDER` chọn cái đang dùng.

| | `cloud` (trả phí) | `local` (trên máy, miễn phí) |
|---|---|---|
| Bạn điền | `LLM_CLOUD_MODEL`, `LLM_CLOUD_API_KEY` | `LLM_LOCAL_MODEL` (key thường để trống) |
| URL có sẵn | `https://api.openai.com/v1`, đổi được sang dịch vụ khác cùng kiểu API | `http://host.docker.internal:11434/v1` (Ollama; LM Studio dùng cổng 1234) |
| Dữ liệu gửi đi | tên symbol, chữ ký, tên test ra dịch vụ ngoài; không gửi thân code | không rời máy |

```powershell
# Sau khi sửa .env: LLM_ENABLED=true, LLM_PROVIDER=local hoặc cloud
docker compose up -d backend worker
docker compose exec worker python -m app.llm.check     # gọi thử một ví dụ giả, in trạng thái và gợi ý sửa lỗi
```

- Model phải hỗ trợ đầu ra theo JSON Schema. Với `cloud`, khai báo thêm `LLM_CLOUD_INPUT_USD_PER_MTOK`/`LLM_CLOUD_OUTPUT_USD_PER_MTOK` nếu muốn báo cáo ước tính chi phí.
- Ollama mặc định có cửa sổ 4096 token và **âm thầm cắt** phần đầu prompt khi vượt quá. Vì vậy prompt local bị giới hạn 7000 ký tự; phần bị bỏ được báo bằng `LLM_CONTEXT_SHORTENED`. Muốn gửi nhiều hơn: tăng `OLLAMA_CONTEXT_LENGTH` của Ollama rồi tăng `LLM_LOCAL_MAX_CONTEXT_CHARS`.
- Lỗi LLM không làm hỏng báo cáo. Cảnh báo ghi rõ lý do, ví dụ `LLM_FAILED_HTTP_401` là sai key.
- Trên môi trường deploy: đặt cùng tên dưới dạng GitHub environment variable; riêng key là secret `LLM_CLOUD_API_KEY`.

## Phân tích PR thật của một repo công khai

Không cần GitHub App, tunnel hay mở cổng: script đọc PR từ API công khai của GitHub rồi gửi vào backend đúng sự kiện đã ký mà GitHub sẽ gửi. Ví dụ với chính repo này (ID `1488476022`; số `1` phía trước chỉ là chỗ giữ cho installation ID):

```powershell
$env:SOURCE_MODE = "github-public"
$env:ALLOWED_GITHUB_PAIRS = "1001:2001,1:1488476022"
$env:ANALYSIS_EXCLUDED_PATHS = "benchmark"     # fixture Java không phải code sản phẩm
docker compose up -d backend worker
.venv\Scripts\python scripts/analyze_pr.py 57
```

- Chế độ này chỉ đọc, không ghi gì lên GitHub. Muốn có Check Run ngay trên PR thì cần GitHub App (`SOURCE_MODE=github`, `CHECKS_ENABLED=true`).
- Test của PR không được chạy (`SKIPPED`): runner cô lập chưa hỗ trợ Maven nhiều module như repo này.
- Quay lại fixture: xóa ba biến trên (`Remove-Item Env:SOURCE_MODE, Env:ALLOWED_GITHUB_PAIRS, Env:ANALYSIS_EXCLUDED_PATHS`) rồi chạy lại `docker compose up -d backend worker`.
