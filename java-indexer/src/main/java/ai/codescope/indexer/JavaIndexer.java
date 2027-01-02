package ai.codescope.indexer;

import com.github.javaparser.JavaParser;
import com.github.javaparser.ParseResult;
import com.github.javaparser.ParserConfiguration;
import com.github.javaparser.ast.AccessSpecifier;
import com.github.javaparser.ast.CompilationUnit;
import com.github.javaparser.ast.Node;
import com.github.javaparser.ast.body.AnnotationMemberDeclaration;
import com.github.javaparser.ast.body.BodyDeclaration;
import com.github.javaparser.ast.body.CallableDeclaration;
import com.github.javaparser.ast.body.ClassOrInterfaceDeclaration;
import com.github.javaparser.ast.body.CompactConstructorDeclaration;
import com.github.javaparser.ast.body.ConstructorDeclaration;
import com.github.javaparser.ast.body.EnumDeclaration;
import com.github.javaparser.ast.body.FieldDeclaration;
import com.github.javaparser.ast.body.InitializerDeclaration;
import com.github.javaparser.ast.body.MethodDeclaration;
import com.github.javaparser.ast.body.Parameter;
import com.github.javaparser.ast.body.RecordDeclaration;
import com.github.javaparser.ast.body.TypeDeclaration;
import com.github.javaparser.ast.body.VariableDeclarator;
import com.github.javaparser.ast.expr.AnnotationExpr;
import com.github.javaparser.ast.expr.FieldAccessExpr;
import com.github.javaparser.ast.expr.MethodCallExpr;
import com.github.javaparser.ast.expr.MethodReferenceExpr;
import com.github.javaparser.ast.expr.NameExpr;
import com.github.javaparser.ast.expr.ObjectCreationExpr;
import com.github.javaparser.ast.nodeTypes.NodeWithImplements;
import com.github.javaparser.ast.nodeTypes.NodeWithTypeParameters;
import com.github.javaparser.ast.stmt.ExplicitConstructorInvocationStmt;
import com.github.javaparser.ast.type.ClassOrInterfaceType;
import com.github.javaparser.ast.type.TypeParameter;
import com.github.javaparser.printer.DefaultPrettyPrinter;
import com.github.javaparser.printer.configuration.DefaultConfigurationOption;
import com.github.javaparser.printer.configuration.DefaultPrinterConfiguration;
import com.github.javaparser.printer.configuration.DefaultPrinterConfiguration.ConfigOption;
import com.github.javaparser.resolution.declarations.ResolvedDeclaration;
import com.github.javaparser.resolution.declarations.ResolvedMethodLikeDeclaration;
import com.github.javaparser.resolution.declarations.ResolvedValueDeclaration;
import com.github.javaparser.symbolsolver.JavaSymbolSolver;
import com.github.javaparser.symbolsolver.javaparsermodel.JavaParserFacade;
import com.github.javaparser.symbolsolver.resolution.typesolvers.CombinedTypeSolver;
import com.github.javaparser.symbolsolver.resolution.typesolvers.JavaParserTypeSolver;
import com.github.javaparser.symbolsolver.resolution.typesolvers.ReflectionTypeSolver;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.HashSet;
import java.util.IdentityHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.function.Supplier;

/**
 * Parses a snapshot with JavaParser + Symbol Solver and emits symbols and call references.
 * Resolution is best-effort: reflection, dynamic dispatch, proxies and DI are not fully resolved.
 */
public final class JavaIndexer {
    public static final String VERSION = "0.5.0";
    static final int MAX_UNRESOLVED_CALLS = 100_000;
    private static final ParserConfiguration.LanguageLevel LEVEL = ParserConfiguration.LanguageLevel.JAVA_25;
    private static final Set<String> TEST_ANNOTATIONS = Set.of("Test", "ParameterizedTest", "RepeatedTest",
            "TestFactory", "TestTemplate");

    private final DefaultPrettyPrinter printer = new DefaultPrettyPrinter(new DefaultPrinterConfiguration()
            .removeOption(new DefaultConfigurationOption(ConfigOption.PRINT_COMMENTS))
            .removeOption(new DefaultConfigurationOption(ConfigOption.PRINT_JAVADOC)));

    private record Parsed(SourceScanner.SourceFile file, CompilationUnit unit) {}

