package com.acme.orders.api;

import com.acme.orders.domain.Line;
import com.acme.orders.domain.Order;
import com.acme.orders.service.OrderService;
import java.util.List;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/v2/orders")
public class OrderController {
    private final OrderService orders;

    public OrderController(OrderService orders) {
        this.orders = orders;
    }

    @GetMapping("/{id}")
    public Order get(@PathVariable long id) {
        return orders.find(id).orElseThrow();
    }

    @PostMapping
    public Order create(@RequestBody CreateOrder request) {
        return orders.place(request.customer(), request.lines());
    }

    public record CreateOrder(String customer, List<Line> lines) {
    }
}
