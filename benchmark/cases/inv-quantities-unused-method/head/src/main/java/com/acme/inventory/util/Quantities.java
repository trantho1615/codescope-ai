package com.acme.inventory.util;

public final class Quantities {
    private Quantities() {
    }

    public static int requireNonNegative(int quantity) {
        if (quantity < 0) {
            throw new IllegalArgumentException("negative quantity: " + quantity);
        }
        return quantity;
    }

    public static int clamp(int value, int min, int max) {
        return Math.max(min, Math.min(max, value));
    }
}
