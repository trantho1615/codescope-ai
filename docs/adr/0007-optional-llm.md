# ADR 0007: LLM tùy chọn với đầu ra có cấu trúc và kiểm tra tham chiếu

Trạng thái: Đã chấp nhận — 08/12/2026; sửa 30/12/2026 (provider trung lập thay cho SDK của một hãng)

## Quyết định

- Mặc định `LLM_ENABLED=false`; báo cáo xác định không phụ thuộc LLM. Provider `openai-compatible` gọi bất kỳ máy chủ nào hỗ trợ API `POST /chat/completions` với structured output (`response_format` JSON Schema, `strict`), cấu hình bằng `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY`; provider `fake` cho test. Gọi thẳng qua `httpx`, không dùng SDK của hãng nào.
- `LLM_BASE_URL` phải là HTTPS (chỉ cho phép HTTP với localhost, ví dụ model chạy trên cùng máy); không theo redirect để API key không bị gửi sang host khác. Từ chối, cắt ngắn (`finish_reason` khác `stop`) hay lỗi mạng đều là `FAILED`, không dùng JSON dở dang.
- Chi phí ước tính chỉ có khi người vận hành khai báo giá (`LLM_INPUT_USD_PER_MTOK`, `LLM_OUTPUT_USD_PER_MTOK`); không có thì ghi `null` thay vì đoán giá.
- Ngữ cảnh gửi đi chỉ gồm khóa symbol, chữ ký, đường đi đồ thị, tiêu đề finding tĩnh và tên test — **không gửi thân code** — sau khi che các mẫu secret. System prompt coi mọi chuỗi từ repository là dữ liệu, không phải chỉ dẫn (chống prompt injection).
- Đầu ra bị từ chối toàn bộ (`REJECTED_OUTPUT`) nếu sai schema hoặc trích bất kỳ symbol nào không có trong ngữ cảnh, hoặc không có `supportingRefs`.
- Finding từ LLM luôn `source=LLM`, `verificationStatus=HYPOTHESIS`, `severity=INFO`; backend từ chối finding LLM tự nhận `STATIC_SUPPORTED`/`TEST_SUPPORTED` và có DB constraint làm lớp thứ hai.
- `llm_invocations` lưu provider, model, prompt version, token, độ trễ, chi phí ước tính.

## Vì sao

Vì repository không nên gắn với một nhà cung cấp cụ thể, dùng API dạng `chat/completions` (chuẩn trên thực tế, có ở dịch vụ hosted lẫn máy chủ tự host) thay vì SDK riêng của một hãng: đổi nhà cung cấp chỉ là đổi biến môi trường, và bớt một dependency.


Vì LLM có thể bịa tham chiếu, đối chiếu với artifact thật là cách rẻ nhất để không công bố khẳng định không có bằng chứng (đặc tả §6.6). Gửi ít ngữ cảnh làm giảm chất lượng giải thích nhưng giảm rò rỉ code riêng tư — chọn an toàn trước.

## Chưa đo

Phương án C của benchmark (có LLM) **chưa chạy** vì tốn tiền và cần API key; không có số liệu về giá trị gia tăng của LLM.
