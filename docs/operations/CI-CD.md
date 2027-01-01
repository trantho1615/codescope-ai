# Pipeline DevOps: từ commit tới production

Mỗi bước: yêu cầu → cách giải quyết → lệnh/file → kết quả mong đợi → bằng chứng nên chụp.

## Bước 1 — Git flow và quy ước commit

**Yêu cầu:** thay đổi đi qua review và kiểm tra tự động trước khi vào nhánh chạy thật.

**Cách làm:** `main` (production) ← `develop` (development) ← `feature/*`, `fix/*`, `docs/*`, `ci/*`. Không commit thẳng `main`/`develop`. Commit và tiêu đề PR theo Conventional Commits (`feat(indexer): ...`, `ci: ...`). Release = PR `develop → main` tên `chore: release vX.Y.Z`, merge commit (không squash).

Vì tag `<env>-last-good` và image đều gắn với commit SHA nên giữ merge commit giúp lịch sử release đọc được, thay vì squash làm mất commit gốc mà image đã build. `.gitattributes` ép LF cho `.sh`, vì runner Linux sẽ lỗi `\r: command not found` nếu script bị lưu CRLF trên Windows.

📸 Ảnh `git log --graph --oneline` thể hiện nhánh.

## Bước 2 — CI trên mỗi PR (`.github/workflows/ci.yml`)

CI chỉ chạy cho PR (và chạy tay), không chạy lại khi push vào `develop`/`main`: vì ruleset bắt buộc nhánh PR phải cập nhật theo nhánh đích, lần chạy trên PR đã kiểm tra đúng nội dung commit merge, nên chạy lại sau merge chỉ tốn thêm ~15 phút mà không chặn được deploy.

| Job (tên = required check) | Làm gì | Vì sao |
|---|---|---|
| PR validation | tiêu đề Conventional Commit, không file > 5 MB, không conflict marker, không file `.env`/`.pem` | chặn lỗi rẻ trước khi tốn phút chạy test |
| Lint | ruff check + format, eslint + tsc, hadolint, `docker compose config`, JSON hợp lệ | cùng lệnh chạy được ở máy (`dev.sh lint`) |
| Java tests (unit + integration) | `mvn verify -Pintegration` với service container PostgreSQL 18.7 + RabbitMQ 4.4.1 thật | không thay DB thật bằng H2 (AGENTS.md) |
| Python tests, contracts and benchmark | benchmark, pytest với coverage ≥ 80%, validate event do Java publish, mẫu contract tái lập được | phát hiện lệch contract giữa hai ngôn ngữ |
| Frontend tests and build | vitest + build | |
| Images, scan and end-to-end | build 4 image (kể cả `test-sandbox`), Trivy (fail khi có CRITICAL đã có bản vá), test sandbox thật (`pytest -m docker`), SBOM, dựng stack từ chính image đó, `smoke.py --broker-outage`, rồi bật profile `runner` và smoke lại (phải thấy `TEST_REGRESSION`) | kiểm thứ sẽ được deploy, không phải code nguồn |

Mỗi job ghi bảng kết quả vào Job Summary và upload báo cáo/log làm artifact 14 ngày. Action được pin theo commit SHA vì tag (`@v4`) có thể bị dời sang code khác; Dependabot cập nhật SHA hàng tuần.

✅ Mong đợi: 6 check xanh. 📸 Ảnh PR với 6 check, và một PR cố tình sai tiêu đề (vd `update stuff`) bị chặn đỏ.

## Bước 3 — Bảo vệ nhánh và môi trường (làm một lần)

```bash
gh auth login
bash scripts/setup-github.sh <owner>/<repo>
```

Script tạo ruleset (`.github/rulesets/protect-main-develop.json`: bắt buộc PR, 6 required checks, cấm force-push/xóa nhánh), environment `development` và `production` (production cần bạn phê duyệt, chỉ deploy từ nhánh được bảo vệ), biến port cho hai môi trường (development dải 18xxx, production dải 28xxx, để không trùng nhau và không trùng stack local dùng cổng mặc định) và secret ngẫu nhiên. Bản sao secret lưu ở `~/.codescope/*.secrets` (quyền 600) vì GitHub không cho đọc lại secret.

Lưu ý: ruleset trên repo private cần gói GitHub Team trở lên; với repo public thì miễn phí.

## Bước 4 — Self-hosted runner (máy chạy dev và prod)

Vì runner nằm ngay trên máy đích nên không cần mở SSH ra Internet hay lưu khóa SSH làm secret, thay vì dùng runner GitHub SSH vào VPS. Khuyến nghị chạy runner trong **WSL2 Ubuntu** (Docker Desktop bật WSL integration) vì workflow dùng bash.

```bash
# Trong WSL2 Ubuntu, thư mục riêng cho runner
mkdir ~/actions-runner && cd ~/actions-runner
# Tải gói runner theo hướng dẫn tại: Settings → Actions → Runners → New self-hosted runner (Linux x64)
./config.sh --url https://github.com/<owner>/<repo> --token <token> --labels codescope-deploy --name codescope-host
sudo ./svc.sh install && sudo ./svc.sh start
docker info >/dev/null && git --version   # runner cần docker và git, không cần Java/Python
```

Chỉ dùng runner này cho repo của bạn: self-hosted runner trên repo public có thể bị PR từ fork lợi dụng. Workflow deploy chỉ chạy khi push vào `develop`/`main` hoặc chạy tay, không chạy cho PR.

## Bước 5 — CD (`.github/workflows/deploy.yml`)

