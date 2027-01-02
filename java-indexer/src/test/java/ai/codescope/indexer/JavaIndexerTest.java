package ai.codescope.indexer;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Comparator;
import java.util.List;
import java.util.Map;
import java.util.function.Function;
import java.util.stream.Collectors;
import java.util.stream.Stream;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

class JavaIndexerTest {
    static final Path FIXTURE = Path.of("../benchmark/fixtures/repos/orders-service/base");
    static final String PKG = "com.acme.orders.";
    static IndexArtifact base;
    static Map<String, IndexArtifact.Symbol> symbols;

    @BeforeAll
    static void indexFixture() throws IOException {
        base = new JavaIndexer().index(FIXTURE, SourceScanner.Limits.defaults());
        symbols = base.symbols().stream().collect(Collectors.toMap(IndexArtifact.Symbol::key, Function.identity()));
    }

    @Test
    void stableKeysCoverOverloadsNestedTypesAndConstructors() {
        assertTrue(base.complete());
        assertEquals(12, base.stats().parsedFiles());
        assertTrue(symbols.containsKey(PKG + "pricing.PriceCalculator#total(java.util.List)"));
        assertTrue(symbols.containsKey(PKG + "pricing.PriceCalculator#total(java.util.List,java.util.Currency)"));
        assertTrue(symbols.containsKey(PKG + "pricing.PriceCalculator.Rounding#round(java.math.BigDecimal,int)"));
        assertTrue(symbols.containsKey(PKG + "pricing.DiscountPolicy#<init>(java.math.BigDecimal)"));
        assertEquals("PRIVATE", symbols.get(PKG + "pricing.DiscountPolicy#isLoyal(java.lang.String)").visibility());
        assertEquals("PUBLIC", symbols.get(PKG + "service.OrderService#find(long)").visibility());
        assertTrue(symbols.values().stream().allMatch(IndexArtifact.Symbol::keyResolved));
    }

    @Test
    void springEndpointsIncludeClassPrefix() {
        var get = symbols.get(PKG + "api.OrderController#get(long)").entrypoint();
        assertEquals(new IndexArtifact.Entrypoint("GET", "/orders/{id}", true), get);
        var create = symbols.get(PKG + "api.OrderController#create(com.acme.orders.api.OrderController.CreateOrder)");
        assertEquals(new IndexArtifact.Entrypoint("POST", "/orders", true), create.entrypoint());
        assertNull(symbols.get(PKG + "service.DefaultOrderService#find(long)").entrypoint());
    }

    @Test
    void implementationsLinkToInterfaceMethods() {
        assertEquals(List.of(PKG + "service.OrderService#place(java.lang.String,java.util.List)"),
                symbols.get(PKG + "service.DefaultOrderService#place(java.lang.String,java.util.List)").overrides());
        assertEquals(List.of(), symbols.get(PKG + "service.DefaultOrderService#validate(java.util.List)").overrides());
    }

    @Test
    void testsAreMarked() {
        assertTrue(symbols.get(PKG + "pricing.PriceCalculatorTest#sumsLines()").isTest());
        assertFalse(symbols.get(PKG + "pricing.PriceCalculator#total(java.util.List)").isTest());
        assertTrue(base.files().stream().filter(f -> f.path().contains("src/test/java")).allMatch(IndexArtifact.FileEntry::testSource));
    }

    @Test
    void resolvedCallsOnlyTargetProjectSymbols() {
        assertTrue(hasCall(PKG + "service.DefaultOrderService#place(java.lang.String,java.util.List)",
                PKG + "pricing.DiscountPolicy#apply(java.math.BigDecimal,java.lang.String)", null));
        assertTrue(hasCall(PKG + "pricing.PriceCalculator#total(java.util.List,java.util.Currency)",
                PKG + "pricing.PriceCalculator.Rounding#round(java.math.BigDecimal,int)", null));
        // Record construction is not resolvable at member level by the solver: a TYPE_LEVEL class edge is used.
        assertTrue(hasCall(PKG + "service.DefaultOrderService#place(java.lang.String,java.util.List)",
                PKG + "domain.Order", "TYPE_LEVEL"));
        // Implicit record accessors have no symbol either, so they also become TYPE_LEVEL class edges.
        assertTrue(hasCall(PKG + "repo.OrderRepository#save(" + PKG + "domain.Order)", PKG + "domain.Order", "TYPE_LEVEL"));
        assertTrue(base.calls().stream().filter(c -> c.status().equals("RESOLVED"))
                .allMatch(c -> symbols.containsKey(c.callee())));
        assertTrue(base.stats().externalCalls() > 0);
    }

