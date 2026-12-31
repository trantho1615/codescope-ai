"""Ground truth for the inventory-service cases, derived from a hand-written dependency model.

The model below was written by reading the fixture source, not from indexer or analyzer output. Labels are the
true static dependencies with no depth bound: calls, constructor calls, method references and calls inside
lambdas, dynamic dispatch (supertype method -> override), and the field reads listed per case. The analyzer's
depth limit and indexer gaps are therefore measured, not hidden.

Run it after editing the model or a case: python benchmark/labeling/inventory_labels.py
"""

import json
from pathlib import Path

CASES = Path(__file__).resolve().parents[1] / "cases"
BASE = "repos/inventory-service/base"
P = "com.acme.inventory."

# Short aliases -> symbol keys.
K = {
    "SC.available": P + "api.StockController#available(java.lang.String)",
    "SC.reserve": P
    + "api.StockController#reserve(java.lang.String,"
    + P
    + "api.StockController.ReserveRequest)",
    "SC.release": P + "api.StockController#release(java.lang.String)",
    "SC.inStock": P + "api.StockController#inStock(java.lang.String)",
    "AC.restock": P + "api.AdminController#restock()",
    "IS.available": P + "service.InventoryService#available(java.lang.String)",
    "IS.reserve": P + "service.InventoryService#reserve(java.lang.String,int,boolean)",
    "IS.reserve4": P + "service.InventoryService#reserve(java.lang.String,int,boolean,java.lang.String)",
    "IS.release": P + "service.InventoryService#release(java.lang.String)",
    "DIS.ctor": P
    + "service.DefaultInventoryService#<init>("
    + P
    + "repo.StockRepository,"
    + P
    + "policy.ReservationPolicy,"
    + P
    + "policy.ReservationPolicy,"
    + P
    + "events.EventPublisher)",
    "DIS.available": P + "service.DefaultInventoryService#available(java.lang.String)",
    "DIS.reserve": P + "service.DefaultInventoryService#reserve(java.lang.String,int,boolean)",
    "DIS.reserve4": P
    + "service.DefaultInventoryService#reserve(java.lang.String,int,boolean,java.lang.String)",
    "DIS.release": P + "service.DefaultInventoryService#release(java.lang.String)",
    "RP.grant": P + "policy.ReservationPolicy#grant(" + P + "domain.StockItem,int)",
    "RP.limit": P + "policy.ReservationPolicy#limit(" + P + "domain.StockItem)",
    "SP.limit": P + "policy.StandardPolicy#limit(" + P + "domain.StockItem)",
    "PP.limit": P + "policy.PriorityPolicy#limit(" + P + "domain.StockItem)",
    "SI": P + "domain.StockItem",
    "SI.ctor": P + "domain.StockItem#<init>(java.lang.String,int,int)",
    "SI.sku": P + "domain.StockItem#sku()",
    "SI.onHand": P + "domain.StockItem#onHand()",
    "SI.safetyStock": P + "domain.StockItem#safetyStock()",
    "SI.take": P + "domain.StockItem#take(int)",
    "SI.take2": P + "domain.StockItem#take(int,java.lang.String)",
    "SI.add": P + "domain.StockItem#add(int)",
    "R": P + "domain.Reservation",
    "RS": P + "domain.ReservationStatus",
    "RS.of": P + "domain.ReservationStatus#of(int,int)",
    "SR.find": P + "repo.StockRepository#find(java.lang.String)",
    "SR.save": P + "repo.StockRepository#save(" + P + "domain.StockItem)",
    "SR.all": P + "repo.StockRepository#all()",
    "SR.delete": P + "repo.StockRepository#delete(java.lang.String)",
    "SR.exists": P + "repo.StockRepository#exists(java.lang.String)",
    "ISR.find": P + "repo.InMemoryStockRepository#find(java.lang.String)",
    "ISR.save": P + "repo.InMemoryStockRepository#save(" + P + "domain.StockItem)",
    "ISR.all": P + "repo.InMemoryStockRepository#all()",
    "ISR.delete": P + "repo.InMemoryStockRepository#delete(java.lang.String)",
    "EP.publish": P + "events.EventPublisher#publish(java.lang.String,java.lang.String)",
    "LP.publish": P + "events.LoggingPublisher#publish(java.lang.String,java.lang.String)",
    "LP.format": P + "events.LoggingPublisher#format(java.lang.String,java.lang.String)",
    "LP.entries": P + "events.LoggingPublisher#entries()",
    "LP.events": P + "events.LoggingPublisher#events()",
    "Q.rnn": P + "util.Quantities#requireNonNegative(int)",
    "Q.clamp": P + "util.Quantities#clamp(int,int,int)",
    "PCT": P + "util.Percentages",
    "PCT.ctor": P + "util.Percentages#<init>()",
    "PCT.of": P + "util.Percentages#of(int,int)",
    "RJ": P + "job.RestockJob",
    "RJ.run": P + "job.RestockJob#run()",
    "USE.ctor": P + "exception.UnknownSkuException#<init>(java.lang.String)",
    "REP": P + "report.StockReport",
    "REP.summary": P + "report.StockReport#summary(java.util.List)",
    "T.reserve": P + "service.DefaultInventoryServiceTest#reservesWithinLimit()",
    "T.unknown": P + "service.DefaultInventoryServiceTest#unknownSkuHasNoStock()",
    "T.policy": P + "policy.StandardPolicyTest#keepsSafetyStock()",
    "T.quantities": P + "util.QuantitiesTest#rejectsNegative()",
    "T.restock": P + "job.RestockJobTest#topsUpLowItems()",
    "T.publisher": P + "events.LoggingPublisherTest#formatsEvents()",
    "T.stockitem": P + "domain.StockItemTest#takeReducesOnHand()",
    "TC.stockitem": P + "domain.StockItemTest",
}

