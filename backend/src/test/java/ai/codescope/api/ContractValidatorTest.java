package ai.codescope.api;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Files;
import java.nio.file.Path;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ObjectNode;

/** The example was produced by the Python pipeline: Java must accept exactly what Python emits. */
class ContractValidatorTest {
    private final JsonMapper json = JsonMapper.builder().build();
    private final ContractValidator validator = new ContractValidator();

    private ObjectNode example() throws Exception {
        return (ObjectNode) json.readTree(Files.readString(Path.of("../contracts/examples/analysis-result-v1.json")));
    }

    @Test
    void acceptsPythonProducedResult() throws Exception {
        assertTrue(validator.errors(ContractValidator.RESULT, example()).isEmpty());
    }

    @Test
    void rejectsUnknownFieldsWrongVersionsAndFabricatedStatuses() throws Exception {
        var unknown = example().put("extra", 1);
        var error = assertThrows(ApiException.class, () -> validator.require(ContractValidator.RESULT, unknown));
        assertEquals("INVALID_CONTRACT", error.code());
        assertFalse(validator.errors(ContractValidator.RESULT, example().put("schemaVersion", 2)).isEmpty());
        var passed = example();
        ((ObjectNode) passed.withArray("tests").get(0)).put("status", "BOGUS");
        assertFalse(validator.errors(ContractValidator.RESULT, passed).isEmpty());
    }
}
