# Báo cáo benchmark — 02/01/2027

**Đây là số đo thật trên bộ dữ liệu do dự án tự viết, không phải bằng chứng về độ chính xác trên repository thực tế.**

## Kết luận ngắn

- **Số sạch gần nhất** là lần chạy đầu tiên trên `holdout-2`, khi nhãn đã chốt và analyzer chưa từng thấy fixture: impact recall **0.81**, endpoint recall **0.62**, test recall **0.76**, impact precision 0.94. Mục tiêu impact recall ≥ 0.85 và test recall ≥ 0.80 **chưa đạt** ở lần đo này.
- Các lỗi do lần chạy đó chỉ ra đã được sửa (ADR 0010). Bản hiện tại đúng cả 103 case, nhưng trên dữ liệu **đã thấy**. Con số 1.00 chỉ có nghĩa là bộ hồi quy xanh, **không phải** ước lượng độ chính xác.

## Bộ dữ liệu

| Fixture | File Java | Đặc điểm | Case | Tập |
|---|---|---|---|---|
| `orders-service` | 12 | controller Spring, interface + implementation, overload, nested class, record, thư viện ngoài không phân giải được | 17 | `dev` |
| `inventory-service` | 23 | template method, dispatch qua interface, method reference, lambda, enum, record, hằng số, exception, 2 controller | 44 | `holdout` |
| `billing-service` | 32 | Maven **3 module**, constructor injection kiểu Spring, `@Bean`, `List<TaxPolicy>` được inject, interface generic có default method, decorator, template method dưới interface | 42 | `holdout-2` |

- Mỗi case là overlay lên base của fixture. 41 overlay của `billing-service` đã được kiểm là biên dịch được; case còn lại cố ý sai cú pháp. 8 test của fixture base đều pass.
- Nhãn của hai tập holdout sinh từ mô hình phụ thuộc viết tay (`benchmark/labeling/`), lan truyền ngược **không giới hạn độ sâu**. CI chặn nếu `case.json` lệch mô hình.
- Nhãn `holdout-2` được chốt trước lần chạy đầu và **không sửa nhãn nào sau đó** (SHA-256 của 42 file `case.json` nối theo tên: `d90d96ddf408…`). Trước khi chạy chỉ kiểm rằng mỗi khóa symbol viết đúng chính tả. Người viết fixture, nhãn và analyzer là một, nên tập này sạch về dữ liệu nhưng không độc lập về tác giả.
- Nhãn không mô hình hóa việc Spring inject bean nào vào đâu.

## Phương án

- **A**: diff theo symbol + quy tắc tĩnh, không đồ thị; test chọn theo quy ước tên `<Class>Test`.
- **B**: A + đồ thị lời gọi và duyệt ngược (bản đang triển khai: 5 lời gọi, dispatch miễn phí).
- **C**: B + LLM — đã đo với một model local, chưa đo với dịch vụ trả phí. Xem mục "Phương án C".

## Diễn biến trên `holdout-2` (precision / recall)

| Bản analyzer | Symbol bị tác động | Endpoint | Test liên quan | Dữ liệu |
|---|---|---|---|---|
| 0.4.0: 3 bước, dispatch tốn bước | 0.93 / 0.59 | 1.00 / 0.31 | 0.93 / 0.63 | đo lại để so sánh |
| **Dispatch miễn phí, 3 lời gọi** | **0.94 / 0.81** | **1.00 / 0.62** | **0.94 / 0.76** | **sạch: lần chạy đầu** |
| Như trên + sửa 3 lỗi | 1.00 / 0.82 | 1.00 / 0.60 | 1.00 / 0.80 | đã thấy |
| 0.5.0: + 5 lời gọi | 1.00 / 1.00 | 1.00 / 1.00 | 1.00 / 1.00 | đã thấy |
| 0.6.0 hiện tại: rule chính xác hơn, so với điểm rẽ nhánh | 1.00 / 1.00 | 1.00 / 1.00 | 1.00 / 1.00 | đã thấy |

Trên `holdout` cũ, riêng việc miễn phí dispatch đã nâng impact recall từ 0.80 lên 0.99. Nếu chỉ nhìn tập đó thì đã kết luận nhầm là xong. Phương án A trên `holdout-2`: endpoint recall 0.04, test precision 0.58 / recall 0.24.

