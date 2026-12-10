package ai.codescope.api;

import com.networknt.schema.Error;
import com.networknt.schema.Schema;
import com.networknt.schema.SchemaRegistry;
import com.networknt.schema.SpecificationVersion;
import java.io.IOException;
import java.io.InputStream;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import org.springframework.stereotype.Component;
import tools.jackson.databind.JsonNode;

/** Validates inter-process payloads against the packaged canonical JSON Schemas in contracts/. */
@Component
public class ContractValidator {
    public static final String RESULT = "analysis-result-v1";
    public static final String EVENT = "analysis-requested-v2";
    public static final String START = "analysis-start-v1";

    private final SchemaRegistry registry = SchemaRegistry.withDefaultDialect(SpecificationVersion.DRAFT_2020_12);
    private final Map<String, Schema> schemas = new ConcurrentHashMap<>();

    public List<Error> errors(String contract, JsonNode document) {
        return schemas.computeIfAbsent(contract, this::load).validate(document);
    }

    /** Throws a 400 naming only the failing location, never the offending value. */
    public void require(String contract, JsonNode document) {
        List<Error> errors = errors(contract, document);
        if (!errors.isEmpty()) {
            String where = String.valueOf(errors.getFirst().getInstanceLocation());
            throw new ApiException(400, "INVALID_CONTRACT", "Payload violates " + contract + " at " + where);
        }
    }

    private Schema load(String contract) {
        try (InputStream stream = getClass().getResourceAsStream("/contracts/" + contract + ".schema.json")) {
            if (stream == null) throw new IllegalStateException("Missing contract " + contract);
            return registry.getSchema(stream);
        } catch (IOException e) {
            throw new IllegalStateException("Unreadable contract " + contract, e);
        }
    }
}
