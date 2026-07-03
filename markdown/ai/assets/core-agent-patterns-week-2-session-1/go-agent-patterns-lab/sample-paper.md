# SketchFlow: A Paper To Code Agent

## Abstract

SketchFlow turns a short system design paper into a runnable service skeleton. The agent reads the paper, extracts the API surface, writes a plan, asks for human approval before writing code, then emits a minimal Go HTTP service.

## API Claim

The first prototype should expose `POST /convert`.

The request body is plain text containing a design note.

The response is JSON with three fields:

- `title`: a short name inferred from the design note
- `components`: a list of detected system components
- `risks`: a list of implementation risks the generated code did not solve

## Design Constraint

The prototype must not overwrite existing generated code without approval. It should write its plan before it writes source files so a reviewer can inspect intent.

## Evaluation

The first evaluation is intentionally small:

1. The generated Go file compiles.
2. The service exposes the expected route.
3. The README states what the prototype does not solve.
