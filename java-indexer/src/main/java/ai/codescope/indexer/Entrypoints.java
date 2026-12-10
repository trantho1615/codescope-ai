package ai.codescope.indexer;

import com.github.javaparser.ast.body.MethodDeclaration;
import com.github.javaparser.ast.body.TypeDeclaration;
import com.github.javaparser.ast.expr.AnnotationExpr;
import com.github.javaparser.ast.expr.ArrayInitializerExpr;
import com.github.javaparser.ast.expr.Expression;
import com.github.javaparser.ast.expr.FieldAccessExpr;
import com.github.javaparser.ast.expr.MemberValuePair;
import com.github.javaparser.ast.expr.NameExpr;
import com.github.javaparser.ast.expr.NormalAnnotationExpr;
import com.github.javaparser.ast.expr.SingleMemberAnnotationExpr;
import com.github.javaparser.ast.expr.StringLiteralExpr;
import java.util.Map;
import java.util.Optional;

/**
 * Detects Spring MVC endpoints from directly visible annotations only. Composed/meta annotations and
 * non-literal paths are reported as uncertain or not detected; this is a documented limitation.
 */
final class Entrypoints {
    private static final Map<String, String> METHOD_MAPPINGS = Map.of(
            "GetMapping", "GET", "PostMapping", "POST", "PutMapping", "PUT",
            "DeleteMapping", "DELETE", "PatchMapping", "PATCH", "RequestMapping", "ANY");

    private Entrypoints() {}

    static boolean isController(TypeDeclaration<?> type) {
        return type.getAnnotations().stream().map(Entrypoints::simpleName)
                .anyMatch(n -> n.equals("RestController") || n.equals("Controller"));
    }

    static Optional<IndexArtifact.Entrypoint> of(TypeDeclaration<?> owner, MethodDeclaration method) {
        if (!isController(owner)) return Optional.empty();
        for (AnnotationExpr annotation : method.getAnnotations()) {
            String httpMethod = METHOD_MAPPINGS.get(simpleName(annotation));
            if (httpMethod == null) continue;
            if (httpMethod.equals("ANY")) httpMethod = requestMethod(annotation);
            PathValue prefix = owner.getAnnotations().stream()
                    .filter(a -> simpleName(a).equals("RequestMapping")).findFirst()
                    .map(Entrypoints::path).orElse(new PathValue("", true));
            PathValue local = path(annotation);
            boolean certain = prefix.certain() && local.certain();
            String full = certain ? join(prefix.value(), local.value()) : null;
            return Optional.of(new IndexArtifact.Entrypoint(httpMethod, full, certain));
        }
        return Optional.empty();
    }

    static String simpleName(AnnotationExpr annotation) {
        String name = annotation.getNameAsString();
        return name.substring(name.lastIndexOf('.') + 1);
    }

    private record PathValue(String value, boolean certain) {}

    private static PathValue path(AnnotationExpr annotation) {
        if (annotation instanceof SingleMemberAnnotationExpr single) return literal(single.getMemberValue());
        if (annotation instanceof NormalAnnotationExpr normal) {
            for (MemberValuePair pair : normal.getPairs()) {
                if (pair.getNameAsString().equals("value") || pair.getNameAsString().equals("path")) {
                    return literal(pair.getValue());
                }
            }
        }
        return new PathValue("", true);
    }

    private static PathValue literal(Expression expression) {
        if (expression instanceof StringLiteralExpr s) return new PathValue(s.asString(), true);
        if (expression instanceof ArrayInitializerExpr array && array.getValues().size() == 1
                && array.getValues().getFirst().orElseThrow() instanceof StringLiteralExpr s) {
            return new PathValue(s.asString(), true);
        }
        return new PathValue(null, false);
    }

    private static String requestMethod(AnnotationExpr annotation) {
        if (annotation instanceof NormalAnnotationExpr normal) {
            for (MemberValuePair pair : normal.getPairs()) {
                if (!pair.getNameAsString().equals("method")) continue;
                Expression value = pair.getValue();
                String name = value instanceof FieldAccessExpr f ? f.getNameAsString()
                        : value instanceof NameExpr n ? n.getNameAsString() : null;
                if (name != null && METHOD_MAPPINGS.containsValue(name)) return name;
            }
        }
        return "ANY";
    }

    private static String join(String prefix, String local) {
        String a = prefix.endsWith("/") ? prefix.substring(0, prefix.length() - 1) : prefix;
        String b = local.isEmpty() || local.startsWith("/") ? local : "/" + local;
        String joined = a + b;
        return joined.isEmpty() ? "/" : joined;
    }
}