TESTS = {"T.reserve", "T.unknown", "T.policy", "T.quantities", "T.restock", "T.publisher", "T.stockitem"}
ENTRYPOINTS = {"SC.available", "SC.reserve", "SC.release", "SC.inStock", "AC.restock"}

# caller -> callees, read from the base source. Dispatch edges are written supertype -> override.
EDGES = {
    "SC.available": ["IS.available"],
    "SC.reserve": ["IS.reserve"],
    "SC.release": ["IS.release"],
    "AC.restock": ["RJ.run"],
    "IS.available": ["DIS.available"],
    "IS.reserve": ["DIS.reserve"],
    "IS.release": ["DIS.release"],
    "DIS.available": ["SR.find", "SI.onHand"],  # method reference StockItem::onHand
    "DIS.reserve": [
        "SR.find",
        "USE.ctor",
        "RP.grant",
        "Q.rnn",
        "SI.take",
        "SR.save",
        "R",
        "RS.of",
        "EP.publish",
    ],
    "DIS.release": ["EP.publish"],
    "RP.grant": ["RP.limit", "SI.onHand"],
    "RP.limit": ["SP.limit", "PP.limit"],
    "SP.limit": ["SI.onHand", "SI.safetyStock"],
    "PP.limit": ["SI.onHand"],
    "SI.add": ["Q.rnn"],
    "SR.find": ["ISR.find"],
    "SR.save": ["ISR.save"],
    "SR.all": ["ISR.all"],
    "ISR.save": ["SI.sku"],
    "EP.publish": ["LP.publish"],
    "LP.publish": ["LP.format"],
    "RJ.run": ["SR.all", "SI.onHand", "SI.add", "SR.save"],
    "T.reserve": ["ISR.save", "SI.ctor", "DIS.ctor", "DIS.reserve", "R"],
    "T.unknown": ["DIS.ctor", "DIS.available"],
    "T.policy": ["RP.grant", "SI.ctor"],
    "T.quantities": ["Q.rnn"],
    "T.restock": ["ISR.save", "SI.ctor", "RJ.run"],
    "T.publisher": ["LP.publish", "LP.entries"],
}

