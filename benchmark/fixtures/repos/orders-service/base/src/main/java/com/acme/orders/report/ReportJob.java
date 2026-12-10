package com.acme.orders.report;

import com.acme.orders.repo.OrderRepository;
import io.micrometer.core.instrument.Metrics;

public class ReportJob {
    private final OrderRepository repository;

    public ReportJob(OrderRepository repository) {
        this.repository = repository;
    }

    public long run() {
        Metrics.counter("reports").increment();
        return repository.nextId() - 1;
    }
}
