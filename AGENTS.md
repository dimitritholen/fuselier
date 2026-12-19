<!-- fuselier:start -->
## fuselier coding rules (v3)

- For a feature, name the user outcome and a failure that matters. For a refactor, identify what must stay true. For a bug, reproduce it first. Prefer the smallest correct design. Never preserve a flawed abstraction or add a workaround to keep a diff small. Fix the cause and avoid unrelated changes.
- Prefer architecture, types, lint and focused tests to more instructions. Reserve prose for judgment. Avoid unsolicited Markdown and inline comments. Allow type-carrying docblocks, tool-required comments and relevant links to external upstream issues.
- For a correction, use `fuselier-correct`. To verify or review changed behavior, use `fuselier-verify`. If skill discovery is unavailable, including in an Orca worker, read the matching `<name>/SKILL.md` in the active agent's user or project skills directory.
- Treat diagnostics as evidence. Correct the cause and recheck the current change. Never bypass a failure by weakening a test, expanding trust or changing approvals. Report missing coverage. Under token pressure, reduce parallel work and keep the checks.
<!-- fuselier:end -->