    public IndexArtifact index(Path root, SourceScanner.Limits limits) throws IOException {
        long started = System.nanoTime();
        SourceScanner.ScanResult scan = SourceScanner.scan(root, limits);
        CombinedTypeSolver solver = new CombinedTypeSolver(new ReflectionTypeSolver(true));
        for (Path sourceRoot : scan.sourceRoots()) {
            solver.add(new JavaParserTypeSolver(sourceRoot, new ParserConfiguration().setLanguageLevel(LEVEL)));
        }
        JavaParser parser = new JavaParser(new ParserConfiguration().setLanguageLevel(LEVEL)
                .setSymbolResolver(new JavaSymbolSolver(solver)));
        List<String> warnings = new ArrayList<>(scan.warnings());
        try {
            List<IndexArtifact.FileEntry> files = new ArrayList<>();
            List<Parsed> parsed = parseAll(parser, scan, limits, files);
            State state = new State();
            for (Parsed p : parsed) collectSymbols(p, state);
            linkOverrides(state);
            for (SymbolDraft s : state.symbols.values()) {
                if (s.kind().equals("METHOD")) {
                    state.methodKeys.computeIfAbsent(s.owner() + '#' + s.name(), k -> new ArrayList<>()).add(s.key());
                }
            }
            for (Parsed p : parsed) collectCalls(p.unit(), state);
            if (state.unresolvedDropped > 0) warnings.add("UNRESOLVED_CALL_LIMIT_REACHED");
            List<IndexArtifact.Symbol> symbols = state.symbols.values().stream()
                    .map(s -> s.withOverrides(state.overrides.getOrDefault(s.key(), List.of())))
                    .sorted(Comparator.comparing(IndexArtifact.Symbol::key)).toList();
            List<IndexArtifact.Call> calls = finalizeCalls(state);
            int failed = (int) files.stream().filter(f -> !f.status().equals("PARSED")).count();
            int resolved = (int) calls.stream().filter(c -> c.status().equals("RESOLVED")).count();
            var stats = new IndexArtifact.Stats(files.size(), files.size() - failed, failed, symbols.size(), resolved,
                    calls.size() - resolved, state.externalCalls, (System.nanoTime() - started) / 1_000_000);
            boolean complete = !scan.truncated() && failed == 0 && state.unresolvedDropped == 0;
            return new IndexArtifact(1, VERSION, complete, files, symbols, calls, List.copyOf(warnings), stats);
        } finally {
            JavaParserFacade.clearInstances();
        }
    }

    private List<Parsed> parseAll(JavaParser parser, SourceScanner.ScanResult scan, SourceScanner.Limits limits,
                                  List<IndexArtifact.FileEntry> files) throws IOException {
        List<Parsed> parsed = new ArrayList<>();
        for (SourceScanner.SourceFile file : scan.files()) {
            if (file.size() > limits.maxFileBytes()) {
                files.add(new IndexArtifact.FileEntry(file.relative(), "SKIPPED_TOO_LARGE", file.testSource(), "FILE_TOO_LARGE", null));
                continue;
            }
            ParseResult<CompilationUnit> result = parser.parse(Files.readString(file.absolute(), StandardCharsets.UTF_8));
            if (result.isSuccessful() && result.getResult().isPresent()) {
                files.add(new IndexArtifact.FileEntry(file.relative(), "PARSED", file.testSource(), null, null));
                parsed.add(new Parsed(file, result.getResult().get()));
            } else {
                // Never echo parser messages: they quote repository source text.
                Integer line = result.getProblems().stream().findFirst()
                        .flatMap(p -> p.getLocation()).flatMap(l -> l.getBegin().getRange())
                        .map(r -> r.begin.line).orElse(null);
                files.add(new IndexArtifact.FileEntry(file.relative(), "FAILED", file.testSource(), "PARSE_ERROR", line));
            }
        }
        return parsed;
    }

