package ai.codescope.indexer;

import java.io.IOException;
import java.io.OutputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.util.HashMap;
import java.util.Map;
import tools.jackson.databind.ObjectMapper;
import tools.jackson.databind.json.JsonMapper;

/**
 * CLI: {@code java -jar java-indexer.jar --root <snapshot> --out <file.json>}.
 * Exit codes: 0 success (possibly partial, see "complete"), 2 usage error, 3 I/O or indexing failure.
 * Never prints source text or exception messages; only error class names go to stderr.
 */
public final class IndexerCli {
    private IndexerCli() {}

    public static void main(String[] args) {
        System.exit(run(args));
    }

    static int run(String[] args) {
        Map<String, String> options = new HashMap<>();
        for (int i = 0; i < args.length; i++) {
            if (!args[i].startsWith("--") || i + 1 >= args.length) return usage();
            options.put(args[i].substring(2), args[++i]);
        }
        if (!options.containsKey("root") || !options.containsKey("out")) return usage();
        SourceScanner.Limits limits;
        try {
            limits = new SourceScanner.Limits(
                    Integer.parseInt(options.getOrDefault("max-files", "5000")),
                    Long.parseLong(options.getOrDefault("max-file-bytes", "1000000")),
                    Long.parseLong(options.getOrDefault("max-total-bytes", "50000000")));
        } catch (NumberFormatException e) {
            return usage();
        }
        Path root = Path.of(options.get("root"));
        Path out = Path.of(options.get("out"));
        if (!Files.isDirectory(root)) {
            System.err.println("indexer_failed errorType=RootNotDirectory");
            return 3;
        }
        try {
            IndexArtifact artifact = new JavaIndexer().index(root, limits);
            ObjectMapper json = JsonMapper.builder().build();
            try (OutputStream stream = Files.newOutputStream(out, StandardOpenOption.CREATE,
                    StandardOpenOption.TRUNCATE_EXISTING, StandardOpenOption.WRITE)) {
                json.writeValue(stream, artifact);
            }
            System.err.printf("indexer_done files=%d symbols=%d resolvedCalls=%d unresolvedCalls=%d complete=%s%n",
                    artifact.stats().files(), artifact.stats().symbols(), artifact.stats().resolvedCalls(),
                    artifact.stats().unresolvedCalls(), artifact.complete());
            return 0;
        } catch (IOException | RuntimeException e) {
            System.err.println("indexer_failed errorType=" + e.getClass().getSimpleName());
            return 3;
        }
    }

    private static int usage() {
        System.err.println("usage: java -jar java-indexer.jar --root <dir> --out <file> "
                + "[--max-files N] [--max-file-bytes N] [--max-total-bytes N]");
        return 2;
    }
}