```
push develop ──► plan ──► build (runner GitHub) ──► deploy development (self-hosted)
push main    ──► plan ──► build ──► [phê duyệt] ──► deploy production (self-hosted)
workflow_dispatch(environment, ref) ──► deploy lại / rollback bất kỳ SHA đã build
```

1. **Plan**: xác định môi trường, SHA, danh sách commit kể từ `<env>-last-good` → Job Summary.
2. **Build**: build và push `ghcr.io/<owner>/codescope/{backend,analyzer,frontend,test-sandbox}:sha-<commit>` kèm provenance + SBOM; bỏ qua image đã tồn tại (rollback không build lại).
3. **Deploy** (`scripts/deploy.sh`, `concurrency` theo môi trường, không hủy giữa chừng):
   - ghi env file từ secret/biến của environment (quyền 600, xóa sau job);
   - production: `pg_dump` vào `~/codescope-backups` (giữ 10 bản mới nhất);
   - `docker compose pull` + `up --wait` (mọi dịch vụ có healthcheck); khi biến environment `RUNNER_ENABLED=true` (kèm secret `RUNNER_TOKEN`, biến `RUNNER_REPOSITORY_ALLOWLIST`) thì pull thêm `test-sandbox` và bật profile `runner` (ADR 0009);
   - smoke chạy **bên trong** mạng compose bằng image analyzer: chế độ `full` (webhook fixture tới báo cáo) hoặc `readonly` khi môi trường dùng repo GitHub thật;
   - thành công → dời tag `<env>-last-good`; thất bại → tự rollback về `<env>-last-good`, smoke lại, **job vẫn đỏ**;
   - upload log 90 ngày, comment ✅/❌ lên commit, Slack nếu có secret `SLACK_WEBHOOK_URL`.

Vì image gắn với SHA và đã qua CI nên thứ chạy ở production chính là thứ đã được kiểm, và rollback chỉ là đổi tag image, thay vì build lại trên máy deploy.

**Rollback tay:** Actions → Deploy → Run workflow → chọn môi trường, `ref` = SHA cần quay về (lấy bằng `git rev-list -n1 production-last-good`).

## Bước 6 — Đo lường (`deploy-metrics.yml`) và quét định kỳ (`security.yml`)

Sau mỗi lần deploy và hàng tuần: số lần deploy, tỉ lệ thành công, số lần trong 30 ngày, thời gian phục hồi trung bình (từ lần thất bại tới lần thành công kế tiếp) theo từng môi trường, kèm bảng 20 lần gần nhất. `security.yml` quét repo (dependency, secret, cấu hình IaC) và image đang chạy ở mỗi môi trường mỗi tuần, vì CVE mới xuất hiện cả khi code không đổi.

## Bước 7 — Chứng minh (đã làm trên máy phát triển)

Diễn tập ngày 08/12/2026 với registry cục bộ thay cho GHCR, bản sao repo có 2 commit: A (tốt) và B (backend crash khi khởi động).

| Bước | Kết quả quan sát |
|---|---|
| Deploy A | `compose up --wait` xanh, 26 smoke check pass, `DEPLOYED` |
| Deploy B | lỗi phát hiện sau ~9 giây, `ROLLBACK to development-last-good = A`, 26 smoke check pass trên A, script thoát mã 1 |
| Sau rollback | cả 6 dịch vụ chạy image `sha-A`, healthy; dữ liệu run giữ nguyên |
| Backup | `pg_dump` qua compose cho file 9.6 KB |

Log gốc: `docs/operations/evidence/cd-rollback-drill-2026-12-08.log`. Trên GitHub, tái hiện bằng một PR cố tình làm backend không khởi động được (vd. xóa biến bắt buộc trong `application.yaml`) merge vào `develop`, chụp job đỏ + log rollback, rồi revert.

## Xử lý sự cố

| Lỗi | Nguyên nhân | Cách sửa |
|---|---|---|
| `\r: command not found` trên runner | script lưu CRLF | đã có `.gitattributes`; chạy `git add --renormalize .` |
| Job deploy chờ mãi "Waiting for a runner" | runner offline hoặc thiếu label `codescope-deploy` | `sudo ./svc.sh status`, kiểm tra label |
| `Environment 'x' is missing POSTGRES_PASSWORD` | chưa chạy `setup-github.sh` hoặc thiếu secret | thêm secret vào environment |
| `denied` khi pull từ GHCR | package private và runner dùng token không đủ quyền | workflow đã login bằng `GITHUB_TOKEN` với `packages: read`; kiểm tra package đã liên kết repo |
| `Bind for 127.0.0.1:<port> failed: port is already allocated` | hai môi trường (hoặc stack local) trùng cổng | dùng dải 18xxx/28xxx của `setup-github.sh`; `docker ps --format "{{.Names}} {{.Ports}}"` để tìm container giữ cổng |
| RabbitMQ mất vhost/queue sau khi tạo lại container | hostname container đổi → node mới | `compose.yaml` đã cố định `hostname: rabbitmq` |
| Trivy fail CRITICAL | base image có CVE đã có bản vá | Dockerfile đã `apt-get upgrade`/`apk upgrade`; rebuild để lấy bản vá mới |

## Lệnh hằng ngày

```bash
bash scripts/dev.sh dev-up          # build + chạy stack local
bash scripts/dev.sh lint
bash scripts/dev.sh test            # Java + Python + frontend + benchmark
bash scripts/dev.sh smoke --broker-outage
bash scripts/dev.sh observability   # Prometheus :9090, Grafana :3001
```
