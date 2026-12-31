package com.acme.inventory.domain;

public enum ReservationStatus {
    FULL,
    PARTIAL,
    REJECTED;

    public static ReservationStatus of(int granted, int requested) {
        if (granted == 0) {
            return REJECTED;
        }
        return granted >= requested ? FULL : PARTIAL;
    }
}
