package com.acme.inventory.policy;

import static org.junit.jupiter.api.Assertions.assertEquals;

import com.acme.inventory.domain.StockItem;
import org.junit.jupiter.api.Test;

class StandardPolicyTest {
    @Test
    void keepsSafetyStock() {
        assertEquals(7 , new StandardPolicy().grant(new StockItem("a", 10, 3), 8));
    }
}
