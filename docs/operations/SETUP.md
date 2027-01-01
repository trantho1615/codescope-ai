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
| `SOURCE_MODE` | `fixture` | `github`: tải tarball qua GitHub App (cần `GITHUB_APP_ID`, `GITHUB_APP_PRIVATE_KEY` dạng một dòng với `\n`) |
| `CHECKS_ENABLED` | `false` | tạo GitHub Check Run (neutral) sau mỗi phân tích |
| `RUNNER_ENABLED` | `false` | chạy test được chọn trong sandbox cô lập (ADR 0009). Cần `RUNNER_TOKEN` (≥ 16 ký tự), `RUNNER_REPOSITORY_ALLOWLIST` (`fixture:*` hoặc `owner/repo`), profile `runner` và image sandbox: `docker build -f infrastructure/test-sandbox.Dockerfile -t codescope/test-sandbox:local .` rồi `docker compose --profile runner up -d`. Tùy chọn `RUNNER_MAX_TESTS` (20), `RUNNER_TIMEOUT_SECONDS` (180) |
| `LLM_ENABLED` / `LLM_PROVIDER` | `false` / `disabled` | `openai-compatible` + `LLM_BASE_URL` (HTTPS, hoặc HTTP với localhost) + `LLM_MODEL` + `LLM_API_KEY` (bỏ trống nếu máy chủ không cần); hoặc `fake` để thử luồng. Tùy chọn `LLM_INPUT_USD_PER_MTOK`/`LLM_OUTPUT_USD_PER_MTOK` để ước tính chi phí |

Với `SOURCE_MODE=github`, cặp `installationId:repositoryId` của repo phải nằm trong `ALLOWED_GITHUB_PAIRS`, và webhook GitHub phải tới được backend (vd. qua tunnel) — không mở cổng backend trực tiếp ra Internet vì chưa có đăng nhập production.
