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
- "Symbol có thể gây hồi quy" = symbol production bị sửa, hoặc mới thêm **và đã có caller**. Vì code mới chưa ai gọi thì không thể làm hỏng hành vi cũ nên không làm tăng T. Trước khi có quy tắc này, benchmark cho thấy thêm một method không dùng được 30 điểm, ngang với sửa logic giảm giá (33) — xếp hạng sai; sau sửa còn 2.
- Run `FAILED` có `risk = null`; giao diện hiển thị "not scored" thay vì 0.

## Vì sao không coi là xác suất

Trọng số là giả thuyết chưa hiệu chỉnh với dữ liệu lỗi thật; API và UI đều ghi "Heuristic ranking aid, not a probability of a defect". Hiệu chỉnh cần dữ liệu feedback (`finding_feedback`) đủ lớn — chưa có.
