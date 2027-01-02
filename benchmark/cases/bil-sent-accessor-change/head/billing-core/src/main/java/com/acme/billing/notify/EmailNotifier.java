package com.acme.billing.notify;

import com.acme.billing.port.Notifier;
import java.util.ArrayList;
import java.util.List;
import org.springframework.stereotype.Component;

@Component
public class EmailNotifier implements Notifier {
    private final List<String> sent = new ArrayList<>();

    @Override
    public void send(String recipient, String message) {
        sent.add(recipient + ": " + MessageTemplates.sign(message));
    }

    public List<String> sent() {
        return new ArrayList<>(sent);
    }
}