    @Test
    void fieldAccessesAreClassEdgesNamedByField() {
        // Static constant read by simple name, instance field read and written through this.
        assertTrue(hasCall(PKG + "pricing.PriceCalculator#total(java.util.List)", PKG + "pricing.PriceCalculator",
                "FIELD_ACCESS", "DEFAULT"));
        assertTrue(hasCall(PKG + "pricing.DiscountPolicy#apply(java.math.BigDecimal,java.lang.String)",
                PKG + "pricing.DiscountPolicy", "FIELD_ACCESS", "threshold"));
        assertTrue(hasCall(PKG + "pricing.DiscountPolicy#<init>(java.math.BigDecimal)", PKG + "pricing.DiscountPolicy",
                "FIELD_ACCESS", "threshold"));
        // Locals and parameters with a field's name are not field accesses; one edge per member and field.
        var accesses = base.calls().stream().filter(c -> "FIELD_ACCESS".equals(c.reason())).toList();
        assertEquals(accesses.size(), accesses.stream().map(c -> c.caller() + c.callee() + c.name()).distinct().count());
        assertTrue(accesses.stream().allMatch(c -> symbols.get(c.callee()).kind().equals("CLASS")));
    }

    @Test
    void classesListFieldHashesThatChangeIndependently(@TempDir Path temp) throws IOException {
        assertEquals(List.of("DEFAULT"), symbols.get(PKG + "pricing.PriceCalculator").fields().stream()
                .map(IndexArtifact.Field::name).toList());
        assertNull(symbols.get(PKG + "pricing.PriceCalculator#total(java.util.List)").fields());
        copy(FIXTURE, temp);
        Path file = temp.resolve("src/main/java/com/acme/orders/repo/OrderRepository.java");
        Files.writeString(file, Files.readString(file).replace("    public Order save",
                "    private final int capacity = 10;\n\n    public Order save"));
        var head = index(temp);
        var before = fieldHashes(symbols.get(PKG + "repo.OrderRepository"));
        var after = fieldHashes(head.get(PKG + "repo.OrderRepository"));
        assertEquals(before.get("store"), after.get("store"));
        assertTrue(after.containsKey("capacity") && !before.containsKey("capacity"));
    }

    private static Map<String, String> fieldHashes(IndexArtifact.Symbol symbol) {
        return symbol.fields().stream().collect(Collectors.toMap(IndexArtifact.Field::name, IndexArtifact.Field::hash));
    }

    @Test
    void methodReferencesResolveByNameWhenTheSolverCannot(@TempDir Path temp) throws IOException {
        Path dir = Files.createDirectories(temp.resolve("src/main/java/p"));
        Files.writeString(dir.resolve("Money.java"), """
                package p;
                public record Money(long cents) {
                    static final Money ZERO = new Money(0);
                    Money plus(Money other) { return new Money(cents + other.cents); }
                    static int over(int a) { return a; }
                    static int over(int a, int b) { return a; }
                }
                """);
        Files.writeString(dir.resolve("Sum.java"), """
                package p;
                import java.util.List;
                class Sum {
                    Money all(List<Money> in) { return in.stream().reduce(Money.ZERO, Money::plus); }
                }
                """);
        var artifact = new JavaIndexer().index(temp, SourceScanner.Limits.defaults());
        assertTrue(artifact.calls().stream().anyMatch(c -> c.caller().equals("p.Sum#all(java.util.List)")
                && "p.Money#plus(p.Money)".equals(c.callee()) && c.status().equals("RESOLVED")), artifact.calls().toString());
    }

    @Test
    void shapeHashIgnoresFieldValuesButNotHeadersOrEnumConstants(@TempDir Path temp) throws IOException {
        Path file = Files.createDirectories(temp.resolve("src/main/java/p")).resolve("T.java");
        String first = shape(temp, file, "class T { static final int A = 1; }", "p.T");
        assertEquals(first, shape(temp, file, "class T { static final int A = 2; int b; }", "p.T"));
        assertNotEquals(first, shape(temp, file, "class T implements Runnable { static final int A = 1; }", "p.T"));
        assertNotEquals(shape(temp, file, "record T(int a) {}", "p.T"), shape(temp, file, "record T(int a, int b) {}", "p.T"));
        assertNotEquals(shape(temp, file, "enum T { A }", "p.T"), shape(temp, file, "enum T { A, B }", "p.T"));
    }

    private static String shape(Path root, Path file, String source, String key) throws IOException {
        Files.writeString(file, "package p;\n" + source);
        return new JavaIndexer().index(root, SourceScanner.Limits.defaults()).symbols().stream()
                .filter(s -> s.key().equals(key)).findFirst().orElseThrow().shapeHash();
    }

