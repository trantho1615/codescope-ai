package com.acme.inventory.service;

import com.acme.inventory.domain.Reservation;
import com.acme.inventory.domain.ReservationStatus;
import com.acme.inventory.domain.StockItem;
import com.acme.inventory.events.EventPublisher;
import com.acme.inventory.exception.UnknownSkuException;
import com.acme.inventory.policy.ReservationPolicy;
import com.acme.inventory.repo.StockRepository;
import com.acme.inventory.util.Quantities;
import java.util.UUID;

public class DefaultInventoryService implements InventoryService {
    private final StockRepository stock;
    private final ReservationPolicy standard;
    private final ReservationPolicy priority;
    private final EventPublisher events;

    public DefaultInventoryService(StockRepository stock, ReservationPolicy standard, ReservationPolicy priority,
            EventPublisher events) {
        this.stock = stock;
        this.standard = standard;
        this.priority = priority;
        this.events = events;
    }

    @Override
    public int available(String sku) {
        return stock.find(sku).map(StockItem::onHand).orElse(0);
    }

    @Override
    public Reservation reserve(String sku, int quantity, boolean priorityOrder) {
        StockItem item = stock.find(sku).orElseThrow(() -> new UnknownSkuException(sku));
        ReservationPolicy policy = priorityOrder ? priority : standard;
        int granted = policy.grant(item, Quantities.requireNonNegative(quantity));
        item.take(granted);
        stock.save(item);
        Reservation reservation = new Reservation(UUID.randomUUID().toString(), sku, granted,
                ReservationStatus.of(granted, quantity));
        events.publish("reserved", reservation.id());
        return reservation;
    }

    /** Releasing only emits an event; stock is returned by the restock job. */
    @Override
    public void release(String reservationId)
    {
        events.publish( "released",   reservationId );
    }
}
