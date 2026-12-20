<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/fuselier-logo-on-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="assets/fuselier-logo-on-light.svg">
    <img alt="fuselier" src="assets/fuselier-logo-on-light.svg" width="360">
  </picture>
</p>

**Spend less time asking your coding agent, “Did you test that?”**

fuselier helps Claude Code and Codex CLI test the change you asked for, show what worked and flag what’s still untested.

Imagine asking **“Export the filtered orders to CSV.”** The filter works. But without quotes around `Acme, Inc.`, the comma pushes `Inc.` into the **Total** column.

fuselier prompts the agent to check what could break for the person opening the file. With optional checks enabled, fuselier can run an existing CSV test you’ve approved as the agent finishes. Suppose the test catches the split name. Here’s what you might see after the agent fixes the quoting and reruns the test.

> **Verified locally** — The export test passed. Only matching orders appeared. `Acme, Inc.` stayed in one field and the total lined up.
>
> **Still unchecked** — Opening the file in Excel.

## Get started

With Git and Claude Code or Codex CLI installed, open a terminal in your project folder and paste one line.

On macOS, Linux or WSL:

```sh
curl -fsSL https://raw.githubusercontent.com/dimitritholen/fuselier/main/install.sh | sh
```

In PowerShell on Windows:

```powershell
irm https://raw.githubusercontent.com/dimitritholen/fuselier/main/install.ps1 | iex
```

The command downloads fuselier from GitHub into a temporary folder, shows one summary and asks once before it changes anything. The temporary folder is removed when setup ends.

