# Báo cáo benchmark — 31/12/2026

**Đây là số đo thật trên bộ dữ liệu do dự án tự viết, không phải bằng chứng về độ chính xác trên repository thực tế.**

## Bộ dữ liệu

| Fixture | File | Đặc điểm | Case | Tập |
|---|---|---|---|---|
| `orders-service` | 12 | controller Spring, interface + implementation, overload, nested class, record, thư viện ngoài không phân giải được, 3 test JUnit | 14 | `dev` |
| `inventory-service` | 23 | lớp trừu tượng + template method + 2 override, 2 interface có implementation, method reference, lambda, enum, record, hằng số, exception, 2 controller (GET/POST/DELETE), 6 test JUnit | 44 | `holdout` |

- Tổng 58 case (`benchmark/cases/*/case.json`, trường `split`). Mỗi case là overlay lên base của fixture (`base`), có thể xóa file (`deleted`).
- **Tập `dev`** (14 case cũ) đã được dùng để sửa code trước đây (hai thay đổi nêu ở cuối). Số đo trên tập này lạc quan.
- **Tập `holdout`** (44 case mới) được gán nhãn trước khi chạy analyzer lần nào và **không dùng để chỉnh tham số**. Số đo chính nên đọc ở tập này. Ngoại lệ đã biết: cạnh đọc field (indexer 0.3.0) được làm sau khi holdout chỉ ra case `inv-restock-target-constant` bị bỏ sót, nên case đó không còn "sạch". Nhãn của nó không đổi.
- Đáp án holdout sinh từ mô hình phụ thuộc viết tay `benchmark/labeling/inventory_labels.py`: danh sách lời gọi đọc trực tiếp từ mã fixture (kể cả lời gọi trong lambda, method reference, constructor, dispatch từ supertype xuống override) cộng các lần đọc field ghi riêng từng case. Lan truyền ngược **không giới hạn độ sâu**, nên recall < 100% là có chủ đích. CI chạy lại script và chặn nếu `case.json` lệch mô hình.
- **Một nhãn đã sửa sau lần chạy đầu** (`inv-new-test-added`): nhãn quên khóa class của file test mới, trong khi case `inv-new-unused-class` lại tính khóa class mới là "đã đổi". Đây là lỗi gán nhãn không nhất quán, không phải lỗi analyzer; đã sửa và ghi chú trong script. Không nhãn nào khác bị chỉnh.
- Mục tiêu đặc tả là 50–100 case với tập kiểm tra tách riêng: **đạt 58 case, có holdout**. Vẫn chỉ là 2 fixture nhỏ, một module Maven, chưa có Spring DI thật.

## Phương án

- **A**: diff theo symbol + quy tắc tĩnh, không đồ thị; test chọn theo quy ước tên `<Class>Test`.
- **B**: A + đồ thị lời gọi và BFS ngược độ sâu 3 (bản đang triển khai).
- **C**: B + LLM — **chưa chạy** (cần API key, có chi phí).

## Kết quả phương án B (micro-average, độ sâu 3, indexer 0.3.0)

| Chỉ số | Tất cả (58) | `dev` (14) | `holdout` (44) |
|---|---|---|---|
| Symbol thay đổi P / R | 1.00 / 1.00 (74/74) | 1.00 / 1.00 (17/17) | 1.00 / 1.00 (57/57) |
| Symbol bị tác động P / R | 1.00 / 0.82 (114/139) | 1.00 / 0.89 (24/27) | 1.00 / **0.80** (90/112) |
| Endpoint bị tác động P / R | 1.00 / 0.66 (31/47) | 1.00 / 0.78 (7/9) | 1.00 / **0.63** (24/38) |
| Test liên quan P / R | 1.00 / 0.91 (60/66) | 1.00 / 0.93 (13/14) | 1.00 / **0.90** (47/52) |

Phương án A trên holdout: endpoint recall 0.11 (4/38), test precision 0.76 / recall 0.37 (19/52), không tìm được symbol bị tác động nào. Đồ thị (B) vẫn hơn hẳn A.

So với mục tiêu tạm thời của đặc tả trên **holdout**: impact recall ≥ 85% → **chưa đạt (80%)**; test-selection recall ≥ 80% → **đạt (90%)**. Con số 89% công bố trước đây chỉ đúng với tập `dev`.

Trạng thái và rule bắt buộc: 58/58 case đúng, gồm `PARTIAL` + `UNPARSED_FILES` khi có file hỏng (kể cả khi đồng thời có thay đổi thật), `PUBLIC_API_SIGNATURE_CHANGED` khi xóa/đổi tên/đổi chữ ký method public, `INTERFACE_METHOD_ADDED` chỉ cho method trừu tượng (không cho `default`), `WIDE_IMPACT` khi ≥ 10 symbol bị tác động, `NO_RELATED_TESTS_DISCOVERED` khi không test nào chạm tới thay đổi.

