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

## Cập nhật 02/01/2027 (indexer 0.5.0)

- **Khai báo nằm ngoài method cũng là thay đổi.** Constructor rút gọn của record (`Money { ... }`) là một symbol CONSTRUCTOR. Khối khởi tạo, thành viên annotation, tham số kiểu và `permits` nằm trong hash của class. Trước đó sửa các chỗ này cho kết quả 0 thay đổi, điểm 0.
- **Route là một phần của method.** Method có route khác giữa base và head được coi là bị sửa dù thân giữ nguyên, vì `@RequestMapping` trên class đổi route của mọi handler. Các annotation khác trên class controller (ví dụ `@PreAuthorize`) tạo cạnh `class-level` mức `POSSIBLE` từ handler tới class.
- **Khi khóa chỉ phân giải được ở một phía, khóa của head được dùng**, vì đồ thị dựng từ head.

**Chủ ý không báo:** lời gọi không phân giải được và không trùng tên với symbol nào của project không xuất hiện trong `/impact` hay `unresolvedReferences`. Hầu hết là lời gọi thư viện; liệt kê ra sẽ che mất các tham chiếu mơ hồ thật sự trong project. Bộ đếm `unresolvedReferences` chỉ đếm lời gọi trùng tên với quá nhiều symbol.

**Giá trị có trong schema nhưng chưa dùng:** cạnh `CONTAINS`, trạng thái `DISPROVED`, nguồn `COMBINED`, cột `error_message_sanitized`. Chúng có trong đặc tả §4.1 và được giữ để không phải đổi schema khi cần. Cột `owner_user_id` của đặc tả chưa tạo vì chưa có đăng nhập theo người dùng.
