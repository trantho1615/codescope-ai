# Kế hoạch triển khai: runner chạy test cô lập

**Mục tiêu:** chạy thật các test được chọn cho fixture trong allowlist, bên trong sandbox không mạng. Mỗi test ghi PASS/FAIL/ERROR/TIMEOUT kèm bằng chứng. Test FAIL được so với base để tạo `TEST_REGRESSION`.

**Kiến trúc:** service `test-runner` dùng lại image analyzer, chạy bằng lệnh `python -m app.runner.main`. Service này gọi Docker qua `docker-socket-proxy` (TCP 2375, nội bộ). Worker gửi snapshot dạng tar.gz qua HTTP và nhận kết quả theo contract `test-runner-v1`. Sandbox dùng image riêng `test-sandbox` (JDK 25 + Maven, có sẵn repository offline).

**Công nghệ:** Python 3.13 (FastAPI, httpx, defusedxml mới), Docker Engine API v1.47 qua proxy, Maven 3.9 `maven.repo.local.tail`, Flyway, Spring Boot, React.

**Thiết kế:** `docs/design/isolated-test-runner.md`. Đọc file đó cùng với kế hoạch này.

## Ràng buộc chung

- `RUNNER_ENABLED=false` là mặc định ở mọi nơi: compose, `.env.example`, deploy. Khi tắt, kết quả phải giống hệt hôm nay, tức test đều SKIPPED với `SKIP_REASON` cũ.
- Cấu hình sandbox bắt buộc:
  - `NetworkMode=none`, `ReadonlyRootfs=true`, `CapDrop=["ALL"]`, `SecurityOpt=["no-new-privileges:true"]`, `Privileged=false`, `User="10001:10001"`.
  - `PidsLimit=256`, `Memory=1073741824`, `MemorySwap=1073741824`, `NanoCpus=1000000000`.
  - Tmpfs `/tmp:size=64m`, volume của lần chạy mount tại `/workspace`. Không có `Binds` nào.
- Giới hạn chạy: 20 test mỗi run (`RUNNER_MAX_TESTS`), timeout tổng 180 s (`RUNNER_TIMEOUT_SECONDS`). Archive tối đa 20 MB, báo cáo surefire tối đa 5 MB, `logExcerpt` tối đa 4000 ký tự.
- Bảo mật:
  - Worker và backend không có biến hay volume nào liên quan Docker.
  - Chỉ `docker-socket-proxy` mount `/var/run/docker.sock`, và mount read-only.
  - `test-runner` không nhận `WORKER_TOKEN`, credentials GitHub hay DB.
- Test đã chạy bắt buộc có `runnerImageDigest`. LLM và quy tắc không bao giờ ghi PASS/FAIL.
- Tài liệu viết tiếng Việt, README giữ tiếng Anh. Commit theo Conventional Commits. Không thêm trailer ghi công.

## Điểm cần soi khi review

1. Cả lớp test class biến mất ở head (đổi tên hoặc xoá): test phải là `ERROR`, lý do "not reported", không được ra PASS.
2. Test tham số hoá hoặc `@Nested` (surefire ghi `name="m(int)[1]"` hoặc classname có `$`): gộp về cùng id. Một lần chạy con FAIL thì cả test FAIL.
3. Runner bận, chết hoặc trả 5xx: worker ghi `ERROR` với lý do "runner unavailable". Run vẫn `COMPLETED`, điểm `complete=false`, không dead-letter.
4. Môi trường dev và prod dùng chung dockerd: runner chỉ liệt kê và dọn container/volume có label `codescope.env` bằng env của chính mình.
5. Repo không có `pom.xml` ở gốc, hoặc có `<modules>`: mọi test `SKIPPED`, lý do "unsupported build", không gọi sandbox.

---

### Task 1: fixture build được và sandbox image (kèm spike)

