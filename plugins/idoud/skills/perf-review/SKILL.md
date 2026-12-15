---
name: perf-review
description: >-
  Review hot-path or data-access code for N+1 queries, unbounded loops, and
  unnecessary allocations. Use when the PR touches a path already labeled
  hot, a database or cache access layer, or when the user asks for a
  performance review. Do not run on docs-only, CSS-only, or config-only
  changes, and do not suggest optimizing code with no evidence it is hot.
model: sonnet
---

# Performance review

## Always check

- Database or API calls inside a loop that could be batched into one call
- Unbounded queries or lists on user-controlled input (missing `LIMIT`, pagination, or a page-size cap)
- Algorithmic complexity that becomes quadratic or worse on realistic input sizes, not just worst-case theory
- Repeated work the surrounding code already caches elsewhere (check for an existing cache before suggesting a new one)
- Synchronous I/O added to a path the codebase otherwise keeps async or non-blocking

## Do not report

- Micro-optimizations (loop unrolling, minor allocation counts) without a measured or clearly reachable hot path
- Rewrites that trade correctness or readability for a speedup nobody asked for
- Anything a profiler or benchmark in the repo already covers — point at the existing benchmark instead of re-deriving the same finding

## Process

1. Identify changed code on request-serving or batch-processing paths.
2. For each database/network/file call, check whether it runs inside a loop bounded by user input.
3. Estimate the growth: constant, linear, or worse, as input size grows.
4. Report only issues that are reachable with realistic input, with a one-line fix suggestion (batch, cache, paginate, index).

## Output

Each finding: `file:line — the operation — why it scales badly — suggested fix`. If nothing scales badly, say so in one sentence; do not manufacture a nit.
