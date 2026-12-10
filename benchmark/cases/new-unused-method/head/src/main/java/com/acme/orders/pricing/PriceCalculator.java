package com.acme.orders.pricing;

import com.acme.orders.domain.Line;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.Currency;
import java.util.List;

public class PriceCalculator {
    private static final Currency DEFAULT = Currency.getInstance("EUR");

    /** Total in the default currency. */
    public BigDecimal total(List<Line> lines) {
        return total(lines, DEFAULT);
    }

    public BigDecimal total(List<Line> lines, Currency currency) {
        BigDecimal sum = BigDecimal.ZERO;
        for (Line line : lines) {
            sum = sum.add(line.amount());
        }
        return Rounding.round(sum, currency.getDefaultFractionDigits());
    }

    public BigDecimal tax(BigDecimal amount) {
        return amount.multiply(new BigDecimal("0.2"));
    }

    public static final class Rounding {
        private Rounding() {
        }

        static BigDecimal round(BigDecimal value, int digits) {
            return value.setScale(digits, RoundingMode.HALF_EVEN);
        }
    }
}
