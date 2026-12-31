package com.acme.inventory.job;

import com.acme.inventory.domain.StockItem;
import com.acme.inventory.repo.StockRepository;

public class RestockJob {
    private static final int TARGET = 50;

    private final StockRepository stock;

    public RestockJob(StockRepository stock) {
        this.stock = stock;
    }

    public int run() {
        int restocked = 0;
        for (StockItem item : stock.all()) {
            int missing = TARGET - item.onHand();
            if (missing > 0) {
                item.add(missing);
                stock.save(item);
                restocked++;
            }
        }
        return restocked;
    }
}
