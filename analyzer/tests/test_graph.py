from app.graph.diff import diff_artifacts, loose_key
from app.graph.impact import build_graph, reverse_impact
from factories import TEST_FILE, art, call, h, sym

A, B, C, D = "p.A#a()", "p.B#b()", "p.C#c()", "p.D#d()"
IFACE, IMPL = "p.Svc#run()", "p.SvcImpl#run()"
T = "p.ATest#t()"


def test_diff_detects_modify_add_delete_and_ignores_identical_hashes():
    base = art([sym(A), sym(B), sym(C)])
    head = art([sym(A, body="v2"), sym(B), sym(D)])
    changes = {c.key: c.change_type for c in diff_artifacts(base, head).changes}
    assert changes == {A: "MODIFY", C: "DELETE", D: "ADD"}


def test_unparsed_files_are_excluded_not_reported_as_deletions():
    base = art([sym(A, file="src/main/java/p/X.java"), sym(B)])
    head = art([sym(B)], failed=["src/main/java/p/X.java"])
    diff = diff_artifacts(base, head)
    assert diff.changes == []
    assert diff.unparsed_files == ["src/main/java/p/X.java"]


def test_unresolved_rekeying_is_reconciled_but_real_signature_changes_are_not():
    resolved = "p.S#<init>(p.repo.Repo)"
    spelled = "p.S#<init>(Repo)"
    assert loose_key(resolved) == loose_key(spelled)
    base = art([sym(resolved)])
    head = art([sym(spelled, resolved=False)])
    assert diff_artifacts(base, head).changes == []
    changed = diff_artifacts(base, art([sym("p.S#<init>(p.repo.Other)")])).changes
    assert {c.change_type for c in changed} == {"ADD", "DELETE"}


def test_test_sources_are_flagged():
    diff = diff_artifacts(
        art([sym(T, file=TEST_FILE, test=True)]), art([sym(T, file=TEST_FILE, test=True, body="v2")])
    )
    assert diff.changes[0].test_source and diff.production_changes() == []


def chain():
    # D -> C -> B -> A (caller -> callee); test T -> B
    symbols = [sym(A), sym(B), sym(C), sym(D), sym(T, file=TEST_FILE, test=True)]
    calls = [call(B, A), call(C, B), call(D, C), call(T, B)]
    return art(symbols, calls)


def test_reverse_bfs_respects_depth_and_separates_tests():
    head = chain()
    graph = build_graph(head, head, set())
    impact = reverse_impact(graph, [A], max_depth=2)
    assert set(impact.impacted) == {B, C}
    assert set(impact.tests) == {T}
    assert impact.impacted[C].depth == 2
    assert impact.path_to(C) == [A, B, C]
    assert set(reverse_impact(graph, [A], max_depth=3).impacted) == {B, C, D}


def test_cycles_terminate_and_node_cap_truncates():
    head = art([sym(A), sym(B), sym(C)], [call(A, B), call(B, A), call(C, A)])
    graph = build_graph(head, head, set())
    impact = reverse_impact(graph, [A], max_depth=10)
    assert set(impact.impacted) == {B, C}
    capped = reverse_impact(graph, [A], max_depth=10, max_nodes=2)
    assert capped.truncated


def test_overrides_make_interface_callers_possible_impact():
    caller = "p.Ctl#go()"
    head = art([sym(IFACE), sym(IMPL, overrides=[IFACE]), sym(caller)], [call(caller, IFACE)])
    impact = reverse_impact(build_graph(head, head, set()), [IMPL])
    assert impact.impacted[caller].resolution == "POSSIBLE"
    assert impact.impacted[IFACE].edge.via == "override"


def _layered():
    """RepoImpl -> Repo (dispatch) <- SvcImpl -> Svc (dispatch) <- Ctl, then two more plain callers."""
    repo, repo_impl = "p.Repo#find()", "p.RepoImpl#find()"
    ctl, job, main = "p.Ctl#get()", "p.Job#run()", "p.Main#go()"
    symbols = [sym(repo), sym(repo_impl, overrides=[repo]), sym(IFACE), sym(IMPL, overrides=[IFACE])]
    symbols += [sym(ctl), sym(job), sym(main)]
    return art(symbols, [call(IMPL, repo), call(ctl, IFACE), call(job, ctl), call(main, job)])