    /** Mutable working state for one index run. */
    private static final class State {
        final Map<String, SymbolDraft> symbols = new HashMap<>();
        final Map<Node, String> keysByNode = new IdentityHashMap<>();
        final Map<String, Set<String>> supertypes = new HashMap<>();
        final Map<String, List<String>> overrides = new HashMap<>();
        final Map<String, List<String>> methodKeys = new HashMap<>();
        /** Record type -> compact constructor, for records where no other constructor takes as many arguments. */
        final Map<String, Canonical> canonicals = new HashMap<>();
        final Set<String> projectTypes = new HashSet<>();
        final Set<String> projectFieldNames = new HashSet<>();
        final Set<String> fieldAccesses = new HashSet<>();
        final List<IndexArtifact.Call> calls = new ArrayList<>();
        int externalCalls;
        int unresolved;
        int unresolvedDropped;
    }

    private record Canonical(String key, int arity) {}

    private record SymbolDraft(String key, String kind, String file, int startLine, int endLine, String signature,
                               String visibility, String bodyHash, boolean isTest, boolean keyResolved,
                               List<String> annotations, IndexArtifact.Entrypoint entrypoint, String owner,
                               String name, List<String> params, List<IndexArtifact.Field> fields,
                               String shapeHash) {
        IndexArtifact.Symbol withOverrides(List<String> overrides) {
            return new IndexArtifact.Symbol(key, kind, file, startLine, endLine, signature, visibility, bodyHash,
                    isTest, keyResolved, annotations, overrides.stream().sorted().toList(), entrypoint, fields,
                    shapeHash);
        }
    }

    private void collectSymbols(Parsed parsed, State state) {
        for (TypeDeclaration<?> type : parsed.unit().findAll(TypeDeclaration.class)) {
            Optional<String> fqn = type.getFullyQualifiedName();
            if (fqn.isEmpty()) continue;
            String typeKey = fqn.get();
            state.projectTypes.add(typeKey);
            state.keysByNode.put(type, typeKey);
            state.supertypes.put(typeKey, directSupertypes(type));
            put(state, new SymbolDraft(typeKey, "CLASS", parsed.file().relative(), line(type, true), line(type, false),
                    classHeader(type), visibility(type.getAccessSpecifier(), false), sha256(classShape(type, true)), false,
                    true, annotations(type.getAnnotations()), null, typeKey, type.getNameAsString(), List.of(),
                    fields(type, state), sha256(classShape(type, false))));
            boolean isInterface = type instanceof ClassOrInterfaceDeclaration c && c.isInterface();
            for (BodyDeclaration<?> member : type.getMembers()) {
                if (member instanceof MethodDeclaration method) {
                    addCallable(state, parsed, type, typeKey, method, false, isInterface);
                } else if (member instanceof ConstructorDeclaration constructor) {
                    addCallable(state, parsed, type, typeKey, constructor, true, false);
                } else if (member instanceof CompactConstructorDeclaration compact && type instanceof RecordDeclaration r) {
                    addCompactConstructor(state, parsed, r, typeKey, compact);
                }
            }
        }
    }

    private void addCallable(State state, Parsed parsed, TypeDeclaration<?> type, String typeKey,
                             CallableDeclaration<?> callable, boolean constructor, boolean inInterface) {
        String key = SymbolKeys.fallback(typeKey, callable, constructor);
        boolean resolved = false;
        try {
            ResolvedMethodLikeDeclaration declaration = callable instanceof MethodDeclaration m ? m.resolve()
                    : ((ConstructorDeclaration) callable).resolve();
            key = SymbolKeys.of(declaration, constructor);
            resolved = true;
        } catch (RuntimeException | StackOverflowError e) {
            // Keep the source-spelled fallback key; resolution status is reported per symbol.
        }
        List<String> annotations = annotations(callable.getAnnotations());
        IndexArtifact.Entrypoint entrypoint = callable instanceof MethodDeclaration m
                ? Entrypoints.of(type, m).orElse(null) : null;
        List<String> params = callable.getParameters().stream().map(p -> SymbolKeys.erase(p.getType().asString())).toList();
        state.keysByNode.put(callable, key);
        put(state, new SymbolDraft(key, constructor ? "CONSTRUCTOR" : "METHOD", parsed.file().relative(),
                line(callable, true), line(callable, false), callable.getDeclarationAsString(true, true, false),
                visibility(callable.getAccessSpecifier(), inInterface), sha256(printer.print(callable)),
                annotations.stream().anyMatch(TEST_ANNOTATIONS::contains), resolved, annotations, entrypoint,
                typeKey, constructor ? "<init>" : callable.getNameAsString(), params, null, null));
    }

