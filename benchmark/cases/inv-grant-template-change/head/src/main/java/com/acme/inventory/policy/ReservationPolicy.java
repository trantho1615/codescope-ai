package com.acme.inventory.policy;

import com.acme.inventory.domain.StockItem;

public abstract class ReservationPolicy {
    /** Template method: the subclass decides the limit, this class applies it. */
    public int grant(StockItem item, int requested) {
        int cap = Math.min(limit(item), item.onHand());
        return Math.max(1, Math.min(requested, cap));
    }

    protected abstract int limit(StockItem item);
}
