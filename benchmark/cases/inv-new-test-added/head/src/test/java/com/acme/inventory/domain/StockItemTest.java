package com.acme.inventory.domain;

import static org.junit.jupiter.api.Assertions.assertEquals;

import org.junit.jupiter.api.Test;

class StockItemTest {
    @Test
    void takeReducesOnHand() {
        var item = new StockItem("a", 5, 0);
        item.take(2);
        assertEquals(3, item.onHand());
    }
}