    /** A record's {@code Name { ... }} constructor; its parameters are the record components. */
    private void addCompactConstructor(State state, Parsed parsed, RecordDeclaration type, String typeKey,
                                       CompactConstructorDeclaration compact) {
        String key = SymbolKeys.canonicalFallback(typeKey, type);
        boolean resolved = false;
        try {
            key = SymbolKeys.canonical(typeKey, type);
            resolved = true;
        } catch (RuntimeException | StackOverflowError e) {
            // Keep the source-spelled fallback key; resolution status is reported per symbol.
        }
        int arity = type.getParameters().size();
        boolean unique = type.getConstructors().stream().noneMatch(c -> c.getParameters().size() == arity
                || c.getParameters().stream().anyMatch(Parameter::isVarArgs));
        if (unique) state.canonicals.put(typeKey, new Canonical(key, arity));
        List<String> types = type.getParameters().stream()
                .map(p -> p.getType().asString() + (p.isVarArgs() ? "..." : "")).toList();
        state.keysByNode.put(compact, key);
        put(state, new SymbolDraft(key, "CONSTRUCTOR", parsed.file().relative(), line(compact, true), line(compact, false),
                compact.getAccessSpecifier().asString() + ' ' + type.getNameAsString() + '(' + String.join(", ", types) + ')',
                visibility(compact.getAccessSpecifier(), false), sha256(printer.print(compact)), false, resolved,
                annotations(compact.getAnnotations()), null, typeKey, "<init>",
                types.stream().map(SymbolKeys::erase).toList(), null, null));
    }

    private static void put(State state, SymbolDraft draft) {
        // Duplicate keys (e.g. unresolved overloads spelled identically) keep the first, deterministically by file order.
        state.symbols.putIfAbsent(draft.key(), draft);
    }

    private static Set<String> directSupertypes(TypeDeclaration<?> type) {
        List<ClassOrInterfaceType> declared = new ArrayList<>();
        if (type instanceof ClassOrInterfaceDeclaration c) declared.addAll(c.getExtendedTypes());
        if (type instanceof NodeWithImplements<?> withImplements) declared.addAll(withImplements.getImplementedTypes());
        Set<String> result = new LinkedHashSet<>();
        for (ClassOrInterfaceType t : declared) {
            try {
                result.add(t.resolve().asReferenceType().getQualifiedName());
            } catch (RuntimeException | StackOverflowError e) {
                // Library supertypes are out of scope for override linking.
            }
        }
        return result;
    }

    /** Links methods to same-name, same-arity methods of project supertypes (exact parameters preferred). */
    private static void linkOverrides(State state) {
        Map<String, List<SymbolDraft>> methodsByOwner = new HashMap<>();
        for (SymbolDraft s : state.symbols.values()) {
            if (s.kind().equals("METHOD")) methodsByOwner.computeIfAbsent(s.owner(), k -> new ArrayList<>()).add(s);
        }
        for (SymbolDraft method : state.symbols.values()) {
            if (!method.kind().equals("METHOD") || method.visibility().equals("PRIVATE")) continue;
            List<String> exact = new ArrayList<>();
            List<String> loose = new ArrayList<>();
            for (String ancestor : ancestors(method.owner(), state.supertypes)) {
                for (SymbolDraft candidate : methodsByOwner.getOrDefault(ancestor, List.of())) {
                    if (!candidate.name().equals(method.name()) || candidate.params().size() != method.params().size()) continue;
                    (candidate.params().equals(method.params()) ? exact : loose).add(candidate.key());
                }
            }
            List<String> chosen = exact.isEmpty() ? loose : exact;
            if (!chosen.isEmpty()) state.overrides.put(method.key(), chosen);
        }
    }

    private static Set<String> ancestors(String type, Map<String, Set<String>> supertypes) {
        Set<String> seen = new LinkedHashSet<>();
        List<String> queue = new ArrayList<>(supertypes.getOrDefault(type, Set.of()));
        while (!queue.isEmpty()) {
            String next = queue.removeFirst();
            if (seen.add(next)) queue.addAll(supertypes.getOrDefault(next, Set.of()));
        }
        seen.remove(type);
        return seen;
    }