def test_dispatch_steps_do_not_consume_the_depth_budget():
    head = _layered()
    impact = reverse_impact(build_graph(head, head, set()), ["p.RepoImpl#find()"], max_depth=3)
    # Calls: SvcImpl->Repo (1), Ctl->Svc (2), Job->Ctl (3); Main->Job would be the fourth.
    assert set(impact.impacted) == {"p.Repo#find()", IMPL, IFACE, "p.Ctl#get()", "p.Job#run()"}
    assert impact.impacted["p.Job#run()"].calls == 3
    assert impact.impacted["p.Job#run()"].depth == 5  # path length, used to lay the graph out
    assert impact.path_to("p.Ctl#get()") == ["p.RepoImpl#find()", "p.Repo#find()", IMPL, IFACE, "p.Ctl#get()"]


def test_cheapest_path_wins_even_when_a_direct_call_is_found_first():
    # IFACE calls IMPL directly (1 call) and is also its supertype method (0 calls).
    other, caller = "p.Aaa#x()", "p.Ctl#go()"
    head = art(
        [sym(IFACE), sym(IMPL, overrides=[other]), sym(other, overrides=[IFACE]), sym(caller)],
        [call(IFACE, IMPL), call(caller, IFACE)],
    )
    impact = reverse_impact(build_graph(head, head, set()), [IMPL], max_depth=1)
    assert impact.impacted[IFACE].calls == 0
    assert caller in impact.impacted


def test_dispatch_cycles_terminate():
    # A decorator implements the interface and delegates to it.
    deco = "p.Deco#run()"
    head = art([sym(IFACE), sym(IMPL, overrides=[IFACE]), sym(deco, overrides=[IFACE])], [call(deco, IFACE)])
    assert set(reverse_impact(build_graph(head, head, set()), [IMPL]).impacted) == {IFACE, deco}


def test_unresolved_calls_become_possible_edges_only_when_unambiguous():
    target = "p.Repo#save(p.Order)"
    head = art([sym(A), sym(target)], [call(A, name="save", args=1), call(A, name="put", args=2)])
    graph = build_graph(head, head, set())
    assert graph.reverse[target][0].resolution == "POSSIBLE"
    assert graph.unmatched_references == 1
    many = [sym(f"p.R{i}#save(x)") for i in range(5)]
    crowded = art([sym(A), *many], [call(A, name="save", args=1)])
    assert build_graph(crowded, crowded, set()).ambiguous_references == 1


def test_deleted_symbols_keep_their_base_callers():
    base = art([sym(A), sym(B)], [call(B, A)])
    head = art([sym(B, body="v2")])
    graph = build_graph(head, base, {A})
    assert set(reverse_impact(graph, [A]).impacted) == {B}


def test_type_level_edges_are_depends_on():
    head = art([sym("p.Order", kind="CLASS"), sym(A)], [call(A, "p.Order", reason="TYPE_LEVEL")])
    edge = build_graph(head, head, set()).reverse["p.Order"][0]
    assert (edge.edge_type, edge.via) == ("DEPENDS_ON", "type-level")


def _cls(fields: dict[str, str], body="v1"):
    symbol = sym("p.Job", kind="CLASS", body=body)
    symbol["fields"] = [{"name": n, "hash": h(v)} for n, v in sorted(fields.items())]
    return symbol


def test_changed_fields_are_reported_per_class():
    base = art([_cls({"TARGET": "50", "stock": "repo"})])
    head = art([_cls({"TARGET": "80", "stock": "repo", "extra": "x"}, body="v2")])
    assert diff_artifacts(base, head).changed_fields == {"p.Job": {"TARGET", "extra"}}


