# fuselier principles

These are paraphrases of Lauren Tan (Poteto). Times refer to the private transcripts, in minutes and seconds. A cites her answers, excluding the hosts' questions and commentary. B cites her talk.

- **A** — `Poteto's secret to quality AI Code.txt`
- **B** — `All Code Is Slop (Except Mine) — Lauren Tan, SpaceXSI.txt`

## Evidence and implementation

The [rules](AGENTS.md), [correction workflow](.agents/skills/fuselier-correct/SKILL.md) and [verification workflow](.agents/skills/fuselier-verify/SKILL.md) guide judgment. The optional [development checks](#agent-setup) can interrupt completion and the [commit checks](#commit-checks) can block Git. The last column and all mechanisms below are fuselier’s inferred implementation. Tan’s talks motivate the principles.

| ID | Principle | Evidence | Application in fuselier |
|---|---|---|---|
| P01 | Put architecture, types, lint and tests first. Layer verification and judgment on top. | B 02:03–03:23 | The hook requires approved, applicable tools to succeed. People choose the checks. |
| P02 | For each observed failure, consider eliminating the whole category. | A 01:14–01:20, B 09:12–09:19 | Git checks for conflict markers. Verified corrections can extend checks for duplicate JSON keys or Python syntax. People choose behavior regressions. |
| P03 | Code is memory. Remove bad examples that invite copying. | A 04:28–05:07, B 04:25–04:55, B 15:17–15:25 | Correction steps 1 and 3 |
| P04 | Constrain APIs whose correct use requires subtle judgment. | B 05:24–06:07 | Correction step 2. Specific API changes deferred until misuse is observed. |
| P05 | Make boundaries visible in paths and enforce them with lint. | A 14:38–16:09, B 06:11–06:54 | Approved lint or architecture tasks can block forbidden imports. Projects define the boundaries. |
| P06 | A small diff cannot justify a shortcut. | A 08:53–09:27 | Rules and correction step 3. The owner supplied the precise scope rule. |
| P07 | Minimize stale comments and unsolicited Markdown. An external issue can explain a constraint. | A 07:03–07:35, A 09:14–10:10 | Rules. The owner also permits type-carrying docblocks and required tool comments. |
| P08 | Evaluate rules and skills for overfitting and obsolete assumptions. | A 07:36–08:14, A 09:33–09:48 | Learn only a predefined folder rule, review it with `learned` and retire it with `forget`. Correction step 4 covers judgment. |
| P09 | Make lint errors point to the underlying fix. | B 08:55–09:08 | Show the triggering path, command, original diagnostics and retry. Rule authors explain the underlying fix. |
| P10 | Run and debug the changed behavior. | B 10:02–10:14 | Run selected tests on current or staged files. A failed completion check requests one correction and recheck. Verification steps 2–6 still require runtime evidence. |
| P11 | Describe features from the user's perspective and reuse verification tools. | B 10:14–10:47 | Verification steps 1–2. Building a feature map or driver is deferred. |
| P12 | Review evidence of behavior. | B 09:41–09:56 | Verification steps 3–5 |
| P13 | Experiment with property tests and formal methods for suitable invariants. | B 10:51–11:48 | Deferred until a stable, consequential invariant warrants it. No proof requirement. |
| P14 | Check the specification against intent and leave room for early exploration. | A 11:08–12:19 | Verification step 1 |
| P15 | Show complex state transitions from the user's point of view. | B 12:55–13:16 | Verification step 1, optional sketch |
| P16 | Strengthen verification before scaling automation. | B 15:08–16:03 | Review the commands first, try them on demand and block missing or failing selected tools. People judge coverage. |
| P17 | Under token limits, keep the process and reduce concurrency. | A 26:06–26:46 | Rules |


## Agent setup

Start with the [installer](README.md#get-started). Use a separate clone per OS. The wizard can add a Stop hook for each selected client after development approval. It remembers the entry under the clone’s registration and removes it only if unchanged. Review conflicts manually. Remove unused entries before disabling checks. Use one trigger per client and runner.

For manual setup, run the trusted checkout’s `checks.py` from the project root using Python 3.11+ in isolated mode, for example `python3 -I -S "/path to fuselier/checks.py" status`. In PowerShell use `python -I -S 'C:\path to fuselier\checks.py' status`. Replace `status` with the action you need.

- `global` sets the default level and `level` sets or clears the clone override. Use `commands` to review session controls and `start claude` or `start codex` to launch a session. Plain CLI sessions skip the banner and temporary controls.
- `enable` installs the commit hook. Use `manual` for on-demand checks or an existing hook. Add `--dev` to either for development checks and the manual hook instructions. Review and merge only the new entry once. Run `check` for staged changes or `work` for current edits.
- For a standalone tool scan, from the fuselier clone's own folder, use `sh install.sh --tools "/path to project"` or `.\install.ps1 --tools 'C:\path to project'`. Review package commands before installing. The wizard can offer system packages through WinGet, apt-get or Homebrew. It previews commands and checks versions after installation. You may need to refresh PATH and rerun setup.
- [Claude Code](https://code.claude.com/docs/en/hooks) uses `~/.claude/settings.json`. [Local Codex](https://developers.openai.com/codex/hooks/) uses `~/.codex/hooks.json`. Append the printed array element to `hooks.Stop` or use the complete object for a new file. Honor profile overrides, restart and review hook trust in the client.
- [Antigravity](https://antigravity.google/docs/hooks/) uses the named entry in `~/.gemini/config/hooks.json`. fuselier acts on idle Stop events and skips cancellation and error exits.
- [Pi](https://docs.pi.dev/latest/extensions) loads the printed `pi -e` extension for that session. Use a version with `agent_before_settle`. Stop launching with the extension to disconnect it.
- Orca follows its agent where that host loads the hook. For [OpenCode](https://opencode.ai/docs/build/plugins/server/) or any host without these events, run `watch` in a foreground terminal. Use one trigger at a time.

Guided pauses automatic triggers. Balanced reports failures without requesting another turn. In Strict, the Stop handlers request one continuation with up to 4,000 characters of diagnostics. They keep one local failure fingerprint to skip an unchanged retry. Pi adds a message before settling. The next completion attempt rechecks edits. Another failure ends automatic retry and is reported to the host. A client can ignore hooks or time out. Diagnostics may reach the model, so keep secrets out of check output. A correction is never guaranteed.

`work` compares current tracked and nonignored new files with HEAD, including deletions and both sides of moves. It checks changed text files for conflict marker lines. The foreground watcher starts with this comparison and then checks saved batches after a short pause. It polls once a second. After a watch failure use `work` to confirm all outstanding edits. Development commands share an 80-second budget. A changed manifest or check setting follows the rule for configuration changes below, judged on the working files. Development runs use the resulting checks but leave the approval alone. The commit records it. Tests run on a temporary copy. Checks can still access your machine.

## Repair and learning

These independent options are fuselier’s implementation of P02, P08 and P09. Include the ones you want each time you review setup.

```sh
python3 -I -S "$HOME/fuselier/checks.py" enable --dev --format gofmt shop --learn-json
```

**Repair** runs during development only. Repeat `--format TOOL DIR` for each source directory. Use an installed `gofmt` for Go or `--format shfmt scripts` for POSIX shell (`shfmt -ln posix`). Approval pins the executable path and hash. Only changed `.go` or `.sh` files directly in that directory qualify. Formatting covers the whole file. Common test names are skipped. Choose directories without custom tests or generated code. fuselier rejects unstable output or changes beyond whitespace. For Python, `--fix-python shop/filter.py` trims trailing spaces and tabs on changed lines of one file only if the syntax tree stays identical.

An approved project check must cover each repair. fuselier tests proposals in a temporary copy first. If checks fail, your files stay untouched. It then replaces each file once and reruns checks on a fresh copy. Detected races stop the run. There is no batch rollback if a later replacement or recheck fails. Avoid concurrent editors and special file metadata. Hard links to Git’s private directory must work. After an interruption inspect `fuselier-repair-*/original` there. Commit checks never edit files.

**Learning** starts on changed files covered by approved development commands. A translation test might accept two labels for the same “Buy” button key in `labels/en.json`. With `--learn-json`, fuselier catches the duplicate. After two distinct bad versions, each corrected in the affected file and followed by passing checks, fuselier also checks changed `labels/fr.json` and other JSON siblings, even without a matching command. This includes staged blobs. Use UTF-8 JSON. Recognized configuration files are excluded. Parse errors stop verification without earning credit. `--learn-python` applies the same process to UTF-8 Python syntax.

Retries and command output never teach rules or authorize commands. Use `learned` to inspect counts and `forget` to reset. fuselier stores hashes of paths and failures for up to 64 folder and file type pairs per clone, with one pending incident per pair. Rerunning setup with a different approval clears history. Automatic approval of your own manifest change keeps it. To turn learning off, repeat setup without a learning option. `disable` removes both.

## Commit checks

Run setup from the project root using a trusted local copy of [checks.py](checks.py). Use a separate clone for each operating system. Check approval reads the index as data. It never invokes a package manager, runs Make or imports the project. Skip suggested numbers with spaces between them. To add a check, enter a JSON array such as `["api","*.py","python","-m","mypy","."]`. The first two values select a directory and a case-sensitive file pattern relative to it (`*` includes subdirectories). The rest are the executable and arguments. Press Enter to finish and review before typing `yes`.

### Which commands run

[Git’s pre-commit hook](https://git-scm.com/docs/githooks#_pre_commit) and `check` use the active index. [Git diff --cached --check](https://git-scm.com/docs/git-diff#Documentation/git-diff.txt---check) checks new lines for conflict markers and whitespace errors, accepting CRLF. fuselier matches additions, edits, deletions and both sides of renames to the nearest directory with a recognized manifest or tool config. A deleted file can still trigger package tests. Each matching command runs once per directory.

- **JavaScript** — fuselier looks for `lint`, `typecheck`, `type-check`, `architecture`, `test:architecture` and `test` scripts in `package.json`. It uses npm, pnpm, Yarn or Bun when `packageManager` or a lockfile identifies one manager. It can inherit that choice from the nearest parent package with a matching `workspaces` entry such as `apps/*`. Ambiguous or absent choices need manual review. JS, TS, Vue, Svelte, CSS, JSON and package settings trigger package scripts. ESLint config selects lint and Jest or Vitest config selects test.
- **Python** — A Ruff section in `pyproject.toml`, `ruff.toml` or `.ruff.toml` selects Ruff on changed, surviving `.py` and `.pyi` files. A Ruff configuration change checks all Python files in that project. A pytest section, `pytest.ini` or `pytest.toml` selects the project’s pytest suite for Python and related settings changes.
- **Go** — With `go.mod`, test each touched Go package that still has Go files. A module or checksum change affects every package in that module.
- **Make and docs** — A literal single target in `Makefile` matching a script name above can check non-document changes. An equivalent selected JS script takes precedence on JS files. Markdown, MDX, reStructuredText, AsciiDoc and text changes select docs tasks (`docs-lint` in Make or JS, also `lint:docs` or `docs:lint` in JS). Manual patterns apply independently.

fuselier does not infer a dependency graph, expand arbitrary workspace syntax or narrow a package’s own test command. Check dependents separately. No applicable project command means only the built-in check ran. Success means the commands exited successfully. Inspect their output for skipped or missing tests.

### Trust, updates and removal

- Use trusted local Git metadata and a trusted PATH. Project commands run with your permissions, including any code, plugins and lifecycle scripts they invoke. Review those before approval. The temporary directory is **not a sandbox**. The tool wizard offers dependency installation. The check runner exports raw staged files without Git filters, ignored dependencies or Git metadata. Project commands stop on symlinks or submodules. Use tools available outside the checkout.
- `enable` installs a launcher at the default Git hook location and stores a copy of the runner and approvals under `~/.fuselier/<clone identifier>/`. Existing pre-commit hooks and custom hook paths stop setup. The wizard offers manual setup in that case. For coexistence use `manual`, then call the printed absolute launcher path from your existing hook after its own checks, for this clone only. Quote the path and propagate its exit status. Remove that call yourself before `disable`. No global Git settings change.
- A change to a recognized manifest, lockfile or tracked check configuration never blocks a commit by itself. fuselier judges each changed file on its own. It treats a file as your own change when it is an uncommitted edit, staged or not, to a version fuselier approved before or saw as your edit, made while no merge, rebase, cherry-pick, revert or `git am` is in progress, and HEAD did not just move back from a commit with an unapproved version of it, as after `git reset` following a pull. After such a reset the file waits even if you then edit it. This is a heuristic, not proof of origin: content you copy in by other means, such as `git stash pop` or a checkout of a single file, counts as your edit, and the reset evidence ends once you commit on top of the reset or reset again. For your own files fuselier selects checks the way setup would, with the approved version of any waiting file. It keeps your manual checks, repairs and learning, and targets or scripts you skipped at setup stay skipped by name, even when you edit their file, until you change them in setup. It updates the approval and prints one line naming any new check. It never installs tools. Other files wait for review. These include a pull, a merge, a checkout of another branch, or an edit to a file that arrived that way. Your own change also waits if approving it would drop a check, if it needs a tool that is not installed, or if fuselier cannot parse it. The previously approved checks still run, except a check that approving would drop, a check that needs the missing tool, and checks whose commands come from a waiting `Makefile` or `package.json`. The line names them. Files that came from elsewhere or cannot be parsed are replaced by their approved version in the check snapshot, and such new files are left out, so a pulled `conftest.py`, `.npmrc` or sub-`Makefile` does not run. An approved file may not fit the pulled code; a check that fails for that reason stops the commit and names the review command. Restored and left-out configuration is not used for learning. One line names the waiting files and the command that reviews them: the one-liner, or your clone's installer. A change you or your agent make locally adds no new risk: that agent could already run `make` itself. A file that came from elsewhere stays unapproved even after you edit it. Changes to ordinary code called by those tasks remain trusted, including local modules that configuration imports. Use the same procedure after reviewing a new fuselier version. The profile installer’s release tags never update executable hooks.
- Run one setup or removal at a time. `disable` removes the owned launcher, runner and approval file. If files are changed, missing or linked, inspect the reported paths before retrying. Git clients that skip hooks, a later hook path override and `--no-verify` can bypass enforcement. Run required checks in CI too.

To update, rerun the one-liner, or update the checkout and rerun its installer from the clone's own folder.

To remove setup, first remove your own calls to the fuselier launcher from any existing hook. Then, in each project, rerun the one-liner, choose **4 Customize**, leave profiles blank, choose **1 Continue** and enter **1 3**. In **Session controls**, select the clients and **Remove selected controls instead of installing**. You only need to do this once. Enter the project folder. In **Project setup**, enter **4 5**: choose **Remove unchanged wizard entries** for the completion hooks, then type `yes` for **Remove project checks**. Before it asks, it lists what it removes, from the same list `disable` uses: the project's commit hook or on-demand launcher, the runner copy, the approval, and the learning history, the Pi extension and the last failed check marker where present. It refuses while a Claude Code or Codex hook entry still runs the project's runner, and names the settings file. Remove an entry you added yourself by hand. If only a completion hook receipt is left, it names the receipt. Delete it yourself once you have removed its entry. With a clone, its `checks.py` `disable` and `commands remove` do the same.

Last, remove the profiles with `curl -fsSL https://raw.githubusercontent.com/dimitritholen/fuselier/main/install.sh | sh -s -- --uninstall`, or `& ([scriptblock]::Create((irm https://raw.githubusercontent.com/dimitritholen/fuselier/main/install.ps1))) --uninstall` in PowerShell. From the fuselier clone's own folder, `sh uninstall.sh` or `.\uninstall.ps1` does the same. Preferences and downloaded tools remain.

For CI or review, run `python3 -I -S /trusted/checks.py audit "$BASE" "$TIP"` with two full commit IDs available locally. Use a trusted runner, Git installation and repository metadata. This noninteractive Git diff check reports conflict markers and whitespace errors without launching project commands. It provides no evidence of functional correctness, security or deployment readiness. Configure those gates separately.