Or [clone fuselier](https://github.com/dimitritholen/fuselier), open a terminal in the clone's own folder and run `sh install.sh`, or `.\install.ps1` in PowerShell with local scripts allowed. Run these two only there: in a project folder they can start that project's own `install.sh` or `install.ps1`.

Run it from your project folder, or enter the project path when asked. Press **Enter** to keep the Balanced level. One summary lists the agents found, the level, the project, the tools to install and every file it will write. Press **Enter** to apply. Leave the project empty for just the [coding guidance](AGENTS.md) and two skills.

The last screen lists anything left for you as commands to copy, such as installing Python or adding fuselier to your own pre-commit hook.

Restart `claude` or `codex` in your project. Try asking **“Use fuselier-verify on my latest change. What could break for a user, and what can you check here?”**

[**fuselier-verify**](.agents/skills/fuselier-verify/SKILL.md) guides the agent through a focused check and asks it to report gaps. [**fuselier-correct**](.agents/skills/fuselier-correct/SKILL.md) asks it to trace a mistake to its cause and retest both the failure and a normal case.

## Updating

Each project clone keeps its own copy of the fuselier check runner. Updating fuselier does not change projects that are already set up: they keep running the old copy. To update, run the one-liner again inside each project clone, or update your fuselier clone and run its installer from the clone's own folder, and press **Enter** to apply. The one-liner always downloads the latest fuselier. Linked worktrees share their clone's setup. Check that the summary lists the checks you expect for that project.

If the summary says it keeps the existing approval, setup leaves the old runner in place. This happens when replacing the approval would drop something, such as a check you added yourself or learning history. To get the new runner, open [Customize](#customize), leave profiles blank and choose **1 Continue**, **3 Project setup**, your project folder and **3 Choose checks and timing**. Then choose your checks, repairs and learning again, including any check you added yourself. Learning history starts over.

## Levels and checks

Project checks need Python 3.11+. If it is missing, the summary offers to install it, and the system package manager may ask for an administrator password.

- **Guided** gives guidance and on-demand checks. No hooks.
- **Balanced**, the default, runs the approved checks before each commit and while you work. It warns at completion and blocks failed commits.
- **Strict** also asks the agent to fix or report a failure and retry once.

The installer finds the project's tests and linters, installs missing required tools and connects completion hooks for Claude Code and Codex. It keeps an existing pre-commit hook or custom hooks path and prints the line to add to your own hook. The project inherits the global level. Completion hooks reformat the client's settings file and leave other entries in place. Restart the client and review its hook permissions.

When you or your agent later add a `Makefile` target or a `package.json` script, the next commit usually approves and runs it. fuselier prints one line, such as `fuselier: approved new checks from your Makefile change: make -f Makefile test`. A failing check still blocks the commit, but the change itself never does. Some changes wait for review instead: a file that is not your own edit of a version you reviewed, such as one that arrived with a pull, merge or other recorded Git operation, including a pulled deletion (fuselier reads Git state and the HEAD reflog, so content brought in by `git stash pop`, `git cherry-pick -n` or a single-file checkout counts as your own edit), a change that would drop an approved check, a change that needs a tool that is not installed (approved on the next check once the tool is on PATH), and a file fuselier cannot read. The approved checks still run. A waiting file is replaced by its last approved version in the check snapshot, or left out if it is new, so approved checks keep running from the approved version and nothing only the waiting version defines runs. A check your own change would drop and a check that needs the missing tool are skipped until review, and the line names them. If a check then fails because that approved file no longer fits the pulled code, the commit stops and the line points to the review command. One line names the waiting files and what to do: run the review command, or, for a file fuselier cannot read, fix it and commit again. Only versions you saw count as reviewed: a version shown at setup, the absence of a file you add at setup, and your own edits. A version at HEAD that setup did not show, such as an upstream Makefile under your staged draft, keeps waiting, also after a setup that approved deleting or replacing it. An edit to a file you approved at setup stays your own after unrelated pulls and commits. If you edit an approved replacement while HEAD still holds an unreviewed version, the approved replacement runs and your edit waits. A target or script you skipped at setup stays skipped until you change it in setup. An approved check whose tool is missing, with its script unchanged, still runs and fails.

## Customize

From your project, rerun the one-liner and choose **4 Customize** on the first screen for the full menus. Only from the fuselier clone's own folder, run `sh install.sh --customize` or `.\install.ps1 --customize`. Codex skills are also visible to Pi, Antigravity and OpenCode. OpenCode can read Claude skills and falls back to Claude rules without its own.

- **Profiles** for Google Antigravity, Pi, OpenCode and Orca mode, next to Claude Code and Codex.
- **Global level** and **Project setup** set a level per clone and its linked worktrees, and review optional tools.
- **Choose checks and timing** lets you pick tests and linters for manual, commit or development checks, and add your own check command. Commit checks see staged changes. Development checks see current edits. You can separately opt into [limited repairs and learning from verified fixes](PRINCIPLES.md#repair-and-learning).
- **Completion hooks** connect or remove development checks for each client. Rerun to remove unchanged hooks added by the wizard.

Trust the clone, **all linked worktrees**, Git and your PATH before enabling checks. Review scripts and plugins. They run with your permissions, even in a temporary copy. Keep secrets out of diagnostics that may reach the model. Clients can skip hooks or time out. Keep required checks in CI.

## Session controls

In Customize, leave profiles blank, choose **1 Continue** and enter **1 4** to select **Session controls** and **Launch a session** together. Pick the clients you want controls for, review the files and confirm. Enter your Git project folder, choose one client and confirm the launch.

Next time, open [Customize](#customize), leave profiles blank, choose **1 Continue** and then **4 Launch a session**. You can still start your agent as usual without temporary controls.

Try `/fuselier strict` in Claude Code or `$fuselier strict` in Codex for one session. Use `reset` in place of `strict` to follow the project level again. Codex may use a model turn and ask for shell permission.

If you set up from a clone, keep it. See [other clients and manual setup](PRINCIPLES.md#agent-setup), [which checks run](PRINCIPLES.md#which-commands-run) and [updates and removal](PRINCIPLES.md#trust-updates-and-removal).

Lauren Tan (Poteto) inspired the [principles](PRINCIPLES.md). The installer, skills, check levels and hooks are fuselier’s implementation.
