package com.acme.inventory.domain;

public record Reservation(String id, String sku, int quantity, ReservationStatus status, java.time.Instant createdAt) {
}
