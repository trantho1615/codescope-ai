package com.acme.inventory.policy;

import com.acme.inventory.domain.StockItem;

public class PriorityPolicy extends ReservationPolicy {
    @Override
    protected int limit(StockItem item) {
        return item.onHand() + item.safetyStock();
    }
}
