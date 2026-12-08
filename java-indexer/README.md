# java-indexer

CLI that parses a Java source snapshot with JavaParser 3.28 + Symbol Solver and writes a
`JavaIndexArtifactV1` (`contracts/java-index-artifact-v1.schema.json`).

```bash
mvn -B -pl java-indexer package
java -jar java-indexer/target/java-indexer.jar --root <snapshot-dir> --out index.json \
     [--max-files 5000] [--max-file-bytes 1000000] [--max-total-bytes 50000000]
```

Exit codes: `0` written (check `complete`), `2` usage error, `3` I/O/indexing failure. Only error class names
are printed; parser messages are never echoed because they quote source text.

- Symbol keys: `pkg.Outer.Inner#method(java.util.List,int)`, constructors `#<init>(...)`, generics erased.
- `bodyHash`: SHA-256 of the comment-free pretty-printed declaration (formatting-only edits do not change it).
- Calls: `RESOLVED` to project symbols, `TYPE_LEVEL` when only the receiver type resolves, `UNRESOLVED` with
  the exception class otherwise; calls into libraries are only counted.
- Also emits Spring MVC endpoints (direct annotations only) and same-name/arity overrides of project supertypes.

Design and limits: `docs/adr/0003-java-indexer-cli-and-symbol-diff.md`. It never builds or runs the code it reads.