    @Test
    void unknownLibrariesAreReportedAsUnresolvedWithoutSourceText() {
        var unresolved = base.calls().stream().filter(c -> c.caller().equals(PKG + "report.ReportJob#run()")
                && c.status().equals("UNRESOLVED")).toList();
        assertEquals(List.of("counter", "increment"), unresolved.stream().map(IndexArtifact.Call::name).toList());
        assertTrue(unresolved.stream().allMatch(c -> c.callee() == null && c.reason().endsWith("Exception")));
    }

    @Test
    void formattingAndCommentsDoNotChangeHashesButBodyChangesDo(@TempDir Path temp) throws IOException {
        copy(FIXTURE, temp);
        Path file = temp.resolve("src/main/java/com/acme/orders/pricing/DiscountPolicy.java");
        String source = Files.readString(file);
        Files.writeString(file, source.replace("        if (amount", "        // reformatted\n\n        if (  amount"));
        var reformatted = index(temp);
        assertEquals(symbols.get(PKG + "pricing.DiscountPolicy#apply(java.math.BigDecimal,java.lang.String)").bodyHash(),
                reformatted.get(PKG + "pricing.DiscountPolicy#apply(java.math.BigDecimal,java.lang.String)").bodyHash());
        Files.writeString(file, source.replace("0.95", "0.90"));
        var changed = index(temp);
        assertNotEquals(symbols.get(PKG + "pricing.DiscountPolicy#apply(java.math.BigDecimal,java.lang.String)").bodyHash(),
                changed.get(PKG + "pricing.DiscountPolicy#apply(java.math.BigDecimal,java.lang.String)").bodyHash());
        assertEquals(symbols.get(PKG + "pricing.DiscountPolicy#isLoyal(java.lang.String)").bodyHash(),
                changed.get(PKG + "pricing.DiscountPolicy#isLoyal(java.lang.String)").bodyHash());
    }

    @Test
    void parseErrorsMakeTheArtifactPartial(@TempDir Path temp) throws IOException {
        copy(FIXTURE, temp);
        Path file = temp.resolve("src/main/java/com/acme/orders/repo/OrderRepository.java");
        Files.writeString(file, Files.readString(file).replace("public long nextId() {", "public long nextId( {"));
        var artifact = new JavaIndexer().index(temp, SourceScanner.Limits.defaults());
        assertFalse(artifact.complete());
        var failed = artifact.files().stream().filter(f -> f.status().equals("FAILED")).toList();
        assertEquals(1, failed.size());
        assertEquals("PARSE_ERROR", failed.getFirst().errorCode());
        assertTrue(artifact.symbols().stream().noneMatch(s -> s.file().endsWith("OrderRepository.java")));
    }

    @Test
    void declarationsOutsideMethodsChangeTheClassHash(@TempDir Path temp) throws IOException {
        record Edit(String before, String after) {}
        var edits = List.of(
                new Edit("class X { static int a; static { a = 1; } }", "class X { static int a; static { a = 2; } }"),
                new Edit("class X { int a; { a = 1; } }", "class X { int a; { a = 2; } }"),
                new Edit("@interface X { String level() default \"INFO\"; }", "@interface X { String level() default \"WARN\"; }"),
                new Edit("class X<T extends Number> {}", "class X<T extends Comparable<T>> {}"),
                new Edit("sealed interface X permits A, B {}", "sealed interface X permits A {}"));
        for (Edit edit : edits) {
            var before = indexSource(temp, edit.before()).get("p.X");
            var after = indexSource(temp, edit.after()).get("p.X");
            assertNotEquals(before.bodyHash(), after.bodyHash(), edit.after());
            assertNotEquals(before.shapeHash(), after.shapeHash(), "not a field-only change: " + edit.after());
        }
        assertEquals("record X<T>(java.util.List<T> items, int... rest)",
                indexSource(temp, "record X<T>(java.util.List<T> items, int... rest) {}").get("p.X").signature());
    }

