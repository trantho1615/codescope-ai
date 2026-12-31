package com.acme.inventory.api;

import com.acme.inventory.job.RestockJob;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/admin")
public class AdminController {
    private final RestockJob job;

    public AdminController(RestockJob job) {
        this.job = job;
    }

    @PostMapping("/restock")
    public int restock() {
        return Math.max(0, job.run());
    }
}
