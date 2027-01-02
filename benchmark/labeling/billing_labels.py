"""Ground truth for the billing-service cases (split `holdout-2`), from a hand-written dependency model.

Written by reading the fixture source, before the indexer or analyzer ever ran on this fixture. Same rules as
inventory_labels.py: calls, constructor calls, method references, calls inside lambdas, dynamic dispatch
(supertype method -> override) and the field reads listed per case, with no depth bound. Instance field
initialisers of a test class run before each of its tests, so every test method depends on them.

Not labelled: which bean Spring injects where. A consumer depends on the interface it calls and, through
dispatch, on every implementation in the project; a changed @Bean method therefore has no labelled callers.

Run it after editing the model or a case: python benchmark/labeling/billing_labels.py
"""

from common import Model, write_cases

P = "com.acme.billing."
S = "java.lang.String"
DATE = "java.time.LocalDate"
MONEY = P + "model.Money"
INVOICE = P + "model.Invoice"

# Short aliases -> symbol keys.
K = {
    "M": MONEY,
    "M.of": MONEY + "#of(long)",
    "M.plus": f"{MONEY}#plus({MONEY})",
    "M.times": MONEY + "#times(int)",
    "M.percent": MONEY + "#percent(int)",
    "IL.total": P + "model.InvoiceLine#total()",
    "IS.settled": P + "model.InvoiceStatus#isSettled()",
    "INV.ctor": f"{INVOICE}#<init>({S},{S},{S},{DATE},java.util.List)",
    "INV.id": INVOICE + "#id()",
    "INV.customer": INVOICE + "#customer()",
    "INV.region": INVOICE + "#region()",
    "INV.dueDate": INVOICE + "#dueDate()",
    "INV.status": INVOICE + "#status()",
    "INV.subtotal": INVOICE + "#subtotal()",
    "INV.markPaid": INVOICE + "#markPaid()",
    "ST.byKey": P + "port.Store#byKey(K)",
    "ST.put": P + "port.Store#put(T)",
    "ST.require": P + "port.Store#require(K)",
    "IST.unsettled": P + "port.InvoiceStore#unsettled()",
    "PG.charge": f"{P}port.PaymentGateway#charge({S},{MONEY})",
    "PG.charge3": f"{P}port.PaymentGateway#charge({S},{MONEY},{S})",
    "TP.applies": f"{P}port.TaxPolicy#appliesTo({S})",
    "TP.taxOn": f"{P}port.TaxPolicy#taxOn({MONEY})",
    "N.send": f"{P}port.Notifier#send({S},{S})",
    "BS.find": f"{P}port.BillingService#find({S})",
    "BS.total": f"{P}port.BillingService#total({S})",
    "BS.pay": f"{P}port.BillingService#pay({S})",
    "BS.settled": f"{P}port.BillingService#settled({S})",
    "NF.ctor": f"{P}error.NotFoundException#<init>({S})",
    "IMS.byKey": f"{P}store.InMemoryInvoiceStore#byKey({S})",
    "IMS.put": f"{P}store.InMemoryInvoiceStore#put({INVOICE})",
    "IMS.unsettled": P + "store.InMemoryInvoiceStore#unsettled()",
    "RTP.taxOn": f"{P}tax.RateTaxPolicy#taxOn({MONEY})",
    "RTP.bp": P + "tax.RateTaxPolicy#basisPoints()",
    "STP.applies": f"{P}tax.StandardTaxPolicy#appliesTo({S})",
    "STP.bp": P + "tax.StandardTaxPolicy#basisPoints()",
    "RDP": P + "tax.ReducedTaxPolicy",
    "RDP.applies": f"{P}tax.ReducedTaxPolicy#appliesTo({S})",
    "RDP.bp": P + "tax.ReducedTaxPolicy#basisPoints()",
    "ZTP": P + "tax.ExportTaxPolicy",
    "ZTP.applies": f"{P}tax.ExportTaxPolicy#appliesTo({S})",
    "ZTP.bp": P + "tax.ExportTaxPolicy#basisPoints()",
    "TPS.ctor": P + "tax.TaxPolicies#<init>(java.util.List)",
    "TPS.taxFor": f"{P}tax.TaxPolicies#taxFor({INVOICE})",
    "CG.charge": f"{P}payment.CardGateway#charge({S},{MONEY})",
    "CG.charge3": f"{P}payment.CardGateway#charge({S},{MONEY},{S})",
    "CG.reference": f"{P}payment.CardGateway#reference({S},{MONEY})",
    "RG.ctor": f"{P}payment.RetryingGateway#<init>({P}port.PaymentGateway)",
    "RG.charge": f"{P}payment.RetryingGateway#charge({S},{MONEY})",
    "RG.charge3": f"{P}payment.RetryingGateway#charge({S},{MONEY},{S})",
    "MT.reminder": f"{P}notify.MessageTemplates#reminder({INVOICE})",
    "MT.receipt": f"{P}notify.MessageTemplates#receipt({INVOICE},{S})",
    "MT.sign": f"{P}notify.MessageTemplates#sign({S})",
    "EN.send": f"{P}notify.EmailNotifier#send({S},{S})",
    "EN.sent": P + "notify.EmailNotifier#sent()",
    "DBS.ctor": f"{P}service.DefaultBillingService#<init>({P}port.InvoiceStore,{P}tax.TaxPolicies,"
    f"{P}port.PaymentGateway,{P}port.Notifier)",
    "DBS.find": f"{P}service.DefaultBillingService#find({S})",
    "DBS.total": f"{P}service.DefaultBillingService#total({S})",
    "DBS.pay": f"{P}service.DefaultBillingService#pay({S})",
    "DBS.totalOf": f"{P}service.DefaultBillingService#totalOf({INVOICE})",
    "DBS.settled": f"{P}service.DefaultBillingService#settled({S})",
    "RJ": P + "service.ReminderJob",
    "RJ.ctor": f"{P}service.ReminderJob#<init>({P}port.InvoiceStore,{P}port.Notifier)",
    "RJ.run": f"{P}service.ReminderJob#run({DATE})",
    "RJ.isLate": f"{P}service.ReminderJob#isLate({INVOICE},{DATE})",
    "IV.from": f"{P}web.InvoiceView#from({INVOICE})",
    "IC.show": f"{P}web.InvoiceController#show({S})",
    "IC.total": f"{P}web.InvoiceController#total({S})",
    "IC.pay": f"{P}web.InvoiceController#pay({S})",
    "IC.status": f"{P}web.InvoiceController#status({S})",
    "RC.run": P + "web.ReminderController#run()",
    "BC.gateway": P + "web.BillingConfig#paymentGateway()",
    "T.adds": P + "model.MoneyTest#addsAmounts()",
    "T.rate": P + "model.MoneyTest#appliesRate()",
    "T.tax": P + "tax.TaxPoliciesTest#picksPolicyByRegion()",
    "T.retry": P + "payment.RetryingGatewayTest#retriesOnce()",
    "T.email": P + "notify.EmailNotifierTest#signsMessages()",
    "T.charge": P + "service.DefaultBillingServiceTest#chargesTotalWithTax()",
    "T.unknown": P + "service.DefaultBillingServiceTest#unknownInvoiceIsReported()",
    "T.remind": P + "service.ReminderJobTest#remindsAfterGracePeriod()",
}