    @Test
    void compactConstructorsAreSymbolsWithCallers(@TempDir Path temp) throws IOException {
        String source = """
                record X(java.util.List<String> names, long v) {
                    X { if (v < %d) throw new IllegalArgumentException(check(names)); }
                    X(long v) { this(java.util.List.of(), v); }
                    static String check(java.util.List<String> names) { return ""; }
                }
                class User { X make() { return new X(java.util.List.of("a"), 1); } X other() { return new X(1); } }
                """;
        String key = "p.X#<init>(java.util.List,long)";
        var before = indexSource(temp, source.formatted(0)).get(key);
        assertEquals("CONSTRUCTOR", before.kind());
        assertEquals("PACKAGE", before.visibility());
        assertEquals(" X(java.util.List<String>, long)", before.signature());
        assertNotEquals(before.bodyHash(), indexSource(temp, source.formatted(1)).get(key).bodyHash());
        var calls = new JavaIndexer().index(temp, SourceScanner.Limits.defaults()).calls();
        assertTrue(calls.stream().anyMatch(c -> c.caller().equals(key) && "p.X#check(java.util.List)".equals(c.callee())));
        var callers = calls.stream().filter(c -> key.equals(c.callee())).map(IndexArtifact.Call::caller).toList();
        assertEquals(List.of("p.User#make()", "p.X#<init>(long)"), callers);
        // The components are declared on the record itself, so its users stay linked to the class as well.
        assertTrue(calls.stream().anyMatch(c -> c.caller().equals("p.User#make()") && "p.X".equals(c.callee())
                && "TYPE_LEVEL".equals(c.reason())));
    }

    @Test
    void packagesNamedLikeBuildFoldersAreScanned(@TempDir Path temp) throws IOException {
        for (String dir : List.of("src/main/java/p/vendor", "mod/src/test/java/p/out", "target/gen", "vendor/src/main/java/q")) {
            Files.createDirectories(temp.resolve(dir));
            Files.writeString(temp.resolve(dir).resolve("A.java"), "class A {}");
        }
        var files = SourceScanner.scan(temp, SourceScanner.Limits.defaults()).files();
        assertEquals(List.of("mod/src/test/java/p/out/A.java", "src/main/java/p/vendor/A.java"),
                files.stream().map(SourceScanner.SourceFile::relative).toList());
    }

    @Test
    void limitsTruncateExplicitly() throws IOException {
        var artifact = new JavaIndexer().index(FIXTURE, new SourceScanner.Limits(3, 1_000_000, 50_000_000));
        assertFalse(artifact.complete());
        assertTrue(artifact.warnings().contains("SOURCE_LIMIT_REACHED"));
        var tooLarge = new JavaIndexer().index(FIXTURE, new SourceScanner.Limits(100, 200, 50_000_000));
        assertTrue(tooLarge.files().stream().anyMatch(f -> f.status().equals("SKIPPED_TOO_LARGE")));
    }

    @Test
    void outputIsDeterministic() throws IOException {
        var again = new JavaIndexer().index(FIXTURE, SourceScanner.Limits.defaults());
        assertEquals(base.symbols(), again.symbols());
        assertEquals(base.calls(), again.calls());
        assertEquals(base.files(), again.files());
    }

    @Test
    void cliRejectsBadUsageAndWritesArtifact(@TempDir Path temp) throws IOException {
        assertEquals(2, IndexerCli.run(new String[] {"--root"}));
        assertEquals(2, IndexerCli.run(new String[] {"--root", "x", "--out", "y", "--max-files", "nope"}));
        assertEquals(3, IndexerCli.run(new String[] {"--root", temp.resolve("missing").toString(), "--out", "y"}));
        Path out = temp.resolve("artifact.json");
        assertEquals(0, IndexerCli.run(new String[] {"--root", FIXTURE.toString(), "--out", out.toString()}));
        String json = Files.readString(out);
        assertTrue(json.startsWith("{\"schemaVersion\":1,"));
        assertFalse(json.contains("\"entrypoint\":null"));
    }

    private static boolean hasCall(String caller, String callee, String reason) {
        return base.calls().stream().anyMatch(c -> c.caller().equals(caller) && callee.equals(c.callee())
                && java.util.Objects.equals(reason, c.reason()));
    }

    private static boolean hasCall(String caller, String callee, String reason, String name) {
        return base.calls().stream().anyMatch(c -> c.caller().equals(caller) && callee.equals(c.callee())
                && java.util.Objects.equals(reason, c.reason()) && c.name().equals(name));
    }

    private static Map<String, IndexArtifact.Symbol> index(Path root) throws IOException {
        return new JavaIndexer().index(root, SourceScanner.Limits.defaults()).symbols().stream()
                .collect(Collectors.toMap(IndexArtifact.Symbol::key, Function.identity()));
    }

    private static Map<String, IndexArtifact.Symbol> indexSource(Path root, String body) throws IOException {
        Files.createDirectories(root.resolve("src/main/java/p"));
        Files.writeString(root.resolve("src/main/java/p/X.java"), "package p;\n" + body);
        return index(root);
    }

    static void copy(Path from, Path to) throws IOException {
        try (Stream<Path> paths = Files.walk(from)) {
            for (Path source : paths.sorted(Comparator.naturalOrder()).toList()) {
                Path target = to.resolve(from.relativize(source).toString());
                if (Files.isDirectory(source)) Files.createDirectories(target);
                else Files.copy(source, target);
            }
        }
    }
}
