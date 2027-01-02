# ADR 0009: Runner chạy test cô lập cho repository trong allowlist

Trạng thái: Đã chấp nhận — 01/01/2027. Thiết kế chi tiết: `docs/design/isolated-test-runner.md`.

## Bối cảnh

Trước quyết định này, mọi test liên quan đều ghi `SKIPPED`. Hệ quả: báo cáo chỉ nói được "có thể bị ảnh hưởng", thành phần T của điểm luôn nằm trong [0.5, 0.75], và điểm luôn `complete=false`. Đặc tả §7 cho phép chạy test, nhưng chỉ trong môi trường cô lập và chỉ với repository mình sở hữu. Máy deploy là Docker Desktop (VM WSL2), chỉ có runtime `runc`, không có gVisor hay Kata.

## Quyết định

- **Tách riêng service `test-runner`.** Service dùng lại image analyzer với lệnh `python -m app.runner.main`. Nó không có DB, broker hay credentials GitHub, và không nằm trên mạng `default`. Worker gọi `POST /v1/runs` qua mạng nội bộ `runner-net`, xác thực bằng `RUNNER_TOKEN` riêng, so sánh hằng thời gian.
- **Chỉ `docker-socket-proxy` thấy Docker socket.** Proxy dùng `tecnativa/docker-socket-proxy:v0.4.2`, mount socket read-only, nằm trên mạng nội bộ `docker-api`.
  - Chỉ mở các mục containers, volumes, images và POST.
  - Các mục exec, build, networks, swarm, system… đều tắt. Lệnh tạo exec vẫn lọt qua mục containers, nhưng không start được vì exec bị tắt.
- **Cấu hình sandbox cố định, không có tham số nào lấy từ request.** Cấu hình do `sandbox.container_spec` tạo và mỗi cờ có một unit test riêng:
  - Tách biệt: `NetworkMode=none`, rootfs read-only, `CapDrop=ALL`, `no-new-privileges`, user `10001`, không `Binds`.
  - Giới hạn tài nguyên: 256 PID, 1 GB RAM không swap, 1 CPU, tmpfs `/tmp` `noexec`.
  - Giới hạn chạy: mỗi lần chạy có một volume riêng, timeout tổng 180 s.
  - Mã nguồn được chép vào volume qua archive API. Archive chỉ chứa file thường và thư mục, không có đường dẫn `..` hay đường dẫn tuyệt đối, và không có link.
- **Image `test-sandbox`:**
  - Gồm JDK 25 và Maven 3.9. Maven repository được tạo sẵn lúc build image trong CI, bằng cách chạy `mvn test` trên fixture base của chính dự án.
  - Repository này nằm ở `/opt/m2`, read-only, và được dùng qua `maven.repo.local.tail`. Khi chạy, Maven ở chế độ `-o`, nên dependency nào chưa có trong image sẽ khiến build lỗi (ra `ERROR`) thay vì tải từ mạng.
  - Proxy không cho phép pull image, nên `deploy.sh` tự pull `test-sandbox` cùng tag commit.
- **Bật có chủ đích:** chỉ chạy khi `RUNNER_ENABLED=true` và repository nằm trong `RUNNER_REPOSITORY_ALLOWLIST` (`fixture:*` hoặc `owner/repo`). Chỉ hỗ trợ Maven một module có `pom.xml` ở gốc; trường hợp khác ghi `SKIPPED` kèm lý do.
- **So với base:** chạy tối đa 20 test trên head. Test nào FAIL mà class có ở base thì chạy lại trên base. Cách diễn giải:
  - Base PASS, head FAIL: `TEST_REGRESSION`, mức HIGH, `TEST_SUPPORTED`.
  - Test không có ở base mà FAIL: `NEW_TEST_FAILING`, mức MEDIUM, `STATIC_SUPPORTED`.
  - Cả hai đều FAIL: chỉ ghi lý do "failing before this change", không tạo finding.
