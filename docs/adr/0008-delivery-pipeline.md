# ADR 0008: Pipeline CI/CD với self-hosted runner, image bất biến và rollback tự động

Trạng thái: Đã chấp nhận — 08/12/2026

## Quyết định

- Git flow: `feature/*` → PR vào `develop` → release PR `develop` → `main`; Conventional Commits cho commit và tiêu đề PR; merge commit.
- CI trên mỗi PR: kiểm tra PR, lint, test Java (PostgreSQL/RabbitMQ thật), test Python (coverage ≥ 80%, contract chéo ngôn ngữ, benchmark), test frontend, build image + Trivy + SBOM + E2E trên stack container. Sáu job là required checks qua ruleset.
- CD: image build **một lần** theo commit (`ghcr.io/<owner>/codescope/<svc>:sha-<commit>`) trên runner GitHub; deploy chạy trên **self-hosted runner** (label `codescope-deploy`) bằng `scripts/deploy.sh`: pre-check → backup DB (production) → pull → `compose up --wait` → smoke trong mạng compose → thành công thì dời tag `<env>-last-good`, thất bại thì tự rollback về `<env>-last-good` và job vẫn đỏ.
- `develop` → `development`, `main` → `production` (environment yêu cầu phê duyệt). `workflow_dispatch` cho phép deploy lại/rollback bất kỳ SHA đã build.
- Hai môi trường chạy song song trên cùng host, tách bằng tên project compose và port.

## Vì sao

- Vì image gắn với commit SHA nên thứ chạy ở production chính là thứ đã qua CI và rollback chỉ là đổi tag image, thay vì build lại trên máy deploy (không tái lập được).
- Vì runner nằm trên máy đích nên không cần mở SSH/port ra Internet, thay vì SSH từ runner GitHub vào VPS (phải lưu khóa SSH dưới dạng secret).
- Vì smoke chạy bằng chính image analyzer trong mạng compose nên máy runner không cần cài Python/httpx.

## Ràng buộc

- Flyway chỉ đi tiến: rollback image không rollback schema. Migration phải tương thích ngược với bản trước (expand/contract); nếu không, dùng backup trong `~/codescope-backups`.
- Hệ thống chưa có đăng nhập production: mọi port bind `127.0.0.1`. "Production" ở đây là môi trường tự host cho portfolio, không phải dịch vụ công khai.
- Đã diễn tập trên máy phát triển với registry cục bộ: bản phát hành hỏng bị phát hiện sau ~9 giây và tự rollback; log tại `docs/operations/evidence/cd-rollback-drill-2026-12-08.log`. Workflow GitHub Actions **chưa chạy trên GitHub** vì repo chưa có remote.