## Lỗi do `holdout-2` chỉ ra

1. **Chuỗi lời gọi dài thật sự.** Từ `Money#percent` tới controller là 5 lời gọi dù đã bỏ qua dispatch. Ngân sách được nâng lên 5 dựa trên mức phình đo trên code thật của dự án, xem bảng trong ADR 0010.
2. **Method reference trong lời gọi generic** (`reduce(Money.ZERO, Money::plus)`) không phân giải được và bị bỏ qua.
3. **Constructor gọi trong field initializer của class test** không nối tới test nào.
4. **Dương tính giả khi chỉ một hằng số đổi.** Đổi `Money.ZERO` kéo theo mọi nơi tạo `Money` (11 symbol và 3 test thừa).

Trạng thái và rule bắt buộc đúng ở 103/103 case. Case `new-interface-added` (thêm 02/01/2027, viết sau khi thấy lỗi trên PR #59) còn kiểm tra rule **không được** báo, qua trường `absentFindings`; `inv-default-method-added` cũng vậy. Các case khác chưa chấm cảnh báo thừa. Việc này chạy trong CI và chặn merge nếu lệch.

## Rà soát ngày 02/01/2027: lỗi mà benchmark không bắt được

Đọc lại toàn bộ code theo đặc tả và chạy trên PR thật cho thấy điểm 1.00 ở trên che nhiều lỗi, vì không case nào chạm tới chúng. Ví dụ: đổi `@RequestMapping` trên class controller, hay thêm constructor rút gọn vào record, trước đây cho 0 thay đổi và điểm 0. Hai case `controller-base-path-changed` và `record-compact-constructor-added` (tập `dev`, viết sau khi thấy lỗi) giữ cho chúng không quay lại.

Điểm của 7 case đổi do rule chính xác hơn, nhãn không đổi:

| Case | Trước | Nay | Lý do |
|---|---|---|---|
| `bil-service-method-added`, `interface-method-added`, `inv-interface-method-added` | 32 | 13 | method mới chưa có code cũ nào gọi tới, không tính là nguy cơ hồi quy |
| `inv-default-method-added` | 12 | 2 | default method không phá implementation nào |
| `inv-method-renamed` | 34 | 17 | test gọi tên mới, không còn bị coi là thiếu test |
| `inv-method-removed-test-updated` | 20 | 15 | như trên |
| `inv-record-component-added` | 33 | 42 | đổi thành phần của record là đổi constructor public |

## Những gì đặc tả §9.2 yêu cầu mà chưa đo

- **Precision và tỷ lệ báo sai của finding.** Nhãn chỉ ghi rule bắt buộc và vài rule cấm, chưa ghi đủ mọi finding đúng của từng case. Số precision ở trên là của symbol, endpoint và test, không phải của finding.
- **Recall trên repo của người khác, do người khác gán nhãn.**
- **Tỷ lệ khẳng định không có bằng chứng của LLM** (xem phương án C).

## Thay đổi do benchmark phát hiện trước đó (tập `dev`, ghi trong ADR 0003/0004)

1. Precision của "symbol thay đổi" ban đầu 0.81: file hỏng cú pháp làm các file khác mất phân giải kiểu → khóa constructor đổi dạng → báo sai xóa + thêm. Sửa bằng ghép "loose key" → 1.00.
2. Method mới chưa được gọi bị chấm 30 điểm (ngang sửa logic giảm giá). Sửa chính sách test-risk → 2 điểm.

## Phương án C (B + LLM)

Đo ngày 02/01/2027 bằng `benchmark/run_llm.py`: 12 case lấy cách đều, model local `qwen2.5-coder:7b` trên Ollama (GPU laptop 8 GB), prompt `explain-v2`. Kết quả thô kèm toàn bộ văn bản: `benchmark/results/llm-local.json`.

| Chỉ số | Kết quả |
|---|---|
| Trả lời đúng hợp đồng | 12/12 |
| Giả thuyết mỗi câu trả lời | 3.0 |
| Test được đề xuất / test B đã chọn | 1.00 |
| Recall của test đề xuất so với nhãn | 1.00 |
| Độ trễ p50 / lâu nhất | 10.9 s / 16.7 s |
| Token vào / ra (tổng) | 6409 / 6449 |

**Đọc kết quả:** với model 7B này, **chưa thấy LLM đem lại giá trị ngoài phương án B**.
- Test đề xuất luôn nằm trong tập B đã chọn (schema bắt buộc), nên C không thể tăng recall. Precision của nó cũng cao sẵn nhờ B, không phải công của model. Model liệt kê lại toàn bộ tập, mà mỗi case chỉ có 1–3 test, nên mẫu này cũng không đo được khả năng xếp ưu tiên.
- Đọc thủ công: các giả thuyết chủ yếu diễn đạt lại đường đi trong đồ thị ("thay đổi X có thể ảnh hưởng Y"). Trên PR #57 thật, model còn nói `JavaIndexer` ảnh hưởng `AnalysisQueries`, trong khi hai module này không gọi nhau.
- Nhãn không nói giả thuyết nào đúng, nên không có số đo chất lượng nội dung. Cỡ mẫu 12 chỉ đủ để kiểm tra luồng.
- Chưa đo với dịch vụ trả phí. Lệnh: `LLM_PROVIDER=cloud` rồi chạy `run_llm.py`, bắt đầu với `--cases 3`.

## PR thật của chính repo này

Chạy toàn luồng (tải từ GitHub, webhook ký, hàng đợi, worker, LLM local, báo cáo) với `scripts/analyze_pr.py`, bỏ qua `benchmark/`:

| PR | Trạng thái | Điểm | Thay đổi | Thời gian gồm LLM |
|---|---|---|---|---|
| #55 runner cô lập | COMPLETED | 71 HIGH | 15 | 27 s |
| #57 độ sâu theo lời gọi | COMPLETED | 79 HIGH | 16 | 31 s |

Nếu không bỏ qua `benchmark/`, PR #57 báo 132 thay đổi (116 là fixture) và luôn `PARTIAL` vì một fixture cố ý sai cú pháp. Chưa có nhãn cho các PR này, nên đây là bằng chứng chạy được, không phải độ chính xác.

Chạy lại bằng analyzer 0.6.0 (02/01/2027, chỉ tải và phân tích, không qua hàng đợi, không LLM): worker so với điểm rẽ nhánh thay vì `base.sha`, hai commit khác nhau ở cả hai PR.

| PR | Điểm | Thay đổi | Ghi chú |
|---|---|---|---|
| #59 GitHub App và tracing | 65 HIGH (bản 0.5.0: 68) | 39 | 7 finding |
| #60 sửa rule interface | 5 LOW | 1 | 0 finding |

## Độ trễ

- **Fixture nhỏ** (index head + analyze, JVM khởi động mới): p50 1.6 s / p95 2.4 s cho 101 case (`--jobs 4`, 02/01/2027). Lần đo 31/12 lúc máy rảnh hơn là 1.1 s / 1.2 s; lần chạy 103 case của bản 0.6.0, lúc máy gần hết RAM, là 3.0 s / 4.6 s.
- **Repo cỡ giới hạn của đặc tả §9.3** (`benchmark/measure_scale.py`: 52.560 dòng, 600 file, đổi 10 file; index cả base và head như worker): trung vị 71.4 s, lâu nhất 72.1 s trong 3 lần chạy. Mục tiêu p95 ≤ 120 s: cả 3 lần đều đạt, nhưng 3 lần là quá ít để gọi là p95. Mã nguồn là code thật của dự án nhân bản dưới package khác nhau, nên thời gian parse và phân giải thực tế, còn hình dạng đồ thị thì không.

## Tái lập

```bash
mvn -B -q -pl java-indexer package -DskipTests
python benchmark/labeling/inventory_labels.py && python benchmark/labeling/billing_labels.py
python benchmark/run_benchmark.py --jobs 4      # bảng theo từng tập, ghi benchmark/results/local.json
python benchmark/run_benchmark.py --max-depth 3 # độ nhạy, không đổi mặc định
python benchmark/measure_scale.py               # độ trễ trên repo khoảng 50.000 dòng
python benchmark/run_benchmark.py --out benchmark/results/latest.json   # chỉ khi cập nhật bằng chứng
```
