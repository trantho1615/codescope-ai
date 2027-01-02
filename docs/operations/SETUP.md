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
bash scripts/dev.sh observability           # Prometheus 127.0.0.1:9090, Grafana 127.0.0.1:3001 (metrics + trace)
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
| `OTLP_TRACES_ENDPOINT` | trống | nơi nhận trace (ADR 0011). Lệnh `observability` tự đặt thành `http://tempo:4318/v1/traces`; trống là tắt |
| `ANALYSIS_EXCLUDED_PATHS` | trống | thư mục bỏ qua khi lấy source từ GitHub, ngăn cách bằng dấu phẩy. Báo cáo ghi `PATH_EXCLUDED:<thư mục>` |

Với `SOURCE_MODE=github`, cặp `installationId:repositoryId` của repo phải nằm trong `ALLOWED_GITHUB_PAIRS`, và webhook GitHub phải tới được backend (vd. qua tunnel) — không mở cổng backend trực tiếp ra Internet vì chưa có đăng nhập production.

## Tạo GitHub App để có Check Run ngay trên PR

Cần khoảng 10 phút. Không cần tunnel hay mở cổng: `scripts/analyze_pr.py` gửi sự kiện đã ký vào backend trên máy, còn backend gọi ra GitHub bằng token thật của App.

1. Mở <https://github.com/settings/apps/new> và điền:
   - **GitHub App name:** tên bất kỳ chưa ai dùng, ví dụ `codescope-<tên của bạn>`. **Homepage URL:** địa chỉ repo.
   - **Webhook:** bỏ chọn **Active**.
   - **Repository permissions:** **Contents** = Read-only, **Pull requests** = Read-only, **Checks** = Read and write. Metadata tự là Read-only. Không cấp thêm quyền nào.
   - **Where can this GitHub App be installed?** chọn **Only on this account**.
2. Bấm **Create GitHub App**. Ghi lại **App ID** ở đầu trang. Kéo xuống **Private keys** → **Generate a private key**, trình duyệt tải về một file `.pem`.
3. Menu trái **Install App** → **Install** → **Only select repositories** → chọn repo này. URL sau khi cài có dạng `github.com/settings/installations/<số>`; số đó là **installation ID**.
4. Ghi khóa vào `.env` mà không hiện nó ra màn hình (sửa đường dẫn file):

   ```powershell
   $pem = "$HOME\Downloads\<tên file>.private-key.pem"
   $key = (Get-Content $pem) -join '\n'
   (Get-Content .env) | Where-Object { $_ -notmatch '^GITHUB_APP_PRIVATE_KEY=' } | Set-Content .env
   Add-Content .env "GITHUB_APP_PRIVATE_KEY='$key'"
   ```

5. Sửa tiếp trong `.env` (mỗi biến chỉ một dòng):

   ```
   SOURCE_MODE=github
   CHECKS_ENABLED=true
   GITHUB_APP_ID=<App ID>
   ALLOWED_GITHUB_PAIRS=1001:2001,<installation ID>:1488476022
   ANALYSIS_EXCLUDED_PATHS=benchmark
   ```

6. Chạy với một PR **đang mở** rồi xem tab **Checks** của PR đó:

   ```powershell
   docker compose up -d --build --wait
   .venv\Scripts\python scripts/analyze_pr.py <số PR>
   ```

Kết quả mong đợi: một check tên **CodeScope AI**, trạng thái neutral (màu xám), không chặn merge. Link "Details" trỏ về `PUBLIC_UI_URL` nên chỉ mở được trên máy này.

| Hiện tượng | Nguyên nhân thường gặp |
|---|---|
| backend không khởi động | thiếu App ID hoặc khóa bị cắt dòng; làm lại bước 4 và 5 |
| webhook trả 403 | cặp trong `ALLOWED_GITHUB_PAIRS` sai hoặc backend chưa được tạo lại |
| run `FAILED` với `GITHUB_UNAVAILABLE` | xem `docker compose logs backend`, dòng `github_token_failed status=...`: 401 là sai App ID hoặc đồng hồ máy lệch; 404/422 là sai installation ID, App chưa cài vào repo hoặc thiếu quyền |
| phân tích xong nhưng không có check, outbox báo `GitHubException` | thiếu quyền Checks = Read and write; đổi quyền xong phải chấp nhận lại ở trang installation |

Khóa `.pem` cho phép đóng vai App. Xóa file tải về sau bước 4; nếu lộ thì vào trang App xóa khóa và tạo khóa mới. Trên môi trường deploy, đặt biến `APP_ID`, `SOURCE_MODE`, `CHECKS_ENABLED`, `ALLOWED_GITHUB_PAIRS`, `ANALYSIS_EXCLUDED_PATHS`, và secret `APP_PRIVATE_KEY` (dán nguyên nội dung file, nhiều dòng cũng được).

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
