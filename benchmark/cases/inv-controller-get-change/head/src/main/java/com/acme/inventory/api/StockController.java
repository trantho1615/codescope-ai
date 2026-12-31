package com.acme.inventory.api;

import com.acme.inventory.domain.Reservation;
import com.acme.inventory.service.InventoryService;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/stock")
public class StockController {
    private final InventoryService inventory;

    public StockController(InventoryService inventory) {
        this.inventory = inventory;
    }

    @GetMapping("/{sku}")
    public int available(@PathVariable String sku) {
        return Math.max(0, inventory.available(sku));
    }

    @PostMapping("/{sku}/reservations")
    public Reservation reserve(@PathVariable String sku, @RequestBody ReserveRequest request) {
        return inventory.reserve(sku, request.quantity(), request.priority());
    }

    @DeleteMapping("/reservations/{id}")
    public void release(@PathVariable String id) {
        inventory.release(id);
    }

    public record ReserveRequest(int quantity, boolean priority) {
    }
}
