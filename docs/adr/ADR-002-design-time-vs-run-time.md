# ADR-002: Separate design time and run time

## Status

Accepted

## Context

If the run-time agent can edit its own spec, behaviour can drift between runs and the approval preview no longer matches what executes.

## Decision

Design time produces a versioned, immutable `AgentSpec`. Run time pins a `spec_version` and only executes it. The spec is the only object crossing the boundary.

## Consequences

- Positive: approval previews are reproducible; run traces can be replayed; changes are explicit.
- Negative: editing a running agent requires a new spec version and re-validation.
- Enforcement: run creation rejects specs without a validated published version; trace records `spec_version`.
