# Thiết kế: runner chạy test cô lập

Trạng thái: đã duyệt và triển khai · 2027-01-01 · Đặc tả §7, P1-1. Sau khi duyệt, quyết định chính được chép vào ADR 0009.

## 1. Mục đích

Hiện mọi test liên quan đều `SKIPPED`. Vì vậy báo cáo chỉ nói được "có thể bị ảnh hưởng", còn T trong điểm luôn nằm trong khoảng 0.5–0.75, và điểm luôn `complete=false`. Runner giải quyết việc này bằng cách chạy thật các test mà analyzer đã chọn, trong sandbox, rồi ghi `PASS/FAIL/ERROR/TIMEOUT` kèm bằng chứng. Nhờ vậy hệ thống phân biệt được "PR này làm hỏng test" với "test đã hỏng từ trước". Đây là giá trị "xác minh" mà đặc tả §6.7 yêu cầu.

Thành công được hiểu là: với một fixture có thay đổi làm hỏng hành vi, run tạo ra finding `TEST_REGRESSION` ở mức `TEST_SUPPORTED`, có test, thời gian, exit code, trích log và digest image. Finding hiện trên UI và Check Run. Khi tắt runner, hệ thống hoạt động y như hôm nay.

## 2. Mục tiêu, phạm vi loại trừ, điều cấm

Mục tiêu:
- Chạy tối đa N test được chọn (mặc định 20) trên snapshot head. Test nào FAIL thì chạy lại trên base để so sánh.
- Sandbox chạy không mạng, rootfs read-only, không capability, user không phải root, có giới hạn CPU/RAM/PID/thời gian/kích thước log.
- Bật tính năng bằng cờ rõ ràng `RUNNER_ENABLED=false` (mặc định tắt), kèm allowlist repository.
- Dùng điểm `heuristic-v2`, có thêm bằng chứng từ test đã chạy.

Ngoài phạm vi của v1:
- Gradle, Maven nhiều module, tải dependency lúc chạy. Các trường hợp này cho `ERROR`/`SKIPPED` kèm lý do.
- Retry test flaky, chạy song song nhiều sandbox.
- Repo GitHub tuỳ ý. Chỉ fixture và repo trong allowlist mới được chạy.

Điều cấm (vi phạm điều nào thì coi như thất bại, dù tính năng chạy được):
- Sandbox có mạng, mount thư mục host, chạy privileged, hoặc thấy Docker socket.
- Worker hoặc backend giữ Docker socket.
- Ghi PASS/FAIL khi test chưa thực sự chạy, hoặc ghi kết quả không kèm digest image.
- Runner tự bật khi chưa cấu hình.

## 3. Các phương án đã cân nhắc

Câu hỏi thứ nhất: ai được quyền khởi tạo sandbox. Người dùng chọn A.
- **A. Tách service `test-runner` riêng (được chọn).** Service gọi Docker qua socket-proxy chỉ mở API containers/volumes/images-inspect. Service không có DB, không có credentials GitHub. Worker gọi nó qua HTTP, xác thực bằng token riêng.
- B. Worker giữ socket trực tiếp. Bị loại vì worker đang giữ khoá GitHub App; lọt worker là lọt quyền root trên host.
- C. Chạy trong VM hoặc distro WSL riêng. Cô lập mạnh nhất, nhưng phải làm lại CD, quá nặng cho dự án portfolio.

Câu hỏi thứ hai: một test FAIL có ý nghĩa gì. Người dùng chọn 2.
- 1. Chỉ chạy head. Không phân biệt được lỗi do PR hay lỗi có sẵn.
- **2. Chạy head, test nào FAIL thì chạy lại trên base (được chọn).** Chi phí chỉ tăng khi có test fail.
- 3. Luôn chạy cả hai. Mọi run chậm gấp đôi, trong khi phần thông tin thêm hiếm khi dùng tới.

## 4. Kiến trúc

```
worker ──HTTP+token──▶ test-runner ──HTTP──▶ docker-socket-proxy ──▶ dockerd
   (có snapshot)         (chính sách,           (chỉ containers,        │
                          parse báo cáo)         volumes, images GET)    ▼
                                                              sandbox (không mạng)
```

- **`test-runner`:** service Python, image riêng. Chỉ nằm trên mạng nội bộ `runner-net` (chung với worker) và mạng `docker-api` (chung với proxy). Không publish port.
- **`docker-socket-proxy`:** pin theo digest. Chỉ cho phép containers, volumes, POST và images, không cho exec, build, networks, swarm.
- Proxy không cho pull image, nên `scripts/deploy.sh` phải pull sẵn sandbox image cùng tag commit. Runner nhận tên image qua biến môi trường và đọc digest bằng images-inspect.
- **Sandbox image `codescope/test-sandbox`:** JDK 25 + Maven 3.9, user 10001. Image đóng sẵn Maven repository read-only tại `/opt/m2`, được tạo lúc build image trong CI bằng cách chạy `mvn test` trên fixture base do mình sở hữu.

## 5. Luồng xử lý

1. Worker gọi `analyze_artifacts` như hiện tại, có thêm tham số `test_executor` (mặc định `None`, tức giữ hành vi SKIPPED). Benchmark vẫn truyền `None`.
2. Nếu bật runner và repo nằm trong allowlist:
   - Worker chọn tối đa N test, ưu tiên test có độ sâu nhỏ rồi tới tên.
   - Worker gửi `POST /v1/runs` kèm tar.gz của snapshot head (giới hạn 20 MB) và danh sách test.
