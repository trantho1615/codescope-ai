package com.acme.inventory.repo;

import com.acme.inventory.domain.StockItem;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.concurrent.ConcurrentHashMap;

public class InMemoryStockRepository implements StockRepository {
    private final Map<String, StockItem> items = new ConcurrentHashMap<>();

    @Override
    public Optional<StockItem> find(String sku) {
        return Optional.ofNullable(items.get(sku));
    }

    @Override
    public void save(StockItem item) {
        items.putIfAbsent(item.sku(), item);
    }

    @Override
    public List<StockItem> all() {
        return new ArrayList<>(items.values());
    }
}
