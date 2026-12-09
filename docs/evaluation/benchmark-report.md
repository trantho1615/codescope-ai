# Báo cáo benchmark — 08/12/2026

**Đây là số đo thật trên một bộ dữ liệu nhỏ do dự án tự viết, không phải bằng chứng về độ chính xác trên repository thực tế.**

## Bộ dữ liệu

- 1 dự án fixture Java sở hữu (`benchmark/fixtures/repos/orders-service`, 12 file: controller Spring, interface + implementation, overload, nested class, record, thư viện ngoài không phân giải được, 3 test JUnit).
- 14 case (`benchmark/cases/*/case.json`), mỗi case là overlay lên base. Đáp án (symbol đổi, symbol bị tác động, endpoint, test liên quan, trạng thái, rule bắt buộc) **được viết tay trước khi chạy thuật toán** và không chỉnh theo kết quả. Đáp án ghi tác động *thật* kể cả khi nằm ngoài độ sâu 3 — nên recall < 100% là có chủ đích.
- Mục tiêu đặc tả là 50–100 case với tập kiểm tra tách riêng; **chưa đạt** (14 case, chưa tách train/test vì chưa tinh chỉnh tham số theo dữ liệu, ngoại trừ hai thay đổi rule nêu bên dưới).

## Phương án

- **A**: diff theo symbol + quy tắc tĩnh, không đồ thị; test chọn theo quy ước tên `<Class>Test`.
- **B**: A + đồ thị lời gọi và BFS ngược độ sâu 3 (bản đang triển khai).
- **C**: B + LLM — **chưa chạy** (cần API key, có chi phí).

## Kết quả (micro-average trên 14 case)

| Chỉ số | A precision / recall | B precision / recall | B F1 |
|---|---|---|---|
| Symbol thay đổi | 1.00 / 1.00 | 1.00 / 1.00 | 1.00 |
| Symbol bị tác động | – / 0.00 | **1.00 / 0.89** (24/27) | 0.94 |
| Endpoint bị tác động | 1.00 / 0.11 | **1.00 / 0.78** (7/9) | 0.88 |
| Test liên quan | 0.78 / 0.50 | **1.00 / 0.93** (13/14) | 0.96 |

Mục tiêu tạm thời của đặc tả: impact recall ≥ 85% (**đạt 89%**), test-selection recall ≥ 80% (**đạt 93%**) — trên fixture được hỗ trợ, không suy rộng.

Trạng thái và rule bắt buộc: 14/14 case đúng (vd. `parse-error` → `PARTIAL` + `UNPARSED_FILES`, không báo xóa nhầm; `formatting-only` → 0 symbol đổi, điểm 0).

## Các lần bỏ sót (đều do giới hạn độ sâu 3)

| Case | Bỏ sót | Lý do |
|---|---|---|
| `private-helper-change` | `OrderController#create`, endpoint `POST /orders` | cách 4 bước |
| `nested-rounding-change` | `OrderService#place`, `OrderController#create`, `DefaultOrderServiceTest` | cách 4–5 bước |

Tăng độ sâu sẽ tăng recall nhưng có thể giảm precision trên repo lớn; đặc tả chọn mặc định 3. Có thể cấu hình `IMPACT_MAX_DEPTH`. Chưa đo đánh đổi này trên repo thật.

## Thay đổi do benchmark phát hiện (đã sửa, ghi trong ADR 0003/0004)

1. Precision của "symbol thay đổi" ban đầu 0.81: file hỏng cú pháp làm các file khác mất phân giải kiểu → khóa constructor đổi dạng → báo sai xóa + thêm. Sửa bằng ghép "loose key" → 1.00.
2. Method mới chưa được gọi bị chấm 30 điểm (ngang sửa logic giảm giá). Sửa chính sách test-risk → 2 điểm.

## Độ trễ

Mỗi case = index head (JVM khởi động mới) + phân tích, trên máy phát triển Windows, Docker đang chạy song song. Hai lần đo: p50 2.2 s / p95 2.3 s và p50 5.0 s / p95 6.3 s (lần sau máy đang tải nặng). Fixture nhỏ, nên số này **không** nói gì về mục tiêu p95 ≤ 120 s cho PR thật.

## Tái lập

```bash
mvn -B -q -pl java-indexer package -DskipTests
python benchmark/run_benchmark.py          # in bảng, ghi benchmark/results/local.json (không commit)
python benchmark/run_benchmark.py --out benchmark/results/latest.json   # chỉ khi cập nhật bằng chứng
```