    private void collectCalls(CompilationUnit unit, State state) {
        for (MethodCallExpr call : unit.findAll(MethodCallExpr.class)) {
            record(state, call, call.getNameAsString(), call.getArguments().size(),
                    () -> SymbolKeys.of(call.resolve(), false),
                    () -> call.getScope().orElseThrow().calculateResolvedType().asReferenceType().getQualifiedName());
        }
        for (ObjectCreationExpr creation : unit.findAll(ObjectCreationExpr.class)) {
            String name = "new " + creation.getType().getNameAsString();
            int arguments = creation.getArguments().size();
            Supplier<String> type = () -> creation.getType().resolve().asReferenceType().getQualifiedName();
            Canonical canonical = state.canonicals.isEmpty() ? null : state.canonicals.get(attempt(type));
            if (canonical != null && canonical.arity() == arguments) {
                record(state, creation, name, arguments, canonical::key, null);
                // The components are declared on the record, so a change there concerns its users as well.
                record(state, creation, name, arguments, () -> { throw new UnsupportedOperationException(); }, type);
            } else {
                record(state, creation, name, arguments, () -> SymbolKeys.of(creation.resolve(), true), type);
            }
        }
        for (ExplicitConstructorInvocationStmt invocation : unit.findAll(ExplicitConstructorInvocationStmt.class)) {
            int arguments = invocation.getArguments().size();
            Canonical canonical = invocation.isThis() ? invocation.findAncestor(RecordDeclaration.class)
                    .flatMap(TypeDeclaration::getFullyQualifiedName).map(state.canonicals::get).orElse(null) : null;
            record(state, invocation, invocation.isThis() ? "this" : "super", arguments,
                    canonical != null && canonical.arity() == arguments ? canonical::key
                            : () -> SymbolKeys.of(invocation.resolve(), true), null);
        }
        for (MethodReferenceExpr reference : unit.findAll(MethodReferenceExpr.class)) {
            record(state, reference, reference.getIdentifier(), 0, () -> resolveReference(reference, state), null);
        }
        for (NameExpr name : unit.findAll(NameExpr.class)) {
            if (state.projectFieldNames.contains(name.getNameAsString())) recordFieldAccess(state, name, name::resolve);
        }
        for (FieldAccessExpr access : unit.findAll(FieldAccessExpr.class)) {
            if (state.projectFieldNames.contains(access.getNameAsString())) recordFieldAccess(state, access, access::resolve);
        }
    }

    /**
     * The solver often cannot resolve references passed to generic library methods ({@code reduce(ZERO, Money::plus)}).
     * The qualifier's type is still known, so the target is taken by name when exactly one project method of that
     * type or its supertypes matches. Overloads stay unresolved.
     */
    private static String resolveReference(MethodReferenceExpr reference, State state) {
        try {
            return SymbolKeys.of(reference.resolve(), false);
        } catch (RuntimeException | StackOverflowError e) {
            String type = reference.getScope().calculateResolvedType().asReferenceType().getQualifiedName();
            Set<String> owners = new LinkedHashSet<>(List.of(type));
            owners.addAll(ancestors(type, state.supertypes));
            for (String owner : owners) {
                List<String> matches = state.methodKeys.getOrDefault(owner + '#' + reference.getIdentifier(), List.of());
                if (matches.size() == 1) return matches.getFirst();
                if (!matches.isEmpty()) break;
            }
            throw e;
        }
    }

    /**
     * Records a read or write of a project field or enum constant as a RESOLVED reference to the declaring class
     * with reason FIELD_ACCESS and the field name, once per accessing member. Anything that does not resolve to a
     * project field (locals, parameters, types, library fields) is skipped: field edges are only ever precise.
     */
    private static void recordFieldAccess(State state, Node node, Supplier<? extends ResolvedDeclaration> resolver) {
        String caller = enclosingKey(node, state);
        if (caller == null) return;
        String owner;
        String field;
        try {
            if (!(resolver.get() instanceof ResolvedValueDeclaration value)) return;
            if (value.isField()) {
                owner = value.asField().declaringType().getQualifiedName();
            } else if (value.isEnumConstant()) {
                owner = value.asEnumConstant().getType().asReferenceType().getQualifiedName();
            } else {
                return;
            }
            field = value.getName();
        } catch (RuntimeException | StackOverflowError e) {
            return;
        }
        if (!state.projectTypes.contains(owner) || !state.fieldAccesses.add(caller + '\n' + owner + '\n' + field)) return;
        int line = node.getBegin().map(p -> p.line).orElse(0);
        state.calls.add(new IndexArtifact.Call(caller, owner, "RESOLVED", truncate(field, 300), 0, line, "FIELD_ACCESS"));
    }

