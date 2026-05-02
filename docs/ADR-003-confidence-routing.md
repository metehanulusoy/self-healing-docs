# ADR-003: Two thresholds (auto-fix + flag), not a single binary cutoff

**Status:** Accepted

## Context

When the verifier returns a confidence score in `[0, 1]`, we have to decide how to act on it. Two design choices:

1. One threshold: above → auto-fix PR; below → silent skip.
2. Two thresholds: above the upper → auto-fix PR; between the two → flag for human review; below the lower → skip.

## Decision

Two thresholds. Defaults: auto-fix at `0.85`, flag at `0.55`.

## Consequences

**Why this is right:**

- **Documentation rot is asymmetric.** A false-positive auto-fix PR is noisy (a human has to revert), but it never hides a real problem. A *missed* stale section, on the other hand, silently lies to readers. The middle band (0.55–0.85) is exactly the population where the verifier suspects something's wrong but doesn't trust itself enough to commit a rewrite. Flagging that to humans recovers the asymmetric upside without paying the noise cost.
- **The single-threshold trade-off is bad either way.** Set the cutoff high (e.g. 0.9): you miss everything between 0.55 and 0.9, which is where the most useful judgments live. Set it low (e.g. 0.5): you spam PRs with low-quality rewrites. Two thresholds give you both behaviors at once.
- **Both knobs are configurable per repo.** Teams that want fewer auto-PRs raise the upper threshold; teams that don't want flags at all set the lower threshold to `1.0`, effectively disabling them.

**Trade-offs:**

- Two numbers means two things to explain. We mitigate by documenting them once in the README and having `Settings._check_thresholds()` reject configurations where `auto_fix < flag`.
- The flagged-PR comment is single-anchor (re-runs update one comment in place rather than appending). That's intentional; a chatty comment thread is what makes "self-healing-docs" feel like noise.

## Alternatives considered

- **Single-threshold with adjustable strictness "level" presets.** We dismissed this because the two-axis decision (auto-fix vs flag) is genuinely two-axis; collapsing them into one preset hides the more useful knob.
- **Per-section configuration overrides.** Reasonable in mature setups; v0 gets one global setting, with the door open for `.healdocs.yml` per-repo overrides if requested.

## Revisit if

- Teams systematically push one threshold to `0.0` or `1.0`. That's the signal that the dual-threshold design is more complexity than the user wants.
- A user reports that the flagged-PR comment is unread or ignored at scale. At that point we'd consider escalating flagged proposals to opt-in `CHANGES_REQUESTED` reviews.
