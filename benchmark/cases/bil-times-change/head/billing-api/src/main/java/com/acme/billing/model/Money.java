package com.acme.billing.model;

public record Money(long cents) {
    public static final Money ZERO = new Money(0);

    public static Money of(long cents) {
        return new Money(cents);
    }

    public Money plus(Money other) {
        return new Money(cents + other.cents);
    }

    public Money times(int factor) {
        return new Money(Math.multiplyExact(cents, factor));
    }

    public Money percent(int basisPoints) {
        return new Money(cents * basisPoints / 10_000);
    }
}