**Files:**
- Modify: `benchmark/fixtures/repos/{orders-service,inventory-service}/base/pom.xml`. Thêm junit-jupiter 5.13.x (scope test), surefire 3.5.x, `maven.compiler.release=25`, UTF-8. Đổi ghi chú thành "Owned fixture: indexed statically; its tests run only inside the isolated sandbox".
- Create: `infrastructure/test-sandbox.Dockerfile`. Base `maven:3.9.16-eclipse-temurin-25` pin theo digest. COPY hai fixture base, chạy `mvn -B -q -Dmaven.repo.local=/opt/m2 test`, rồi xoá mã nguồn. `chmod -R a-w /opt/m2`, `USER 10001`, `WORKDIR /workspace`. Entrypoint là `/usr/local/bin/run-tests` (script sh: nhận filter ở `$1`, chạy lệnh Maven trong thiết kế §5, ghi exit code ra `/workspace/.exit`).
- Modify: `benchmark/manifest.json` (sinh lại bằng `run_benchmark.py`).

- [ ] Spike bằng `docker` CLI:
  - Tạo volume, rồi `docker create --read-only --network none -v vol:/workspace test-sandbox`.
  - `docker cp` mã nguồn inventory base vào `/workspace`, sau đó start.
  - Kỳ vọng: chép được khi container chưa start, tất cả test PASS, có `target/surefire-reports/*.xml`.
  - Nếu không chép được: đổi sang container phụ `busybox` để chép (có cùng cờ) và ghi lại quyết định trong ADR 0009.
- [ ] Tìm case làm hỏng test: chạy sandbox trên head của từng case `inv-*`, ghi lại case nào FAIL. Mục đích là chọn case cho e2e (thiết kế §8), ví dụ `inv-standard-limit-change`. Nếu không có case nào FAIL thì thêm case `runner-standard-policy-regression` với `"split": "runner"`, và `run_benchmark.py` bỏ qua split này.
- [ ] Chạy `python benchmark/run_benchmark.py`. Kỳ vọng exit 0, số liệu không đổi, `manifest.json` đổi hash.
- [ ] Commit: `build(runner): make the owned fixtures buildable and add the offline test sandbox image`.

### Task 2: parse báo cáo surefire và filter Maven

**Files:** Create `analyzer/app/execution/{__init__,model,surefire}.py`. Test: `analyzer/tests/test_surefire.py`. Thêm `defusedxml` vào `analyzer/requirements*.txt` qua `scripts/lock-python.py`.

**Interfaces (Produces):**
- `model.Outcome(status: str, duration_ms: int | None, reason: str)`: dataclass frozen, `status` thuộc {PASS, FAIL, ERROR, TIMEOUT, SKIPPED}.
- `surefire.maven_filter(test_ids: list[str]) -> str`: ví dụ `a.B#m()` và `a.B#n(int)` thành `a.B#m+n`, các class nối bằng dấu phẩy, giữ thứ tự ổn định.
- `surefire.parse_reports(files: dict[str, bytes], test_ids: list[str]) -> dict[str, Outcome]`.

- [ ] Viết các test:
  - `test_filter_groups_methods_by_class`
  - `test_pass_fail_error_mapped` (failure thành FAIL, error thành ERROR, skipped thành SKIPPED lý do "skipped by the test framework")
  - `test_parameterized_runs_collapse_and_any_failure_fails`
  - `test_nested_class_dollar_name_maps_to_outer_id`
  - `test_missing_test_is_error_not_reported`
  - `test_malicious_xml_rejected` (entity expansion thành ERROR, không treo)
  - `test_oversized_reports_rejected`
- [ ] Chạy `pytest analyzer/tests/test_surefire.py`: các test FAIL vì chưa có code.
- [ ] Implement bằng `defusedxml.ElementTree`. `duration_ms` bằng tổng `time`×1000 của các lần chạy.
- [ ] pytest PASS, ruff sạch. Commit: `feat(runner): parse surefire reports into per-test outcomes`.

### Task 3: Docker API và chạy trong sandbox

**Files:** Create `analyzer/app/runner/{__init__,docker_api,sandbox}.py`. Test: `analyzer/tests/test_sandbox.py` (unit, dùng `httpx.MockTransport`), `analyzer/tests/test_sandbox_docker.py` (đánh dấu `@pytest.mark.docker`, chỉ chạy khi `RUNNER_DOCKER_TESTS=true`).