    /**
     * Records one call. When the exact member cannot be resolved (records and generics are common gaps in the
     * symbol solver) but the receiver/created type resolves to a project type, a TYPE_LEVEL edge to the class
     * is emitted instead of claiming member-level precision.
     */
    private static void record(State state, Node call, String name, int argCount, Supplier<String> resolver,
                               Supplier<String> typeFallback) {
        String caller = enclosingKey(call, state);
        if (caller == null) return;
        int line = call.getBegin().map(p -> p.line).orElse(0);
        String callee;
        String reason = null;
        try {
            callee = resolver.get();
        } catch (RuntimeException | StackOverflowError e) {
            String type = typeFallback == null ? null : attempt(typeFallback);
            if (type != null && state.projectTypes.contains(type)) {
                callee = type;
                reason = "TYPE_LEVEL";
            } else {
                if (state.unresolved >= MAX_UNRESOLVED_CALLS) {
                    state.unresolvedDropped++;
                    return;
                }
                state.unresolved++;
                state.calls.add(new IndexArtifact.Call(caller, null, "UNRESOLVED", truncate(name, 300), argCount, line,
                        e.getClass().getSimpleName()));
                return;
            }
        }
        if (!state.projectTypes.contains(SymbolKeys.className(callee))) {
            state.externalCalls++;
            return;
        }
        state.calls.add(new IndexArtifact.Call(caller, callee, "RESOLVED", truncate(name, 300), argCount, line, reason));
    }

    private static String attempt(Supplier<String> supplier) {
        try {
            return supplier.get();
        } catch (RuntimeException | StackOverflowError e) {
            return null;
        }
    }

    private static List<IndexArtifact.Call> finalizeCalls(State state) {
        List<IndexArtifact.Call> result = new ArrayList<>();
        for (IndexArtifact.Call call : state.calls) {
            if (call.callee() != null && !state.symbols.containsKey(call.callee())) {
                // Implicit members (default constructors, records' canonical constructors and accessors) have no
                // symbol of their own, so the edge goes to the class. It is TYPE_LEVEL either way: whether the solver
                // resolved the implicit member or only the type, the graph cannot claim member-level precision.
                call = new IndexArtifact.Call(call.caller(), SymbolKeys.className(call.callee()), call.status(),
                        call.name(), call.argCount(), call.line(), call.reason() == null ? "TYPE_LEVEL" : call.reason());
            }
            result.add(call);
        }
        result.sort(Comparator.comparing(IndexArtifact.Call::caller).thenComparingInt(IndexArtifact.Call::line)
                .thenComparing(IndexArtifact.Call::name)
                .thenComparing(c -> c.callee() == null ? "" : c.callee()));
        return result;
    }

    private static String enclosingKey(Node node, State state) {
        Optional<Node> current = node.getParentNode();
        while (current.isPresent()) {
            String key = state.keysByNode.get(current.get());
            if (key != null) return key;
            current = current.get().getParentNode();
        }
        return null;
    }

    private String classHeader(TypeDeclaration<?> type) {
        StringBuilder header = new StringBuilder();
        type.getModifiers().forEach(m -> header.append(m.getKeyword().asString()).append(' '));
        header.append(kindWord(type)).append(' ').append(type.getNameAsString());
        if (type instanceof NodeWithTypeParameters<?> g && !g.getTypeParameters().isEmpty()) {
            header.append('<').append(String.join(", ", g.getTypeParameters().stream().map(TypeParameter::asString).toList()))
                    .append('>');
        }
        if (type instanceof RecordDeclaration r) {
            header.append('(').append(String.join(", ", r.getParameters().stream().map(p ->
                    p.getType().asString() + (p.isVarArgs() ? "... " : " ") + p.getNameAsString()).toList())).append(')');
        }
        if (type instanceof ClassOrInterfaceDeclaration c) {
            if (!c.getExtendedTypes().isEmpty()) header.append(" extends ").append(join(c.getExtendedTypes()));
        }
        if (type instanceof NodeWithImplements<?> n && !n.getImplementedTypes().isEmpty()) {
            header.append(" implements ").append(join(n.getImplementedTypes()));
        }
        if (type instanceof ClassOrInterfaceDeclaration c && !c.getPermittedTypes().isEmpty()) {
            header.append(" permits ").append(join(c.getPermittedTypes()));
        }
        return truncate(header.toString(), 4000);
    }

