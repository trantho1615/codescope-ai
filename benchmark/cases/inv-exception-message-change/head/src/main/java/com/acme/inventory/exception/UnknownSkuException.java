package com.acme.inventory.exception;

public class UnknownSkuException extends RuntimeException {
    public UnknownSkuException(String sku) {
        super("unknown SKU: " + sku);
    }
}