**Interfaces (Produces):**
- `sandbox.SandboxLimits(timeout_s=180.0, memory_bytes=1<<30, nano_cpus=10**9, pids=256, max_report_bytes=5_000_000, max_log_chars=4000)`
- `sandbox.container_spec(image: str, volume: str, labels: dict[str,str], limits: SandboxLimits, command: list[str]) -> dict`: hàm thuần, trả body cho `POST /containers/create`.
- `sandbox.SandboxResult(outcomes: dict[str, Outcome], exit_code: int | None, log_excerpt: str, image_digest: str, timed_out: bool)`
- `sandbox.run(api: DockerApi, image: str, env: str, archive: bytes, test_ids: list[str], limits: SandboxLimits) -> SandboxResult`
- `docker_api.DockerApi(client: httpx.Client)`: các method `create_volume`, `remove_volume`, `create_container`, `put_archive(id, path, tar_bytes)`, `start`, `wait(id, timeout_s) -> int | None`, `kill`, `logs(id, max_bytes) -> str`, `get_archive(id, path, max_bytes) -> bytes`, `remove_container`, `image_digest(image) -> str`, `list_labeled(env) -> (containers, volumes)`.

- [ ] Viết các test:
  - `test_spec_hardening`: assert từng giá trị trong Ràng buộc chung và `"Binds" not in HostConfig`.
  - `test_timeout_kills_and_marks_unfinished_timeout`
  - `test_build_failure_without_reports_is_error_with_log`
  - `test_always_removes_container_and_volume` (kể cả khi có exception)
  - `test_log_excerpt_strips_control_chars_and_truncates`
  - `test_cleanup_only_touches_own_env_labels`
- [ ] Chạy thấy FAIL, rồi implement. Tar chuyển đổi bằng `tarfile`; giải nén báo cáo có kiểm tra đường dẫn (dùng lại `_inside` trong `source.py` nếu hợp).
- [ ] Test Docker thật với fixture inventory:
  - `test_real_sandbox_passes_base`
  - `test_real_sandbox_has_no_network`: overlay tạm thêm một test mở `Socket("1.1.1.1", 53)`, kỳ vọng FAIL.
  - `test_real_sandbox_timeout`: test `Thread.sleep` 10 s với `timeout_s=5`.
- [ ] Commit: `feat(runner): run selected tests in a hardened, network-less sandbox through the Docker API`.

### Task 4: service `test-runner` và compose

**Files:**
- Create: `analyzer/app/runner/main.py` (FastAPI), `contracts/test-runner-run-v1.schema.json`, `contracts/test-runner-result-v1.schema.json`.
- Modify: `analyzer/app/contracts` (nạp schema mới), `compose.yaml`, `.env.example`, `scripts/deploy.sh`.
- Test: `analyzer/tests/test_runner_api.py`.

**Interfaces (Produces):**
- `POST /v1/runs` với header `Authorization: Bearer $RUNNER_TOKEN`, body multipart gồm `request` (JSON `{schemaVersion:"test-runner-run-v1", tests:[...], correlationId}`) và `snapshot` (tar.gz ≤ 20 MB).
- Trả `200 {schemaVersion:"test-runner-result-v1", imageDigest, exitCode, timedOut, logExcerpt, results:[{testIdentifier,status,durationMs,reason}]}`.
- Lỗi: 401 token sai (so sánh hằng thời gian), 413 quá cỡ, 422 schema sai, 429 khi đang có lần chạy khác (semaphore 1).
- `GET /health`.
- Biến môi trường: `RUNNER_TOKEN`, `RUNNER_DOCKER_URL=http://docker-socket-proxy:2375`, `RUNNER_SANDBOX_IMAGE`, `CODESCOPE_ENV`.

- [ ] Viết các test:
  - `test_rejects_bad_token`
  - `test_rejects_oversized_snapshot`
  - `test_rejects_unknown_fields`
  - `test_busy_returns_429`
  - `test_happy_path_uses_fake_sandbox`
  - `test_startup_cleans_orphans`
