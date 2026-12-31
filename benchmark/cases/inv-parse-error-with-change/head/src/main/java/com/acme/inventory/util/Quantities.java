package com.acme.inventory.util;

public final class Quantities {
    private Quantities() {
    }

    public static int requireNonNegative(int quantity) {
        if (quantity < 0 || quantity > 10_000) {
            throw new IllegalArgumentException("negative quantity: " + quantity);
        }
        return quantity;
    }
}
