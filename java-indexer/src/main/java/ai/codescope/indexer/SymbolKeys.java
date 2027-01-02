package ai.codescope.indexer;

import com.github.javaparser.ast.body.CallableDeclaration;
import com.github.javaparser.ast.body.Parameter;
import com.github.javaparser.ast.body.RecordDeclaration;
import com.github.javaparser.resolution.declarations.ResolvedMethodLikeDeclaration;
import java.util.ArrayList;
import java.util.List;

/**
 * Stable symbol keys: {@code package.Outer.Inner#method(type1,type2)} and {@code #<init>(...)} for constructors.
 * Generic arguments are erased so that {@code List<String>} and {@code List<Order>} map to {@code java.util.List}.
 */
public final class SymbolKeys {
    private SymbolKeys() {}

    public static String of(ResolvedMethodLikeDeclaration declaration, boolean constructor) {
        List<String> params = new ArrayList<>();
        for (int i = 0; i < declaration.getNumberOfParams(); i++) {
            params.add(erase(declaration.getParam(i).describeType()));
        }
        String name = constructor ? "<init>" : declaration.getName();
        return declaration.declaringType().getQualifiedName() + "#" + name + "(" + String.join(",", params) + ")";
    }

    /** Key of a record's canonical constructor. Throws when a component type cannot be resolved. */
    static String canonical(String typeName, RecordDeclaration record) {
        List<String> params = new ArrayList<>();
        for (Parameter p : record.getParameters()) params.add(erase(p.resolve().describeType()));
        return typeName + "#<init>(" + String.join(",", params) + ")";
    }

    /** The same with the source spelling of the component types. */
    static String canonicalFallback(String typeName, RecordDeclaration record) {
        return typeName + "#<init>(" + String.join(",", spelled(record.getParameters())) + ")";
    }

    /** Fallback when the declaration cannot be resolved: uses source spelling of parameter types. */
    public static String fallback(String typeName, CallableDeclaration<?> declaration, boolean constructor) {
        String name = constructor ? "<init>" : declaration.getNameAsString();
        return typeName + "#" + name + "(" + String.join(",", spelled(declaration.getParameters())) + ")";
    }

    private static List<String> spelled(List<Parameter> parameters) {
        return parameters.stream().map(p -> erase(p.getType().asString()) + (p.isVarArgs() ? "..." : "")).toList();
    }

    static String erase(String type) {
        StringBuilder out = new StringBuilder();
        int depth = 0;
        for (char c : type.toCharArray()) {
            if (c == '<') depth++;
            else if (c == '>') depth--;
            else if (depth == 0 && !Character.isWhitespace(c)) out.append(c);
        }
        return out.toString();
    }

    public static String className(String key) {
        int hash = key.indexOf('#');
        return hash < 0 ? key : key.substring(0, hash);
    }
}