TESTS = {k for k in K if k.startswith("T.")}
ENTRYPOINTS = {"IC.show", "IC.total", "IC.pay", "IC.status", "RC.run"}

# caller -> callees, read from the base source. Dispatch edges are written supertype -> override.
EDGES = {
    "IL.total": ["M.times"],
    "INV.subtotal": ["IL.total", "M.plus"],  # both are method references
    "ST.require": ["ST.byKey", "NF.ctor"],  # the constructor call is inside a lambda
    "ST.byKey": ["IMS.byKey"],
    "ST.put": ["IMS.put"],
    "IST.unsettled": ["IMS.unsettled"],
    "IMS.put": ["INV.id"],
    "IMS.unsettled": ["INV.status", "IS.settled"],
    "TP.applies": ["STP.applies", "RDP.applies"],
    "TP.taxOn": ["RTP.taxOn"],
    "RTP.taxOn": ["M.percent", "RTP.bp"],
    "RTP.bp": ["STP.bp", "RDP.bp"],
    "TPS.taxFor": ["TP.applies", "INV.region", "TP.taxOn", "INV.subtotal"],
    "PG.charge": ["CG.charge", "RG.charge"],
    "CG.charge": ["CG.reference"],
    "RG.charge": ["PG.charge"],  # decorator: delegates through the interface it implements
    "MT.reminder": ["INV.id", "INV.dueDate"],
    "MT.receipt": ["INV.id"],
    "N.send": ["EN.send"],
    "EN.send": ["MT.sign"],
    "BS.find": ["DBS.find"],
    "BS.total": ["DBS.total"],
    "BS.pay": ["DBS.pay"],
    "DBS.find": ["ST.require"],
    "DBS.total": ["DBS.totalOf", "DBS.find"],
    "DBS.pay": [
        "DBS.find",
        "PG.charge",
        "INV.customer",
        "DBS.totalOf",
        "INV.markPaid",
        "ST.put",
        "N.send",
        "MT.receipt",
    ],
    "DBS.totalOf": ["INV.subtotal", "M.plus", "TPS.taxFor"],
    "RJ.run": ["IST.unsettled", "RJ.isLate", "N.send", "INV.customer", "MT.reminder"],
    "RJ.isLate": ["INV.dueDate"],
    "IV.from": ["INV.id", "INV.customer", "INV.status"],
    "IC.show": ["IV.from", "BS.find"],
    "IC.total": ["BS.total"],
    "IC.pay": ["BS.pay"],
    "RC.run": ["RJ.run"],
    "BC.gateway": ["RG.ctor"],
    "T.adds": ["M.of", "M.plus"],
    "T.rate": ["M.of", "M.percent"],
    "T.tax": ["TPS.ctor", "INV.ctor", "M.of", "TPS.taxFor"],
    "T.retry": ["RG.ctor", "RG.charge", "M.of"],
    "T.email": ["EN.send", "EN.sent"],
    "T.charge": ["IMS.put", "INV.ctor", "M.of", "DBS.pay", "DBS.ctor", "TPS.ctor"],
    "T.unknown": ["DBS.find", "DBS.ctor", "TPS.ctor"],
    "T.remind": ["IMS.put", "INV.ctor", "RJ.ctor", "RJ.run"],
}


