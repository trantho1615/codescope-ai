package ai.codescope.indexer;

import java.io.IOException;
import java.nio.file.FileVisitResult;
import java.nio.file.Files;
import java.nio.file.LinkOption;
import java.nio.file.Path;
import java.nio.file.SimpleFileVisitor;
import java.nio.file.attribute.BasicFileAttributes;
import java.util.ArrayList;
import java.util.List;
import java.util.Set;

/** Finds Java sources and source roots inside a snapshot without following links or leaving the root. */
public final class SourceScanner {
    private static final Set<String> EXCLUDED_DIRS = Set.of(".git", "target", "build", "out", "node_modules",
            ".idea", ".gradle", "generated", "generated-sources", "vendor");

    public record Limits(int maxFiles, long maxFileBytes, long maxTotalBytes) {
        public static Limits defaults() { return new Limits(5_000, 1_000_000, 50_000_000); }
    }

    public record SourceFile(Path absolute, String relative, long size, boolean testSource) {}

    public record ScanResult(Path root, List<Path> sourceRoots, List<SourceFile> files, List<String> warnings,
                             boolean truncated) {}

    private SourceScanner() {}

    public static ScanResult scan(Path root, Limits limits) throws IOException {
        Path realRoot = root.toRealPath();
        List<SourceFile> files = new ArrayList<>();
        List<Path> sourceRoots = new ArrayList<>();
        List<String> warnings = new ArrayList<>();
        long[] total = {0};
        boolean[] truncated = {false};
        Files.walkFileTree(realRoot, new SimpleFileVisitor<>() {
            @Override
            public FileVisitResult preVisitDirectory(Path dir, BasicFileAttributes attrs) {
                String rel = relative(realRoot, dir);
                // Below a source root the same names are ordinary packages, e.g. com.acme.vendor.
                boolean excluded = EXCLUDED_DIRS.contains(dir.getFileName().toString()) && !insideSourceRoot(rel);
                if (!dir.equals(realRoot) && (attrs.isSymbolicLink() || excluded)) return FileVisitResult.SKIP_SUBTREE;
                if (rel.endsWith("src/main/java") || rel.endsWith("src/test/java")) sourceRoots.add(dir);
                return FileVisitResult.CONTINUE;
            }

            @Override
            public FileVisitResult visitFile(Path file, BasicFileAttributes attrs) {
                if (!attrs.isRegularFile() || attrs.isSymbolicLink() || !file.getFileName().toString().endsWith(".java")) {
                    return FileVisitResult.CONTINUE;
                }
                if (files.size() >= limits.maxFiles() || total[0] + attrs.size() > limits.maxTotalBytes()) {
                    truncated[0] = true;
                    return FileVisitResult.TERMINATE;
                }
                String rel = relative(realRoot, file);
                total[0] += Math.min(attrs.size(), limits.maxFileBytes());
                files.add(new SourceFile(file, rel, attrs.size(), rel.contains("src/test/java/")));
                return FileVisitResult.CONTINUE;
            }

            @Override
            public FileVisitResult visitFileFailed(Path file, IOException exc) {
                warnings.add("UNREADABLE_PATH");
                return FileVisitResult.CONTINUE;
            }
        });
        if (truncated[0]) warnings.add("SOURCE_LIMIT_REACHED");
        if (sourceRoots.isEmpty()) sourceRoots.add(realRoot);
        files.sort((a, b) -> a.relative().compareTo(b.relative()));
        sourceRoots.sort(Path::compareTo);
        // Paranoia: every accepted file must still be inside the root once resolved.
        for (SourceFile f : files) {
            if (!f.absolute().toRealPath(LinkOption.NOFOLLOW_LINKS).startsWith(realRoot)) {
                throw new IOException("Source outside snapshot root");
            }
        }
        return new ScanResult(realRoot, List.copyOf(sourceRoots), List.copyOf(files), List.copyOf(warnings), truncated[0]);
    }

    private static boolean insideSourceRoot(String relative) {
        String path = '/' + relative;
        return path.contains("/src/main/java/") || path.contains("/src/test/java/");
    }

    static String relative(Path root, Path path) {
        return root.relativize(path).toString().replace('\\', '/');
    }
}
