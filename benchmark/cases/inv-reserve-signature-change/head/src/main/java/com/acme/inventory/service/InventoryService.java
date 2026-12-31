package com.acme.inventory.service;

import com.acme.inventory.domain.Reservation;

public interface InventoryService {
    int available(String sku);

    Reservation reserve(String sku, int quantity, boolean priority, String channel);

    void release(String reservationId);
}
