package ai.codescope.indexer;

import com.fasterxml.jackson.annotation.JsonInclude;
import java.util.List;

/** JavaIndexArtifactV1, see contracts/java-index-artifact-v1.schema.json. */
public record IndexArtifact(int schemaVersion, String indexerVersion, boolean complete, List<FileEntry> files,
                            List<Symbol> symbols, List<Call> calls, List<String> warnings, Stats stats) {

    @JsonInclude(JsonInclude.Include.NON_NULL)
    public record FileEntry(String path, String status, boolean testSource, String errorCode, Integer errorLine) {}

    @JsonInclude(JsonInclude.Include.NON_NULL)
    public record Symbol(String key, String kind, String file, int startLine, int endLine, String signature,
                         String visibility, String bodyHash, boolean isTest, boolean keyResolved,
                         List<String> annotations, List<String> overrides, Entrypoint entrypoint,
                         List<Field> fields, String shapeHash) {}

    /** A field or enum constant of a class; the hash covers its declaration and initializer. */
    public record Field(String name, String hash) {}

    public record Entrypoint(String httpMethod, String path, boolean certain) {}

    @JsonInclude(JsonInclude.Include.NON_NULL)
    public record Call(String caller, String callee, String status, String name, int argCount, int line, String reason) {}

    public record Stats(int files, int parsedFiles, int failedFiles, int symbols, int resolvedCalls,
                        int unresolvedCalls, int externalCalls, long durationMs) {}
}
