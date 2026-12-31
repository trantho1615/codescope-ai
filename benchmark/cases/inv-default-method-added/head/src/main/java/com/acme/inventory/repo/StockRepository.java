package com.acme.inventory.repo;

import com.acme.inventory.domain.StockItem;
import java.util.List;
import java.util.Optional;

public interface StockRepository {
    Optional<StockItem> find(String sku);

    void save(StockItem item);

    List<StockItem> all();

    default boolean exists(String sku) {
        return find(sku).isPresent();
    }
}
