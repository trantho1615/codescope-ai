package com.acme.inventory.job;

import static org.junit.jupiter.api.Assertions.assertEquals;

import com.acme.inventory.domain.StockItem;
import com.acme.inventory.repo.InMemoryStockRepository;
import org.junit.jupiter.api.Test;

class RestockJobTest {
    @Test
    void topsUpLowItems() {
        var repo = new InMemoryStockRepository();
        repo.save(new StockItem("a", 5, 0));
        assertEquals(1, new RestockJob(repo).run());
    }
}