3. Runner xử lý yêu cầu:
   - Tạo volume riêng cho lần chạy, rồi tạo container với `NetworkMode=none`, `ReadonlyRootfs`, `CapDrop=ALL`, `no-new-privileges`, `User=10001`, `PidsLimit=256`, `Memory=1g`, `NanoCpus=1e9`, tmpfs `/tmp`.
   - Chép mã nguồn vào volume qua archive API, gắn label `codescope.env` và `codescope.run`.
   - Start container và chờ tới timeout tổng (mặc định 180 s). Quá hạn thì kill, và mọi test chưa có kết quả ghi `TIMEOUT`.
4. Lệnh chạy trong sandbox:
   ```
   mvn -o -B -q -Dmaven.repo.local=/workspace/.m2 -Dmaven.repo.local.tail=/opt/m2 -Dtest=<Class#m1+m2,...> -Dsurefire.failIfNoSpecifiedTests=false test
   ```
5. Runner lấy `target/surefire-reports/*.xml` qua archive API, parse bằng `defusedxml` với giới hạn kích thước, rồi ánh xạ `classname#name` về `testIdentifier`.
   - Test có kết quả thì theo kết quả đó.
   - Build lỗi, tức không có báo cáo và exit khác 0, thì mọi test ghi `ERROR` kèm trích log.
   - Test không xuất hiện trong báo cáo thì ghi `ERROR` với lý do "not reported".
6. Với các test FAIL ở head mà class test có ở base, worker gọi runner lần hai trên snapshot base. Kết quả lưu vào trường `baseline` (PASS/FAIL/ERROR/TIMEOUT/NOT_PRESENT).
7. Runner luôn dọn container và volume của lần chạy. Lúc khởi động, runner dọn các container/volume còn sót có label của đúng môi trường mình.

## 6. Finding và điểm

- **Base PASS, head FAIL:** finding `TEST_REGRESSION`, mức HIGH, `TEST_SUPPORTED`, confidence HIGH. Bằng chứng gồm test, các symbol thay đổi trong `selectedBecause`, trích log.
- **Head FAIL, baseline `NOT_PRESENT` (test mới):** finding `NEW_TEST_FAILING`, mức MEDIUM, `STATIC_SUPPORTED`. Mô tả ghi rõ không có mốc base để so.
- **Cả hai FAIL:** không tạo finding. Test ghi `reason` là "failing before this change".
- **`heuristic-v2`:** gọi f_cov là tỉ lệ symbol có thể gây hồi quy mà có test được chọn, f_pass là tỉ lệ symbol có ít nhất một test đã chạy và PASS.
  - T = 1.0 nếu có `TEST_REGRESSION`.
  - T = 0.9 nếu có `NEW_TEST_FAILING`.
  - Các trường hợp còn lại: T = 0.75 − 0.25·(f_cov − f_pass) − 0.5·f_pass. T thuộc [0.25, 0.75] và quy về công thức v1 khi không chạy test.
  - `complete=true` chỉ khi mọi test được chọn đã chạy (không còn test SKIPPED/ERROR/TIMEOUT) và index đầy đủ.

## 7. Contract, DB, backend

- **Contract:** `analysis-result-v1` thêm các trường tuỳ chọn cho test: `durationMs`, `exitCode`, `logExcerpt` (≤ 4000 ký tự, đã lọc ký tự điều khiển), `runnerImageDigest`, `baseline`. Worker và backend được deploy cùng nhau nên không cần v2. Rollback chỉ đổi image, và migration là expand nên vẫn an toàn.
- **Contract mới `test-runner-v1`:** gồm request và response giữa worker và runner.
- **Flyway:** V-kế tiếp thêm cột `baseline_status` nullable vào `test_executions`.
- **`ResultWriter`:** bỏ lệnh cấm non-SKIPPED. Test đã chạy bắt buộc phải có `runnerImageDigest`; DB đã có ràng buộc tương ứng.

## 8. Fixture

Pom của hai fixture hiện không khai báo JUnit, lại có ghi chú "never built", nên chưa build được. Cần thêm `junit-jupiter`, `maven-surefire-plugin` và `maven.compiler.release=25`, rồi sửa ghi chú. Sau đó sinh lại `benchmark/manifest.json`. Nhãn benchmark không đổi vì indexer không đọc pom. Với e2e, ưu tiên dùng một case sẵn có mà thay đổi làm hỏng test. Nếu không có case nào như vậy, thêm case split `runner` và loại case này khỏi số liệu benchmark.

## 9. Kiểm chứng

- **Unit:**
  - Parse surefire (có XML độc hại/quá lớn), ánh xạ id, chọn test theo giới hạn.
  - Quyết định finding theo bảng ở §6, điểm v2.
  - Kiểm tra cấu hình container gửi tới Docker (mỗi cờ hardening là một assert).
- **Integration (cần Docker):** chạy sandbox thật trên fixture, gồm các ca: PASS, FAIL do PR, FAIL có sẵn, timeout, build lỗi. Kiểm thêm rằng sandbox không có mạng (một test cố mở socket ra ngoài phải FAIL).
- **CI:** job Images build và scan hai image mới. e2e/smoke bật runner cho một case và kỳ vọng thấy `TEST_REGRESSION`.
- **Tài liệu:** ADR 0009, SECURITY.md (giới hạn: proxy không lọc được nội dung request create, nên `test-runner` là điểm thực thi chính sách; ranh giới thật là container + VM WSL2, không phải gVisor), ARCHITECTURE, TESTING, delivery-report, README.

## 10. Để người triển khai tự quyết

Tên biến môi trường cụ thể, cấu trúc module Python, kiểu gửi tar (multipart hay body thô), cách hiển thị trên UI (badge trạng thái, baseline, log thu gọn), số liệu Prometheus cho runner. Cần spike sớm để xác nhận archive API ghi được vào volume khi rootfs của container là read-only. Nếu không được, dùng container phụ chỉ để chép mã nguồn vào volume.