### Trước và sau cạnh đọc field (holdout)

| | Impact R | Endpoint R | Test R | `inv-restock-target-constant` |
|---|---|---|---|---|
| Indexer 0.2.0 | 0.79 (88/112) | 0.61 (23/38) | 0.88 (46/52) | điểm 2, bỏ sót `run()`, `POST /admin/restock`, `RestockJobTest` |
| Indexer 0.3.0 | 0.80 (90/112) | 0.63 (24/38) | 0.90 (47/52) | điểm 19, tìm đủ cả ba |

Indexer ghi mỗi lần đọc/ghi field hoặc hằng enum của project là một tham chiếu tới class, kèm tên field, và băm riêng từng khai báo field. Khi class đổi, analyzer chỉ đi ngược theo **đúng các field đã đổi**. Nhờ vậy thêm một field không dùng (`inv-stockitem-field-added`) hay thêm một hằng enum (`inv-enum-constant-added`) vẫn không bị tính là tác động (precision giữ 1.00).

## Phân tích bỏ sót trên holdout

Toàn bộ 22 symbol còn bị bỏ sót đều do **giới hạn độ sâu 3**: chạy chẩn đoán `--max-depth 20` cho recall 1.00 ở cả ba chỉ số. Mỗi lần đi qua interface hoặc lớp cha tốn một bước (implementation → method của interface → lời gọi qua interface). Ví dụ `inv-find-impl-change`: `InMemoryStockRepository#find` → `StockRepository#find` → `DefaultInventoryService#available` → `InventoryService#available` → `StockController#available` là 4 bước, nên controller bị cắt. Kiến trúc controller → interface service → implementation → interface repository rất phổ biến, nên đây là hạn chế thực tế, không phải trường hợp hiếm.

Không có dương tính giả ở mọi độ sâu đã thử, nhưng fixture nhỏ nên điều này **không** chứng minh precision trên repo lớn.

### Độ nhạy theo độ sâu (holdout, indexer 0.3.0, chỉ để chẩn đoán)

| Độ sâu | Impact P / R | Endpoint P / R | Test P / R |
|---|---|---|---|
| 3 (mặc định) | 1.00 / 0.80 | 1.00 / 0.63 | 1.00 / 0.90 |
| 4 | 1.00 / 0.93 | 1.00 / 0.82 | 1.00 / 0.98 |
| 5 | 1.00 / 0.99 | 1.00 / 0.97 | 1.00 / 1.00 |
| 20 | 1.00 / 1.00 | 1.00 / 1.00 | 1.00 / 1.00 |

**Mặc định vẫn giữ 3.** Đổi tham số theo số đo holdout sẽ biến holdout thành tập dev, làm mất giá trị kiểm tra. Hướng xử lý đề xuất (chưa làm): không tính bước dispatch (`via=override`) vào ngân sách độ sâu, hoặc tăng độ sâu; thay đổi đó cần một tập holdout mới, tốt nhất trên repo thật, để đo cả precision.

## Thay đổi do benchmark phát hiện trước đây (tập `dev`, ghi trong ADR 0003/0004)

1. Precision của "symbol thay đổi" ban đầu 0.81: file hỏng cú pháp làm các file khác mất phân giải kiểu → khóa constructor đổi dạng → báo sai xóa + thêm. Sửa bằng ghép "loose key" → 1.00.
2. Method mới chưa được gọi bị chấm 30 điểm (ngang sửa logic giảm giá). Sửa chính sách test-risk → 2 điểm.

## Độ trễ

Mỗi case = index head (JVM khởi động mới) + phân tích, trên máy phát triển Windows, Docker chạy song song: p50 1.1 s / p95 1.2 s cho 58 case. Fixture nhỏ, nên số này **không** nói gì về mục tiêu p95 ≤ 120 s cho PR thật.

## Tái lập

```bash
mvn -B -q -pl java-indexer package -DskipTests
python benchmark/labeling/inventory_labels.py   # sinh lại đáp án holdout từ mô hình viết tay
python benchmark/run_benchmark.py               # in bảng all/dev/holdout, ghi benchmark/results/local.json
python benchmark/run_benchmark.py --max-depth 5 # chẩn đoán độ nhạy, không đổi mặc định
python benchmark/run_benchmark.py --out benchmark/results/latest.json   # chỉ khi cập nhật bằng chứng
```