- [ ] Chạy thấy FAIL, rồi implement.
- [ ] Sửa compose:
  - Service `docker-socket-proxy`: image `tecnativa/docker-socket-proxy` pin digest. Env `CONTAINERS=1 VOLUMES=1 IMAGES=1 POST=1`, mọi mục khác bằng 0. Socket mount `:ro`, chỉ nằm trong mạng `docker-api` (internal).
  - Service `test-runner`: hardening giống app, image analyzer, thuộc mạng `docker-api` và `runner-net`.
  - Worker thêm mạng `runner-net`.
  - Cả hai service mới nằm sau `profiles: [runner]`, nên mặc định không chạy.
- [ ] Sửa `deploy.sh`: khi `RUNNER_ENABLED=true` thì pull thêm `test-sandbox:$tag` và bật profile `runner`.
- [ ] Commit: `feat(runner): add the test-runner service behind a restricted Docker socket proxy`.

### Task 5: worker chọn test, so với base, tạo finding và tính điểm v2

**Files:**
- Create: `analyzer/app/execution/{client,selection,verdict}.py`.
- Modify: `analyzer/app/pipeline.py`, `analyzer/app/risk/{rules,scoring}.py`, `analyzer/app/config.py`, `analyzer/app/worker/main.py`, `contracts/analysis-result-v1.schema.json` (thêm trường tuỳ chọn `durationMs`, `exitCode`, `logExcerpt`, `runnerImageDigest`, `baseline` với enum PASS/FAIL/ERROR/TIMEOUT/NOT_PRESENT), `docs/adr/0004-risk-scoring-v1.md`.
- Test: `analyzer/tests/test_execution.py`, `test_risk.py`, `test_worker.py`.

**Interfaces:**
- Consumes: `Outcome` (Task 2), response `test-runner-result-v1` (Task 4).
- `selection.choose(selected: dict[str,set[str]], depth: dict[str,int], limit: int) -> tuple[list[str], list[str]]`: trả (chạy, vượt giới hạn). Sắp theo (độ sâu, id).
- `client.RunnerClient(http: httpx.Client, url: str, token: str).run(snapshot: Path, tests: list[str], correlation: str) -> RunnerReply | None`: trả `None` khi runner không dùng được.
- `TestExecutor` protocol: `execute(head_tests: list[str], base_tests: Callable[[list[str]], list[str]]) -> Execution`. Worker cài đặt bằng `RunnerClient` cùng hai thư mục snapshot.
- `verdict.classify(head: dict[str,Outcome], baseline: dict[str,str]) -> dict[str,str]`: gán nhãn `REGRESSION`, `NEW_FAILING`, `PREEXISTING` hoặc `OK` cho từng test.
- `rules.test_execution_rule(...) -> list[dict]`: tạo `TEST_REGRESSION` hoặc `NEW_TEST_FAILING` theo thiết kế §6.
- `analyze_artifacts(..., test_executor: TestExecutor | None = None)`.
- `ScoreInputs` thêm `passed_fraction: float | None = None`, `regression: bool = False`, `new_failing: bool = False`, `all_executed: bool = False`. `scoringVersion` là `heuristic-v2`. Công thức T theo thiết kế §6.
- `RUNNER_ENABLED`, `RUNNER_URL`, `RUNNER_TOKEN`, `RUNNER_REPOSITORY_ALLOWLIST`: danh sách full name ngăn bởi dấu phẩy; riêng `fixture:*` cho phép mọi fixture.

- [ ] Viết các test:
  - `test_disabled_runner_output_identical_to_v1_except_scoring_version`
  - `test_choose_caps_and_marks_over_limit_skipped`
  - `test_regression_when_base_passes`
  - `test_preexisting_when_base_fails`
  - `test_new_failing_when_absent_in_base`
  - `test_runner_unavailable_is_error_and_incomplete`
  - `test_score_v2_all_pass_gives_t_025_and_complete`
  - `test_score_v2_regression_gives_t_1`
  - `test_not_allowlisted_repo_never_calls_runner`
  - `test_multimodule_or_missing_pom_unsupported_build`
- [ ] Chạy thấy FAIL, rồi implement.
- [ ] Sinh lại `contracts/examples` và `benchmark/results/latest.json`. Benchmark chỉ được đổi `scoringVersion`, không đổi điểm.
- [ ] Chạy đủ pytest, ruff, benchmark, coverage ≥ 80%.
- [ ] Commit: `feat(analysis): execute selected tests, compare failures with the base and score with heuristic-v2`.

