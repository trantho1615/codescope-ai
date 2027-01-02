package com.acme.billing.web;

import com.acme.billing.payment.CardGateway;
import com.acme.billing.payment.RetryingGateway;
import com.acme.billing.port.PaymentGateway;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

@Configuration
public class BillingConfig {
    @Bean
    public PaymentGateway paymentGateway() {
        return new RetryingGateway(new RetryingGateway(new CardGateway()));
    }
}