def test_field_edges_are_followed_only_for_changed_fields():
    run, ctor = "p.Job#run()", "p.Job#<init>()"
    head = art(
        [_cls({"TARGET": "80", "stock": "repo"}), sym(run), sym(ctor, kind="CONSTRUCTOR")],
        [
            call(run, "p.Job", name="TARGET", reason="FIELD_ACCESS"),
            call(run, "p.Job", name="stock", reason="FIELD_ACCESS"),
            call(ctor, "p.Job", name="stock", reason="FIELD_ACCESS"),
        ],
    )
    graph = build_graph(head, head, set())
    assert {(e.via, e.detail) for e in graph.reverse["p.Job"]} == {("field", "TARGET"), ("field", "stock")}
    assert set(reverse_impact(graph, ["p.Job"], changed_fields={"p.Job": {"TARGET"}}).impacted) == {run}
    assert set(reverse_impact(graph, ["p.Job"], changed_fields={"p.Job": {"stock"}}).impacted) == {run, ctor}
    # A class change that touches no field (e.g. a new interface) does not follow field edges at all.
    assert reverse_impact(graph, ["p.Job"]).impacted == {}


def test_field_only_class_changes_do_not_follow_type_level_edges():
    """Money.ZERO changed: code that merely constructs Money is not affected, readers of ZERO are."""
    reader, maker = "p.Tax#none()", "p.Money#of(long)"
    head = art(
        [sym("p.Money", kind="CLASS"), sym(reader), sym(maker)],
        [
            call(reader, "p.Money", name="ZERO", reason="FIELD_ACCESS"),
            call(maker, "p.Money", name="new Money", reason="TYPE_LEVEL"),
        ],
    )
    graph = build_graph(head, head, set())
    changed = {"p.Money": {"ZERO"}}
    only_fields = reverse_impact(graph, ["p.Money"], changed_fields=changed, field_only={"p.Money"})
    assert set(only_fields.impacted) == {reader}
    assert set(reverse_impact(graph, ["p.Money"], changed_fields=changed).impacted) == {reader, maker}


def test_diff_tells_field_only_changes_from_shape_changes():
    def cls(field_value, shape, body):
        return {**_cls({"TARGET": field_value}, body=body), "shapeHash": h(shape)}

    base = art([cls("50", "class Job", "v1")])
    assert diff_artifacts(base, art([cls("80", "class Job", "v2")])).field_only == {"p.Job"}
    assert diff_artifacts(base, art([cls("80", "class Job extends X", "v2")])).field_only == set()
    # An artifact without the hash cannot prove it, so the wider traversal is kept.
    assert diff_artifacts(art([_cls({"T": "1"})]), art([_cls({"T": "2"}, body="v2")])).field_only == set()


def test_field_initialisers_and_lifecycle_methods_belong_to_each_test():
    owner, ctor, setup, helper = "p.ATest", "p.Svc#<init>()", "p.ATest#init()", "p.ATest#helper()"
    setup_symbol = {**sym(setup, file=TEST_FILE), "annotations": ["BeforeEach"]}
    head = art(
        [
            sym(owner, kind="CLASS", file=TEST_FILE),
            sym(T, file=TEST_FILE, test=True),
            setup_symbol,
            sym(helper, file=TEST_FILE),
            sym(ctor, kind="CONSTRUCTOR"),
            sym(A),
        ],
        [call(owner, ctor), call(setup, A)],
    )
    graph = build_graph(head, head, set())
    assert set(reverse_impact(graph, [ctor]).tests) == {T}
    assert set(reverse_impact(graph, [A]).tests) == {T}


def test_production_field_initialisers_belong_to_explicit_constructors():
    owner, owner_ctor, user = "p.Job", "p.Job#<init>()", "p.Main#go()"
    head = art(
        [sym(owner, kind="CLASS"), sym(owner_ctor, kind="CONSTRUCTOR"), sym(A), sym(user)],
        [call(owner, A), call(user, owner_ctor)],
    )
    assert user in reverse_impact(build_graph(head, head, set()), [A]).impacted