# id -> (description, changed aliases, extra truth seeds such as field readers,
#        extra head edges, status, required findings)
CASE_SPECS = {
    "inv-standard-limit-change": (
        "Subclass hook of a template method changes; reached through dynamic dispatch.",
        ["SP.limit"],
        [],
        {},
        "COMPLETED",
        [],
    ),
    "inv-priority-limit-change": (
        "Second override of the same hook changes; no test uses the priority policy "
        "directly, but the service test reaches it statically.",
        ["PP.limit"],
        [],
        {},
        "COMPLETED",
        [],
    ),
    "inv-grant-template-change": (
        "Template method in the abstract base changes.",
        ["RP.grant"],
        [],
        {},
        "COMPLETED",
        [],
    ),
    "inv-quantities-change": (
        "Static utility used by the service and the domain changes.",
        ["Q.rnn"],
        [],
        {},
        "COMPLETED",
        [],
    ),
    "inv-quantities-unused-method": ("New static method nobody calls.", ["Q.clamp"], [], {}, "COMPLETED", []),
    "inv-onhand-accessor-change": (
        "Accessor with wide fan-in (method reference, template method, overrides, job).",
        ["SI.onHand"],
        [],
        {},
        "COMPLETED",
        ["WIDE_IMPACT"],
    ),
    "inv-take-change": ("Domain mutator changes.", ["SI.take"], [], {}, "COMPLETED", []),
    "inv-add-change": (
        "Domain mutator used only by the restock job changes.",
        ["SI.add"],
        [],
        {},
        "COMPLETED",
        [],
    ),
    "inv-sku-accessor-change": (
        "Accessor used as the repository key changes.",
        ["SI.sku"],
        [],
        {},
        "COMPLETED",
        [],
    ),
    "inv-stockitem-field-added": (
        "New unused field: the class shape changes, behaviour does not.",
        ["SI"],
        [],
        {},
        "COMPLETED",
        [],
    ),
    "inv-restock-target-constant": (
        "Constant read by RestockJob#run changes; field reads are not call edges.",
        ["RJ"],
        ["RJ.run"],
        {},
        "COMPLETED",
        [],
    ),
    "inv-find-impl-change": (
        "Repository implementation behind an interface changes.",
        ["ISR.find"],
        [],
        {},
        "COMPLETED",
        [],
    ),
    "inv-save-impl-change": (
        "Repository save implementation changes; tests call it directly and indirectly.",
        ["ISR.save"],
        [],
        {},
        "COMPLETED",
        [],
    ),
    "inv-all-impl-change": (
        "Repository listing used only by the restock job changes.",
        ["ISR.all"],
        [],
        {},
        "COMPLETED",
        [],
    ),
    "inv-private-format-change": (
        "Private static helper behind an event publisher changes.",
        ["LP.format"],
        [],
        {},
        "COMPLETED",
        [],
    ),
    "inv-publish-impl-change": ("Publisher implementation changes.", ["LP.publish"], [], {}, "COMPLETED", []),
    "inv-entries-accessor-change": (
        "Method used only by a test changes.",
        ["LP.entries"],
        [],
        {},
        "COMPLETED",
        [],
    ),
    "inv-status-of-change": ("Static factory on an enum is rewritten.", ["RS.of"], [], {}, "COMPLETED", []),
    "inv-enum-constant-added": (
        "Enum constant added; nothing switches over the enum.",
        ["RS"],
        [],
        {},
        "COMPLETED",
        [],
    ),
    "inv-record-component-added": (
        "Record component added and the only constructor call updated.",
        ["R", "DIS.reserve"],
        [],
        {},
        "COMPLETED",
        [],
    ),
    "inv-controller-get-change": (
        "GET endpoint body changes; no test reaches the controller.",
        ["SC.available"],
        [],
        {},
        "COMPLETED",
        ["NO_RELATED_TESTS_DISCOVERED"],
    ),
    "inv-controller-new-endpoint": (
        "New GET endpoint.",
        ["SC.inStock"],
        [],
        {"SC.inStock": ["IS.available"]},
        "COMPLETED",
        ["ENTRYPOINT_IMPACTED"],
    ),
    "inv-release-change": (
        "Release path changes; no test reaches it.",
        ["DIS.release"],
        [],
        {},
        "COMPLETED",
        ["NO_RELATED_TESTS_DISCOVERED"],
    ),
    "inv-reserve-signature-change": (
        "Interface method gains a parameter; implementation, controller and test updated.",
        ["IS.reserve", "IS.reserve4", "DIS.reserve", "DIS.reserve4", "SC.reserve", "T.reserve"],
        [],
        {"SC.reserve": ["IS.reserve4"], "IS.reserve4": ["DIS.reserve4"], "T.reserve": ["DIS.reserve4"]},
        "COMPLETED",
        ["NO_RELATED_TESTS_DISCOVERED", "PUBLIC_API_SIGNATURE_CHANGED"],
    ),
    "inv-interface-method-added": (
        "Abstract method added to a public interface plus its implementation.",
        ["SR.delete", "ISR.delete"],
        [],
        {"SR.delete": ["ISR.delete"]},
        "COMPLETED",
        ["INTERFACE_METHOD_ADDED"],
    ),
    "inv-default-method-added": (
        "Default method added to an interface; implementors are not broken.",
        ["SR.exists"],
        [],
        {"SR.exists": ["SR.find"]},
        "COMPLETED",
        [],
    ),
    "inv-new-unused-class": (
        "New utility class nobody uses.",
        ["PCT", "PCT.ctor", "PCT.of"],
        [],
        {},
        "COMPLETED",
        [],
    ),
    "inv-unused-file-deleted": (
        "Unused public class deleted.",
        ["REP", "REP.summary"],
        [],
        {},
        "COMPLETED",
        ["PUBLIC_API_SIGNATURE_CHANGED"],
    ),
    "inv-method-removed-test-updated": (
        "Public method removed; its only caller (a test) updated.",
        ["LP.entries", "T.publisher"],
        [],
        {},
        "COMPLETED",
        ["PUBLIC_API_SIGNATURE_CHANGED"],
    ),
    "inv-method-renamed": (
        "Public method renamed; its test updated.",
        ["LP.entries", "LP.events", "T.publisher"],
        [],
        {"T.publisher": ["LP.events"]},
        "COMPLETED",
        ["PUBLIC_API_SIGNATURE_CHANGED"],
    ),
    "inv-service-constructor-change": (
        "Service constructor adds a null check; only tests construct it.",
        ["DIS.ctor"],
        [],
        {},
        "COMPLETED",
        [],
    ),
    "inv-stockitem-constructor-change": (
        "Domain constructor validates input; constructed only in tests.",
        ["SI.ctor"],
        [],
        {"SI.ctor": ["Q.rnn"]},
        "COMPLETED",
        [],
    ),
    "inv-exception-message-change": (
        "Exception constructor called from a lambda changes.",
        ["USE.ctor"],
        [],
        {},
        "COMPLETED",
        [],
    ),
    "inv-formatting-only": ("Whitespace and a comment only.", [], [], {}, "COMPLETED", []),
    "inv-test-only-change": ("Only a test changes.", ["T.policy"], [], {}, "COMPLETED", []),
    "inv-new-test-added": (
        "New test class for existing code.",
        ["T.stockitem", "TC.stockitem"],  # label corrected after the first run: new classes count as changed
        [],
        {"T.stockitem": ["SI.ctor", "SI.take", "SI.onHand"]},
        "COMPLETED",
        [],
    ),
    "inv-parse-error": (
        "A subclass no longer parses; the result must be PARTIAL without false deletions.",
        [],
        [],
        {},
        "PARTIAL",
        ["UNPARSED_FILES"],
    ),
    "inv-parse-error-with-change": (
        "One file fails to parse while a real change happens elsewhere.",
        ["Q.rnn"],
        [],
        {},
        "PARTIAL",
        ["UNPARSED_FILES"],
    ),
    "inv-admin-endpoint-change": (
        "POST endpoint body changes; no test covers it.",
        ["AC.restock"],
        [],
        {},
        "COMPLETED",
        ["NO_RELATED_TESTS_DISCOVERED"],
    ),
    "inv-restock-run-change": ("Job logic changes.", ["RJ.run"], [], {}, "COMPLETED", []),
    "inv-overload-added": (
        "New overload delegating to the existing method; the original must not be marked.",
        ["SI.take2"],
        [],
        {"SI.take2": ["SI.take"]},
        "COMPLETED",
        [],
    ),
    "inv-lambda-body-change": (
        "Method reference replaced by a lambda in a service method.",
        ["DIS.available"],
        [],
        {},
        "COMPLETED",
        [],
    ),
    "inv-two-unrelated-changes": (
        "Two unrelated changes in one pull request.",
        ["Q.rnn", "LP.format"],
        [],
        {},
        "COMPLETED",
        [],
    ),
    "inv-safety-accessor-change": (
        "Accessor used only by one override changes.",
        ["SI.safetyStock"],
        [],
        {},
        "COMPLETED",
        [],
    ),
}