- **Điểm `heuristic-v2`:**
  - T = 1.0 khi có hồi quy, 0.9 khi có test mới FAIL.
  - Các trường hợp khác: T = 0.75 − 0.25·(f_cov − f_pass) − 0.5·f_pass. Khi không chạy test, công thức này cho đúng kết quả của v1.
  - `complete=true` chỉ khi mọi test được chọn đều đã chạy và index đầy đủ.
- **Contract và DB:**
  - `analysis-result-v1` thêm các trường tuỳ chọn `durationMs`, `exitCode`, `logExcerpt`, `runnerImageDigest`, `baseline`. Test có trạng thái khác `SKIPPED` bắt buộc phải có digest; contract (`if/then`), backend và DB constraint cùng chặn.
  - Migration V3 thêm cột `baseline_status`, nullable, theo kiểu expand.
  - Contract mới `test-runner-run-v1` / `test-runner-result-v1`. Body request là một dòng JSON, một ký tự xuống dòng, rồi tới tar.gz. Cách này tránh phải thêm dependency multipart.

## Vì sao

- Vì ai giữ Docker socket thì coi như có quyền root trên host, và worker đang giữ khoá GitHub App. Vì vậy socket được tách sang service không giữ secret nào, thay vì để worker gọi Docker trực tiếp. Ví dụ: nếu kẻ tấn công chiếm được worker, họ có token GitHub nhưng không tạo được container.
- Vì một test FAIL đơn lẻ không chứng minh được PR gây lỗi (§6.7), chỉ cặp base PASS / head FAIL mới được gắn mức `TEST_SUPPORTED`. Chỉ chạy lại các test đã FAIL, thay vì luôn chạy cả hai phía, nên các run bình thường không bị chậm gấp đôi.
- Không chọn VM riêng hay gVisor: máy deploy không có sẵn, và cài thêm thì phải làm lại CD. Container hardening bên trong VM WSL2 là mức cô lập hợp lý cho code do mình sở hữu. Dù vậy, giới hạn này vẫn được ghi rõ bên dưới.

## Giới hạn

- **Proxy không lọc nội dung request tạo container.** Nếu `test-runner` bị chiếm quyền, kẻ tấn công vẫn có thể tạo container privileged. Hàng rào thật là: `test-runner` có bề mặt nhỏ (một endpoint, có token, không ra Internet) và không chạy code của repository.
- Ranh giới cô lập là container `runc` bên trong VM WSL2, không phải sandbox ở mức kernel. Vì vậy chỉ được đưa repo mình tin vào allowlist.
- Test chỉ chạy một lần, không retry, nên test flaky có thể tạo hồi quy giả. Finding có ghi rõ điều này.
- **FAIL gồm cả test ném exception** (`<error>` của surefire), không chỉ assertion sai (sửa 02/01/2027). Ví dụ: PR gây `NullPointerException`, test PASS ở base, thì đó là hồi quy. `ERROR` chỉ còn nghĩa là test không có kết quả: build hỏng, sandbox lỗi, hoặc báo cáo thiếu test đó.
- **PR từ fork của repo trong allowlist vẫn được chạy test.** Runner chỉ xét repo đích. Code đó chạy trong sandbox như mọi test khác, nhưng ranh giới chỉ là container. Không đưa vào allowlist một repo nhận PR từ người lạ.
- Head FAIL trong khi base ERROR/TIMEOUT thì không quy được lỗi cho bên nào. Build head lỗi (ví dụ lỗi compile do PR gây ra) ghi `ERROR`, chưa thành finding.
- `exitCode` là mã thoát của cả lần chạy sandbox, không phải của từng test.
- `RUNNER_ENABLED` nằm trong định danh của run, nên bật runner rồi yêu cầu phân tích lại thì SHA cũ được chạy lại. `RUNNER_REPOSITORY_ALLOWLIST` thì không: thêm repo vào allowlist không làm kết quả cũ hết hiệu lực.
- Mỗi runner chỉ chạy một sandbox tại một thời điểm; yêu cầu thứ hai nhận 429, và worker ghi `SKIPPED` "runner unavailable".
