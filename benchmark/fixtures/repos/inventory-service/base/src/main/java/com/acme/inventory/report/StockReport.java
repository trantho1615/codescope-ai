package com.acme.inventory.report;

import com.acme.inventory.domain.StockItem;
import java.util.List;

/** Legacy report kept for an external consumer; nothing in this repository calls it. */
public class StockReport {
    public String summary(List<StockItem> items) {
        return items.size() + " items";
    }
}
