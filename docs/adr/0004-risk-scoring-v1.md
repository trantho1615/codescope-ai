# ADR 0004: Chấm điểm rủi ro heuristic-v1 và chính sách thiếu dữ liệu

Trạng thái: Đã chấp nhận — 08/12/2026

## Quyết định

`risk = round(100 × (0.30·I + 0.25·C + 0.25·T + 0.20·S))`, giới hạn 0..100, `scoringVersion = heuristic-v1`.

| Thành phần | Công thức | Ghi chú |
|---|---|---|
| I (impact) | `min(1, (số symbol production bị tác động + 3 × số endpoint bị tác động) / 20)` | endpoint nặng hơn vì là bề mặt người dùng |
| C (complexity) | `min(1, (số symbol production đổi + 2 × số thay đổi chữ ký public) / 15)` | |
| T (test risk) | `0.75 − 0.25 × f`, `f` = tỉ lệ symbol "có thể gây hồi quy" có ít nhất một test tới được | luôn trong `[0.5, 0.75]`; `0` nếu không có symbol nào như vậy |
| S (static severity) | mức nghiêm trọng cao nhất trong findings (INFO 0 … CRITICAL 1) | |

Mức: `<30 LOW`, `30–59 MEDIUM`, `60–79 HIGH`, `≥80 CRITICAL`.

## Chính sách thiếu dữ liệu

- (v1) Test chưa bao giờ được chạy nên điểm luôn `complete=false`, `missing` chứa `testExecution`; từ `heuristic-v2` (ADR 0009) T dùng kết quả test đã chạy và điểm chỉ `complete=true` khi mọi test được chọn đã chạy; khi index không đầy đủ (file parse lỗi, vượt giới hạn) thêm `partialIndex`.
- Vì "không tìm thấy test" **không phải** bằng chứng "không có test" (đặc tả §6.5) nên T không bao giờ là 1.0; và vì test tìm thấy chưa chạy nên T không bao giờ dưới 0.5.
- "Symbol có thể gây hồi quy" = symbol production bị sửa, đổi chữ ký, hoặc mới thêm **và code production có sẵn từ base dẫn tới nó** (sửa 02/01/2027; trước đó chỉ cần có caller bất kỳ, nên class mới tự gọi hàm phụ của mình cũng bị tính). Vì code mới chưa ai gọi thì không thể làm hỏng hành vi cũ nên không làm tăng T. Trước khi có quy tắc này, benchmark cho thấy thêm một method không dùng được 30 điểm, ngang với sửa logic giảm giá (33) — xếp hạng sai; sau sửa còn 2.
- Run `FAILED` có `risk = null`; giao diện hiển thị "not scored" thay vì 0.

## Vì sao không coi là xác suất

Trọng số là giả thuyết chưa hiệu chỉnh với dữ liệu lỗi thật; API và UI đều ghi "Heuristic ranking aid, not a probability of a defect". Hiệu chỉnh cần dữ liệu feedback (`finding_feedback`) đủ lớn — chưa có.

## Cập nhật 02/01/2027: rule chỉ nói điều kiểm chứng được (analysis 0.6.0)

Công thức điểm không đổi, nhưng đầu vào chính xác hơn nên điểm của cùng một PR có thể khác. `AnalysisScheduler.CONFIG` đổi sang `static-v3`, nên PR cũ được phân tích lại khi có yêu cầu.

| Rule | Trước | Nay |
|---|---|---|
| `PUBLIC_API_SIGNATURE_CHANGED` | so chuỗi chữ ký, chỉ nhìn head | so với **base**: thu hẹp quyền truy cập là phá vỡ, mở rộng thì không; bỏ qua `synchronized`, thêm thân cho method abstract, xóa `@Override`, và member của type không công khai. Xóa cả class chỉ tạo một finding. Mức HIGH chỉ khi còn code production bên ngoài gọi tới |
| `INTERFACE_METHOD_ADDED` | báo cả default method | chỉ method abstract; bỏ qua interface `sealed`, Spring Data, Feign, MyBatis, vì không ai viết implementation bằng tay |
| `ENTRYPOINT_IMPACTED` | một câu cho mọi trường hợp | phân biệt endpoint thêm, xóa, đổi route, bị ảnh hưởng; controller trong `src/test` không tính |
| `NO_RELATED_TESTS_DISCOVERED` | symbol thứ 201 trở đi luôn bị coi là không có test | phần chưa xét không bị kết luận; có cảnh báo `TEST_COVERAGE_TRUNCATED` |

Khi vượt giới hạn của hợp đồng (200 finding…), bằng chứng từ test đã chạy và mức nghiêm trọng cao được giữ trước, kèm cảnh báo `FINDINGS_TRUNCATED`. Trước đó danh sách bị cắt âm thầm và finding hồi quy nằm cuối nên mất đầu tiên.

**Giới hạn:** xóa một class public không được so với class cùng tên ở package khác, nên di chuyển class vẫn báo là xóa. Đổi header của class (bỏ `implements`, thêm `final`) chưa được coi là phá vỡ API.