DELETED = {"inv-unused-file-deleted": ["src/main/java/com/acme/inventory/report/StockReport.java"]}


def label(changed: list[str], extra_seeds: list[str], extra_edges: dict) -> dict:
    edges = {caller: list(callees) for caller, callees in EDGES.items()}
    for caller, callees in extra_edges.items():
        edges.setdefault(caller, []).extend(callees)
    callers: dict[str, set[str]] = {}
    for caller, callees in edges.items():
        for callee in callees:
            callers.setdefault(callee, set()).add(caller)
    reached, stack = set(), list(changed) + list(extra_seeds)
    while stack:
        current = stack.pop()
        for caller in callers.get(current, ()):
            if caller not in reached:
                reached.add(caller)
                stack.append(caller)
    seeds = set(changed)
    impacted = {s for s in reached | set(extra_seeds) if s not in seeds and s not in TESTS}
    tests = {s for s in reached | seeds if s in TESTS}
    entry = {s for s in impacted | seeds if s in ENTRYPOINTS}
    return {
        "changed": sorted(K[s] for s in changed),
        "impacted": sorted(K[s] for s in impacted),
        "entrypoints": sorted(K[s] for s in entry),
        "tests": sorted(K[s] for s in tests),
    }


def main() -> None:
    for case_id, (description, changed, extra_seeds, extra_edges, status, findings) in CASE_SPECS.items():
        case = {
            "id": case_id,
            "description": description,
            "base": BASE,
            "split": "holdout",
            "deleted": DELETED.get(case_id, []),
            "expected": {**label(changed, extra_seeds, extra_edges), "status": status, "findings": findings},
        }
        path = CASES / case_id / "case.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(case, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {len(CASE_SPECS)} cases")


if __name__ == "__main__":
    main()
