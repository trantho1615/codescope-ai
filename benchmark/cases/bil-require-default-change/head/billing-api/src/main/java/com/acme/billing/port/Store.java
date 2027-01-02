package com.acme.billing.port;

import com.acme.billing.error.NotFoundException;
import java.util.Optional;

public interface Store<T, K> {
    Optional<T> byKey(K key);

    void put(T value);

    default T require(K key) {
        return byKey(java.util.Objects.requireNonNull(key)).orElseThrow(() -> new NotFoundException(String.valueOf(key)));
    }
}