### Task 6: backend lưu và trả kết quả test

**Files:**
- Create: `backend/src/main/resources/db/migration/V3__test_execution_baseline.sql` (cột `baseline_status VARCHAR(12)` nullable, CHECK theo enum ở Task 5).
- Modify: `ResultWriter.java` (bỏ lệnh chặn ở dòng ~109; ghi `duration_ms`, `exit_code`, `log_excerpt_sanitized`, `runner_image_digest`, `baseline_status`), `AnalysisQueries.java#tests` (`executed` bằng true khi có test khác SKIPPED; `note` theo trạng thái; trả thêm `baseline`, `exitCode`, `logExcerpt`), `CheckRunPublisher.java` (summary có dòng "Tests: x passed, y failed, z skipped").
- Test: `AnalysisLifecycleIT.java`, test của ResultWriter.

- [ ] Viết các test IT:
  - `executedTestsAreStoredWithDigest`
  - `executedWithoutDigestIsRejected400`
  - `skippedOnlyRunStillReportsExecutedFalse`
- [ ] Chạy `mvn -B verify -Pintegration` (qua `scripts/dev.ps1 test`) thấy FAIL, rồi implement cho PASS.
- [ ] Commit: `feat(backend): store executed test results with their baseline and runner image digest`.

### Task 7: UI

**Files:** Modify `frontend/src/pages/Pages.tsx` (khối "Related tests"), `frontend/src/api.ts` (kiểu mới), `frontend/src/styles.css`. Test: `frontend/src/App.test.tsx`.

- [ ] Viết các test:
  - `shows pass/fail badges with duration`
  - `marks regression when baseline passed`
  - `log excerpt collapsed by default`
  - `keeps "not run" wording when all skipped`
- [ ] Implement theo design system sẵn có trong `styles.css`, không thêm thư viện. Lint, tsc và vitest đều PASS.
- [ ] Commit: `feat(ui): show executed test results, baselines and log excerpts`.

### Task 8: CI/CD và smoke

**Files:** Modify `.github/workflows/ci.yml` (job Images build và scan `test-sandbox`; job Python thêm bước `RUNNER_DOCKER_TESTS=true pytest -m docker`), `.github/workflows/deploy.yml` và `security.yml` (thêm service `test-sandbox` vào matrix build/scan), `scripts/smoke.py` (khi `--runner`: gửi case e2e từ Task 1, kỳ vọng `TEST_REGRESSION`, test FAIL, baseline PASS, có `runnerImageDigest`).

- [ ] Chạy smoke local: `docker compose --profile runner up -d --build`, rồi `python scripts/smoke.py --runner`. Kỳ vọng tất cả PASS. Sau đó chạy lại smoke không có `--runner` để chắc hành vi cũ giữ nguyên.
- [ ] Chạy actionlint qua docker, kỳ vọng exit 0.
- [ ] Commit: `ci: build, scan and smoke-test the isolated test runner`.

### Task 9: tài liệu

**Files:**
- Create: `docs/adr/0009-isolated-test-runner.md`.
- Modify: `docs/security/SECURITY.md`, `docs/architecture/ARCHITECTURE.md`, `docs/operations/TESTING.md`, `docs/operations/CI-CD.md`, `docs/architecture/delivery-report.md`, `README.md`, `AGENTS.md` (điều cấm "chạy code… khi chưa có runner cô lập" đổi thành "chỉ qua runner cô lập, chỉ repo trong allowlist").

- [ ] Nội dung ADR 0009:
  - Bối cảnh, lựa chọn A và 2, các phương án bị loại.
  - Giới hạn: proxy không lọc nội dung request create; ranh giới là container + VM WSL2; không retry flaky; chỉ Maven một module.
  - Cách bật runner.
- [ ] Ghi lệnh, số test và kết quả thật vào delivery-report.
- [ ] Commit: `docs: record the isolated test runner decision, limits and evidence`.

Sau Task 9: mở một PR vào `develop`. Release `v0.2.0` chỉ khi toàn bộ tính năng đã chạy ổn trên môi trường development.
