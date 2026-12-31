package com.acme.inventory.service;

import static org.junit.jupiter.api.Assertions.assertEquals;

import com.acme.inventory.domain.StockItem;
import com.acme.inventory.events.LoggingPublisher;
import com.acme.inventory.policy.PriorityPolicy;
import com.acme.inventory.policy.StandardPolicy;
import com.acme.inventory.repo.InMemoryStockRepository;
import org.junit.jupiter.api.Test;

class DefaultInventoryServiceTest {
    @Test
    void reservesWithinLimit() {
        var repo = new InMemoryStockRepository();
        repo.save(new StockItem("a", 10, 2));
        var service = new DefaultInventoryService(repo, new StandardPolicy(), new PriorityPolicy(),
                new LoggingPublisher());
        var reservation = service.reserve("a", 5, false, "test");
        assertEquals(5, reservation.quantity());
    }

    @Test
    void unknownSkuHasNoStock() {
        var service = new DefaultInventoryService(new InMemoryStockRepository(), new StandardPolicy(),
                new PriorityPolicy(), new LoggingPublisher());
        assertEquals(0, service.available("missing"));
    }
}
