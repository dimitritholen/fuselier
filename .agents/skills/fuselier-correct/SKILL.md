---
name: fuselier-correct
description: Use when fixing a bug, responding to a correction or revising a rule after a failure.
---

# Correct the cause

1. Compare the observed failure with the intended behavior. Reproduce it where possible. Trace the first decision that permits the bad state and check nearby callers for the same mistake.
2. Ask what would eliminate this class of failure. Prefer making misuse impossible through the existing design or types. For subtle APIs, narrow the allowed use. For misplaced dependencies, look for a path convention and an existing import check. If changing a diagnostic, name the violated boundary and the supported fix.
3. Fix the cause and replace misleading examples in scope. Reject a shorter patch that only masks the symptom. If broader prevention exceeds the request, name the remaining risk without silently expanding scope.
4. Exercise the original failure and a legitimate neighboring case. Prefer extending a focused test. For a rule or skill, try both cases against the proposed guidance. Narrow overbroad wording and retire stale assumptions in scope. Add prose only for judgment that checks cannot express.
5. For changed runtime behavior, use `fuselier-verify`. Report the cause, fix, checks and any remaining gap.
