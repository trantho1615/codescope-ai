package com.acme.orders.service;

import com.acme.orders.domain.Order;

public interface OrderExporter {
    String export(Order order);
}
