package com.acme.inventory.domain;

import com.acme.inventory.util.Quantities;

public class StockItem {
    private final String sku;
    private final int safetyStock;
    private int onHand;
    private String location = "main";

    public StockItem(String sku, int onHand, int safetyStock) {
        this.sku = sku;
        this.onHand = onHand;
        this.safetyStock = safetyStock;
    }

    public String sku() {
        return sku;
    }

    public int onHand() {
        return onHand;
    }

    public int safetyStock() {
        return safetyStock;
    }

    public void take(int quantity) {
        if (quantity > onHand) {
            throw new IllegalStateException("insufficient stock");
        }
        onHand -= quantity;
    }

    public void add(int quantity) {
        onHand += Quantities.requireNonNegative(quantity);
    }
}
