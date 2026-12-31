package com.acme.inventory.policy;

import com.acme.inventory.domain.StockItem;

public class StandardPolicy extends ReservationPolicy {
    @Override
    protected int limit(StockItem item) {
        return item.onHand() - 2 * item.safetyStock();
    }
}