def spec(description, changed, seeds=(), edges=None, status="COMPLETED", findings=()):
    return (description, list(changed), list(seeds), edges or {}, status, sorted(findings))


NO_TESTS = "NO_RELATED_TESTS_DISCOVERED"
API = "PUBLIC_API_SIGNATURE_CHANGED"

CASE_SPECS = {
    "bil-rate-hook-change": spec("Hook of a template method two levels below the interface.", ["STP.bp"]),
    "bil-reduced-region-constant": spec(
        "Private constant read by one override changes.", ["RDP"], ["RDP.applies"]
    ),
    "bil-reduced-applies-change": spec(
        "One of two strategy predicates injected as a list changes.", ["RDP.applies"]
    ),
    "bil-tax-template-change": spec("Template method in the abstract base changes.", ["RTP.taxOn"]),
    "bil-tax-selection-change": spec("Strategy selection component changes.", ["TPS.taxFor"]),
    "bil-percent-change": spec("Value-type arithmetic used only by the tax template.", ["M.percent"]),
    "bil-plus-change": spec("Value-type method used as a method reference and directly.", ["M.plus"]),
    "bil-times-change": spec("Value-type method behind a chain of model methods.", ["M.times"]),
    "bil-zero-constant-change": spec(
        "Shared constant of a record used everywhere; only its two readers are affected.",
        ["M"],
        ["INV.subtotal", "TPS.taxFor"],
    ),
    "bil-line-total-change": spec("Record method reached through a method reference.", ["IL.total"]),
    "bil-subtotal-change": spec("Model aggregation in the API module changes.", ["INV.subtotal"]),
    "bil-invoice-id-change": spec("Accessor with fan-in across all three modules.", ["INV.id"]),
    "bil-due-date-change": spec("Accessor used by the reminder flow only.", ["INV.dueDate"]),
    "bil-mark-paid-change": spec("State transition used only by payment.", ["INV.markPaid"]),
    "bil-status-settled-change": spec("Enum method called in a stream lambda.", ["IS.settled"]),
    "bil-store-lookup-change": spec(
        "Implementation of a generic interface method, called through an inherited default method.",
        ["IMS.byKey"],
    ),
    "bil-store-put-change": spec("Generic store write; also called directly by tests.", ["IMS.put"]),
    "bil-store-unsettled-change": spec("Query used only by the reminder job.", ["IMS.unsettled"]),
    "bil-require-default-change": spec("Default method of a generic interface changes.", ["ST.require"]),
    "bil-not-found-message-change": spec("Exception constructed in a lambda.", ["NF.ctor"]),
    "bil-card-reference-change": spec(
        "Private helper of a gateway that is wrapped by a decorator.", ["CG.reference"]
    ),
    "bil-retry-loop-change": spec("Decorator body changes.", ["RG.charge"]),
    "bil-retry-constructor-change": spec("Decorator constructor, called by a @Bean method.", ["RG.ctor"]),
    "bil-signature-line-change": spec("Package-private template behind the notifier.", ["MT.sign"]),
    "bil-receipt-text-change": spec("Static template used by payment.", ["MT.receipt"]),
    "bil-reminder-text-change": spec("Static template used by the reminder job.", ["MT.reminder"]),
    "bil-total-of-change": spec("Private service helper changes.", ["DBS.totalOf"]),
    "bil-service-constructor-change": spec(
        "Injected constructor changes; the test calls it in a field initialiser.", ["DBS.ctor"]
    ),
    "bil-is-late-change": spec("Private predicate of the job changes.", ["RJ.isLate"]),
    "bil-grace-constant-change": spec("Constant read by a private predicate.", ["RJ"], ["RJ.isLate"]),
    "bil-view-mapping-change": spec(
        "Response mapping; no test reaches it.", ["IV.from"], findings=[NO_TESTS]
    ),
    "bil-config-wiring-change": spec("@Bean method changes its wiring.", ["BC.gateway"], findings=[NO_TESTS]),
    "bil-controller-change": spec("Endpoint body; no test reaches it.", ["IC.total"], findings=[NO_TESTS]),
    "bil-new-endpoint": spec(
        "New GET endpoint on top of the service.",
        ["IC.status"],
        edges={"IC.status": ["BS.find", "INV.status"]},
        findings=["ENTRYPOINT_IMPACTED"],
    ),
    "bil-service-method-added": spec(
        "New abstract method on the service interface plus its implementation.",
        ["BS.settled", "DBS.settled"],
        edges={"BS.settled": ["DBS.settled"], "DBS.settled": ["DBS.find", "IS.settled"]},
        findings=["INTERFACE_METHOD_ADDED"],
    ),
    "bil-new-policy-added": spec(
        "New strategy implementation picked up by injection; callers of the interface may now reach it.",
        ["ZTP", "ZTP.applies", "ZTP.bp"],
        edges={"TP.applies": ["ZTP.applies"], "RTP.bp": ["ZTP.bp"]},
    ),
    "bil-charge-signature-change": spec(
        "Interface method gains a parameter; both implementations, the caller and a test are updated.",
        [
            "PG.charge",
            "PG.charge3",
            "CG.charge",
            "CG.charge3",
            "RG.charge",
            "RG.charge3",
            "DBS.pay",
            "T.retry",
        ],
        edges={
            "DBS.pay": ["PG.charge3"],
            "PG.charge3": ["CG.charge3", "RG.charge3"],
            "RG.charge3": ["PG.charge3"],
            "CG.charge3": ["CG.reference"],
            "T.retry": ["RG.charge3"],
        },
        findings=[API],
    ),
    "bil-sent-accessor-change": spec("Accessor used only by a test.", ["EN.sent"]),
    "bil-formatting-only": spec("Comment and whitespace only.", []),
    "bil-pom-only-change": spec("Only a module pom changes; no Java symbol does.", []),
    "bil-test-only-change": spec("Only a test changes.", ["T.tax"]),
    "bil-parse-error": spec(
        "A strategy no longer parses; PARTIAL without false deletions.",
        [],
        status="PARTIAL",
        findings=["UNPARSED_FILES"],
    ),
}

if __name__ == "__main__":
    write_cases(Model("repos/billing-service/base", "holdout-2", K, TESTS, ENTRYPOINTS, EDGES), CASE_SPECS)
