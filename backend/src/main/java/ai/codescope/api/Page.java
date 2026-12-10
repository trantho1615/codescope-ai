package ai.codescope.api;

import java.util.List;

/** Paginated list response. Pages are zero-based; size is capped at 100. */
public record Page<T>(List<T> items, int page, int size, long total) {
    public static final int MAX_SIZE = 100;

    public record Request(int page, int size) {
        public static Request of(Integer page, Integer size) {
            int p = page == null ? 0 : page;
            int s = size == null ? 20 : size;
            if (p < 0 || p > 10_000 || s < 1 || s > MAX_SIZE) {
                throw new ApiException(400, "INVALID_PAGE", "page must be 0..10000 and size 1..100");
            }
            return new Request(p, s);
        }

        public int offset() { return page * size; }
    }
}
