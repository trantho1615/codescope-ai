package com.acme.inventory.util;

public final class Percentages {
    private Percentages() {
    }

    public static int of(int part, int whole) {
        return whole == 0 ? 0 : part * 100 / whole;
    }
}
