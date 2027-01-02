# ADR 0010: Độ sâu tác động tính theo lời gọi, bước dispatch miễn phí

Trạng thái: Đã chấp nhận — 02/01/2027. Bổ sung ADR 0003 và 0004.

## Bối cảnh

Bản trước duyệt ngược tối đa 3 bước, và mỗi lần đi từ implementation lên method của interface cũng tốn một bước. Với kiến trúc controller → interface service → implementation → interface repository, đi hết từ repository lên controller đã cần 4 bước, nên endpoint bị cắt. Trên holdout `inventory-service`, impact recall là 0.80, dưới mục tiêu 0.85 của đặc tả §9.2.

## Quyết định

1. **Ngân sách độ sâu chỉ đếm lời gọi.** Cạnh `override` có giá 0, vì lời gọi qua interface và implementation của nó là cùng một lời gọi. Đường đi được chọn theo ít lời gọi nhất, rồi ít bước nhất. Trường `depth` trong kết quả vẫn là số bước của đường đi, nên contract và cách UI vẽ đồ thị không đổi.
2. **Ngân sách mặc định là 5 lời gọi** (`IMPACT_MAX_DEPTH`), giới hạn 2.000 node giữ nguyên.
3. **Thay đổi chỉ ở field thì không đi theo tham chiếu mức kiểu.** Indexer 0.4.0 ghi thêm `shapeHash` (header, annotation, record component, tên hằng enum; không gồm field). Khi hash này không đổi, chỉ các nơi đọc đúng field đó bị tính là tác động.
4. **Lời gọi trong field initializer thuộc về constructor tường minh và các test của class.** Method `@BeforeEach`/`@AfterEach`/`@BeforeAll`/`@AfterAll` thuộc về mọi test của class.
5. **Method reference mà symbol solver không phân giải được** (`reduce(ZERO, Money::plus)`) được tìm theo tên trong kiểu đứng trước `::` và các supertype. Chỉ nhận khi có đúng một ứng viên.

## Vì sao là 5

Quyết định 1 được viết xong trước khi có `holdout-2`. Lần chạy đầu tiên trên tập đó chỉ đạt recall 0.81 với ngân sách 3, nên riêng việc miễn phí dispatch là chưa đủ. Để không chọn số chỉ vì nó đẹp trên benchmark, mức phình được đo trên code thật của chính dự án (backend và indexer, 160 method, tính cho từng method):

| Ngân sách (lời gọi) | Symbol tác động trung bình | p95 | Lớn nhất |
|---|---|---|---|
| 3 | 3.23 | 15 | 38 |
| 4 | 3.83 | 22 | 45 |
| **5** | **4.11** | **25** | **49** |
| 6 | 4.24 | 25 | 52 |
| không giới hạn | 4.38 | 25 | 52 |

Từ 3 lên 5 chỉ thêm khoảng một symbol mỗi method, và sau 5 gần như không tăng nữa.

## Phương án đã loại

- **Chỉ tăng độ sâu, vẫn tính dispatch:** độ sâu cần thiết sẽ phụ thuộc vào số interface trên đường đi, tức là phụ thuộc phong cách code chứ không phụ thuộc khoảng cách thật.
- **Bỏ giới hạn:** trên repo nhỏ thì tương đương, nhưng trên repo lớn một method tiện ích có thể kéo theo hàng nghìn caller. Giới hạn node khi đó cắt ở chỗ khó giải thích hơn.

## Hệ quả và giới hạn

- Điểm rủi ro của cùng một PR có thể tăng so với `codescope-analysis-0.4.0`, vì có nhiều symbol và endpoint được tìm thấy hơn. Công thức `heuristic-v2` không đổi.
- Spring inject bean nào vào đâu vẫn không được mô hình hóa. Khi method `@Bean` đổi, các consumer không được báo.
- Method lifecycle hoặc field initializer kế thừa từ lớp test cha chưa được nối.
- Sau lần sửa này cả ba tập benchmark đều đã được nhìn thấy. Muốn có số sạch mới thì cần repo thật do người khác viết và gán nhãn độc lập.
