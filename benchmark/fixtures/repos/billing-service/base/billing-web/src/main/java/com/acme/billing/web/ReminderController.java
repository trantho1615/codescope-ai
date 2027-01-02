package com.acme.billing.web;

import com.acme.billing.service.ReminderJob;
import java.time.LocalDate;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/reminders")
public class ReminderController {
    private final ReminderJob job;

    public ReminderController(ReminderJob job) {
        this.job = job;
    }

    @PostMapping
    public int run() {
        return job.run(LocalDate.now());
    }
}
