# ADR 0003: Java indexer dạng CLI và diff theo symbol

Trạng thái: Đã chấp nhận — 08/12/2026

## Bối cảnh

Đặc tả yêu cầu parse Java bằng JavaParser + Symbol Solver trong `java-indexer`, Python không tự phân giải ngữ nghĩa Java, và cần ánh xạ thay đổi tới symbol ổn định.

## Quyết định

- `java-indexer` là CLI (`java -jar java-indexer.jar --root <dir> --out <file>`), worker Python gọi như tiến trình con với argv cố định, không qua shell, có timeout. Đầu ra là `contracts/java-index-artifact-v1.schema.json`, được Python validate trước khi dùng.
- Khóa symbol: `package.Outer.Inner#method(type1,type2)`, constructor là `#<init>(...)`, kiểu tham số lấy từ khai báo đã phân giải và **xóa generic** (`List<String>` → `java.util.List`). Khi không phân giải được, dùng cách viết trong source và đánh dấu `keyResolved=false`.
- Mỗi symbol có `bodyHash` = SHA-256 của bản in lại AST **không có comment/javadoc**. Diff so sánh hash giữa base và head thay vì so dòng.
- Lời gọi không phân giải được ở mức method nhưng phân giải được kiểu của receiver/kiểu được `new` (thường gặp với `record` và generic) tạo cạnh `TYPE_LEVEL` tới class, thay vì bị coi là "không biết".
- Override: phương thức cùng tên và số tham số trong supertype thuộc project được liên kết (`overrides`); Python biến thành cạnh `POSSIBLE` từ phương thức interface tới implementation (dynamic dispatch).
- Field (indexer 0.3.0, 31/12/2026): symbol CLASS liệt kê `fields` (field và hằng enum, mỗi cái một SHA-256 của khai báo + giá trị khởi tạo). Mỗi lần đọc/ghi field của project (tên đơn hoặc `this.x`/`Type.X`) thành một tham chiếu `RESOLVED` tới class với `reason=FIELD_ACCESS`, `name` = tên field, một lần cho mỗi cặp (member, field). Analyzer chỉ đi ngược qua cạnh field của những field thực sự đổi.
- File parse lỗi: không bịa symbol, ghi `FAILED` + dòng lỗi (không ghi thông báo parser vì nó trích nguyên source). Symbol của file đó bị loại khỏi diff để không bị đọc nhầm thành "đã xóa"; run thành `PARTIAL`.

## Vì sao

- Vì so hash AST đã chuẩn hóa nên thay đổi chỉ định dạng/comment không tạo symbol thay đổi (case benchmark `formatting-only`), thay vì so diff dòng rồi ánh xạ khoảng dòng (phức tạp hơn và nhạy với format). Đánh đổi: không biết *dòng nào* trong method đổi, chỉ biết method đổi.
- Vì CLI tách tiến trình nên crash/OOM của Symbol Solver không làm chết worker và có thể giới hạn `-Xmx`, timeout; thay vì nhúng vào backend (backend không nên chạy parser trên code bên ngoài) hoặc dựng thêm microservice (đặc tả yêu cầu tránh dịch vụ mới khi chưa cần).
- Benchmark phát hiện một lỗi thật: khi một file hỏng cú pháp, các file khác tham chiếu kiểu trong đó mất phân giải và khóa constructor đổi dạng. Diff ghép lại cặp ADD/DELETE theo "loose key" (tên kiểu rút gọn) khi một phía chưa phân giải, thay vì báo sai là xóa + thêm.

## Giới hạn đã biết

Field chỉ được theo dõi khi truy cập trực tiếp trong mã nguồn của project; truy cập qua reflection, getter do Lombok sinh ra hay field của thư viện ngoài thì không.

Reflection, proxy, DI, annotation meta/composed của Spring, method reference sang thư viện, đổi tên (RENAME) symbol chưa được nhận diện. Thư viện ngoài không có trên classpath nên lời gọi vào thư viện được đếm `externalCalls`, không tạo cạnh.
