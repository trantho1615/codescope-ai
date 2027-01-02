# ADR 0007: LLM tùy chọn với đầu ra có cấu trúc và kiểm tra tham chiếu

Trạng thái: Đã chấp nhận — 08/12/2026; sửa 30/12/2026 (provider trung lập thay cho SDK của một hãng); sửa 02/01/2027 (hai cấu hình `cloud`/`local`, prompt `explain-v2`)

## Quyết định

- Mặc định `LLM_ENABLED=false`; báo cáo xác định không phụ thuộc LLM. Có hai cấu hình dựng sẵn, chọn bằng `LLM_PROVIDER`: `cloud` (dịch vụ trả phí) và `local` (máy chủ model trên cùng máy). Người vận hành chỉ điền model và API key. Cả hai gọi `POST /chat/completions` với structured output qua `httpx`, không dùng SDK của hãng nào. `fake` dành cho test.
- Hai cấu hình có biến riêng (`LLM_CLOUD_*`, `LLM_LOCAL_*`) nên đổi qua lại không phải sửa key, và key trả phí không bao giờ được gửi tới máy chủ khác.
- `cloud` bắt buộc HTTPS và API key. `local` được dùng HTTP nhưng chỉ tới chính máy này (loopback hoặc `host.docker.internal`). Không theo redirect. Từ chối, cắt ngắn, lỗi HTTP, quá giờ đều là `FAILED` kèm mã lỗi ổn định (ví dụ `HTTP_401`), không dùng JSON dở dang và không lưu văn bản lỗi của dịch vụ.
- Symbol và test được gửi một lần rồi tham chiếu bằng ID ngắn (`S1`, `T1`). Schema gửi kèm chỉ cho phép đúng các ID đó, nên model không thể nêu symbol hay test không tồn tại. Worker kiểm lại rồi đổi ID về tên thật.
- Prompt có ngân sách ký tự theo cấu hình (`local` 7000, `cloud` 60000). Khi phải bỏ bớt, báo cáo ghi `LLM_CONTEXT_SHORTENED`.
- Lựa chọn LLM là một phần khóa định danh của run (`ANALYSIS_CONFIG_TAG`), nên bật LLM hoặc đổi model thì cùng một PR được phân tích lại.
- Chi phí ước tính chỉ có khi người vận hành khai báo giá (`LLM_CLOUD_INPUT_USD_PER_MTOK`, `LLM_CLOUD_OUTPUT_USD_PER_MTOK`); không có thì ghi `null` thay vì đoán giá.
- Ngữ cảnh gửi đi chỉ gồm khóa symbol, chữ ký, đường đi đồ thị, tiêu đề finding tĩnh và tên test — **không gửi thân code** — sau khi che các mẫu secret. System prompt coi mọi chuỗi từ repository là dữ liệu, không phải chỉ dẫn (chống prompt injection).
- Đầu ra bị từ chối toàn bộ (`REJECTED_OUTPUT`) nếu sai schema hoặc trích bất kỳ symbol nào không có trong ngữ cảnh, hoặc không có `supportingRefs`.
- Finding từ LLM luôn `source=LLM`, `verificationStatus=HYPOTHESIS`, `severity=INFO`; backend từ chối finding LLM tự nhận `STATIC_SUPPORTED`/`TEST_SUPPORTED` và có DB constraint làm lớp thứ hai.
- `llm_invocations` lưu provider, model, prompt version, token, độ trễ, chi phí ước tính.

## Vì sao

Vì repository không nên gắn với một nhà cung cấp cụ thể, dùng API dạng `chat/completions` (chuẩn trên thực tế, có ở dịch vụ hosted lẫn máy chủ tự host) thay vì SDK riêng của một hãng: đổi nhà cung cấp chỉ là đổi biến môi trường, và bớt một dependency.

Vì LLM có thể bịa tham chiếu, đối chiếu với artifact thật là cách rẻ nhất để không công bố khẳng định không có bằng chứng (đặc tả §6.6). Gửi ít ngữ cảnh làm giảm chất lượng giải thích nhưng giảm rò rỉ code riêng tư — chọn an toàn trước.

Vì sao dùng ID và ngân sách: lần thử đầu với model local thật cho thấy ba lỗi mà test giả lập không thấy. Ollama cắt prompt còn 2050 token mà không báo lỗi; model bịa tên test không tồn tại; câu trả lời bị cắt vì phải chép lại khóa symbol dài.

## Đã đo và chưa đo

Phương án C đã chạy với một model local 7B, xem `benchmark-report.md`. **Chưa chạy** với dịch vụ trả phí vì cần API key.
