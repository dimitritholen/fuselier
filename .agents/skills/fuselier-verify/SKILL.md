---
name: fuselier-verify
description: Use to run, debug or review changed behavior and distinguish runtime evidence from assumptions.
---

# Verify changed behavior

1. State the acceptance criteria and highest-risk failure in the user's terms. For refactors, identify behavior to preserve. Keep unsettled decisions explicit. For tricky transitions, sketch the states and actions the user sees.
2. Identify the build and environment. Use the project's feature map, driver or test commands if available. Pick the shortest safe path that exercises the change and the failure most likely to matter.
3. Run that path within the permissions granted. Compare expected and observed results. On mismatch, inspect the relevant logs or debugger, isolate the cause and rerun after fixing it if in scope. In review, check that supplied evidence covers the same revision and scenario.
4. Report what ran, where, and what happened. Include the smallest useful evidence, such as a redacted output line or screenshot. A local run establishes only local behavior. Check the deployed revision and behavior before making a deployment claim.
5. If execution is blocked, give the exact blocker, run feasible narrower checks and label them separately. State which outcome remains unverified and what would confirm it. Never report a simulation or static inspection as a runtime pass.
6. For a release, review changed dependencies, permissions, migrations, compatibility, rollback and the production signal that would confirm success. Check actual deployment evidence when authorized. Turn incidents into focused regression checks and retire obsolete safeguards.