    /**
     * Hash input for a class: header, annotations, record components, enum constants, initialiser blocks, annotation
     * members and, on request, fields; methods and constructors have their own hashes. Without fields, an enum constant counts by name only: its arguments
     * are covered by its own field hash.
     */
    private String classShape(TypeDeclaration<?> type, boolean withFields) {
        StringBuilder shape = new StringBuilder(classHeader(type)).append('\n');
        type.getAnnotations().forEach(a -> shape.append(printer.print(a)).append('\n'));
        if (type instanceof RecordDeclaration r) r.getParameters().forEach(p -> shape.append(printer.print(p)).append('\n'));
        if (type instanceof EnumDeclaration e) e.getEntries().forEach(en ->
                shape.append(withFields ? printer.print(en) : en.getNameAsString()).append('\n'));
        for (BodyDeclaration<?> member : type.getMembers()) {
            boolean own = member instanceof InitializerDeclaration || member instanceof AnnotationMemberDeclaration
                    || withFields && member instanceof FieldDeclaration;
            if (own) shape.append(printer.print(member)).append('\n');
        }
        return shape.toString();
    }

    /** Fields and enum constants with a hash of their own declaration, so readers of an unchanged field are not
     * reported when another field of the class changes. */
    private List<IndexArtifact.Field> fields(TypeDeclaration<?> type, State state) {
        List<IndexArtifact.Field> fields = new ArrayList<>();
        if (type instanceof EnumDeclaration e) {
            e.getEntries().forEach(en -> fields.add(new IndexArtifact.Field(en.getNameAsString(), sha256(printer.print(en)))));
        }
        for (BodyDeclaration<?> member : type.getMembers()) {
            if (!(member instanceof FieldDeclaration field)) continue;
            StringBuilder common = new StringBuilder();
            field.getAnnotations().forEach(a -> common.append(printer.print(a)).append('\n'));
            field.getModifiers().forEach(m -> common.append(m.getKeyword().asString()).append(' '));
            for (VariableDeclarator variable : field.getVariables()) {
                fields.add(new IndexArtifact.Field(variable.getNameAsString(),
                        sha256(common + variable.getType().asString() + ' ' + printer.print(variable))));
            }
        }
        fields.forEach(f -> state.projectFieldNames.add(f.name()));
        return fields.stream().sorted(Comparator.comparing(IndexArtifact.Field::name)).toList();
    }

    private static String kindWord(TypeDeclaration<?> type) {
        if (type instanceof ClassOrInterfaceDeclaration c) return c.isInterface() ? "interface" : "class";
        if (type instanceof EnumDeclaration) return "enum";
        if (type instanceof RecordDeclaration) return "record";
        return "@interface";
    }

    private static String join(List<ClassOrInterfaceType> types) {
        return String.join(", ", types.stream().map(ClassOrInterfaceType::asString).toList());
    }

    private static List<String> annotations(List<AnnotationExpr> annotations) {
        return annotations.stream().map(Entrypoints::simpleName).distinct().sorted().limit(50).toList();
    }

    private static String visibility(AccessSpecifier access, boolean inInterface) {
        return switch (access) {
            case PUBLIC -> "PUBLIC";
            case PROTECTED -> "PROTECTED";
            case PRIVATE -> "PRIVATE";
            case NONE -> inInterface ? "PUBLIC" : "PACKAGE";
        };
    }

    private static int line(Node node, boolean begin) {
        return (begin ? node.getBegin() : node.getEnd()).map(p -> Math.max(1, p.line)).orElse(1);
    }

    private static String truncate(String value, int max) {
        return value.length() <= max ? value : value.substring(0, max);
    }

    static String sha256(String value) {
        try {
            byte[] digest = MessageDigest.getInstance("SHA-256").digest(value.getBytes(StandardCharsets.UTF_8));
            StringBuilder hex = new StringBuilder();
            for (byte b : digest) hex.append(String.format("%02x", b));
            return hex.toString();
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException("SHA-256 unavailable", e);
        }
    }
}
