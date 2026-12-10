# ADR 0007: LLM tùy chọn với đầu ra có cấu trúc và kiểm tra tham chiếu

Trạng thái: Đã chấp nhận — 08/12/2026

## Quyết định

- Mặc định `LLM_ENABLED=false`; báo cáo xác định không phụ thuộc LLM. Provider `anthropic` dùng SDK chính thức (`anthropic==2.18.0`), model mặc định `claude-opus-5-5`, structured output (`output_config.format` JSON Schema), server-side fallback khi bị từ chối; provider `fake` cho test.
- Ngữ cảnh gửi đi chỉ gồm khóa symbol, chữ ký, đường đi đồ thị, tiêu đề finding tĩnh và tên test — **không gửi thân code** — sau khi che các mẫu secret. System prompt coi mọi chuỗi từ repository là dữ liệu, không phải chỉ dẫn (chống prompt injection).
- Đầu ra bị từ chối toàn bộ (`REJECTED_OUTPUT`) nếu sai schema hoặc trích bất kỳ symbol nào không có trong ngữ cảnh, hoặc không có `supportingRefs`.
- Finding từ LLM luôn `source=LLM`, `verificationStatus=HYPOTHESIS`, `severity=INFO`; backend từ chối finding LLM tự nhận `STATIC_SUPPORTED`/`TEST_SUPPORTED` và có DB constraint làm lớp thứ hai.
- `llm_invocations` lưu provider, model, prompt version, token, độ trễ, chi phí ước tính.

## Vì sao

Vì LLM có thể bịa tham chiếu, đối chiếu với artifact thật là cách rẻ nhất để không công bố khẳng định không có bằng chứng (đặc tả §6.6). Gửi ít ngữ cảnh làm giảm chất lượng giải thích nhưng giảm rò rỉ code riêng tư — chọn an toàn trước.

## Chưa đo

Phương án C của benchmark (có LLM) **chưa chạy** vì tốn tiền và cần API key; không có số liệu về giá trị gia tăng của LLM.
