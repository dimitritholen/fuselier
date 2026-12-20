import hashlib
import json
import locale
import os
import re
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest

ANSI_PIPE = ("import runpy, sys\n"
             "sys.stdin.reconfigure(encoding='cp1252', errors='surrogateescape')\n"
             "sys.stdout.reconfigure(encoding='cp1252', errors='surrogateescape')\n"
             "sys.stderr.reconfigure(encoding='cp1252', errors='backslashreplace')\n"
             "sys.argv = sys.argv[1:]\n"
             "runpy.run_path(sys.argv[0], run_name='__main__')\n")
STUB_CHECKS = """for shell in shells:
    subprocess.run([*shell, 'fuselier strict'])
def code(shell, command):
    if 'powershell' in shell[0].lower() or 'pwsh' in shell[0].lower():
        command += '; exit $LASTEXITCODE'
    return subprocess.run([*shell, command], capture_output=True).returncode
level = os.path.join(os.path.expanduser('~'), '.fuselier', 'level')
for shell in shells:
    print('code ok', shell[0], code(shell, 'fuselier status'), flush=True)
    print('code flag', shell[0], code(shell, 'fuselier --no-such-flag'), flush=True)
with open(level, 'w') as stream:
    stream.write('Bogus')
for shell in shells:
    print('code fail', shell[0], code(shell, 'fuselier status'), flush=True)
os.remove(level)
if os.name == 'nt':
    folder = os.environ['PATH'].split(os.pathsep)[0]
    data = [open(os.path.join(folder, name), 'rb').read() for name in ('fuselier', 'fuselier.cmd')]
    print('launchers ascii', all(max(item) < 128 for item in data), flush=True)
    for drop in (['FUSELIER_RUNNER'], ['FUSELIER_PYTHON'], ['FUSELIER_RUNNER', 'FUSELIER_PYTHON']):
        env = {key: value for key, value in os.environ.items() if key not in drop}
        for shell in shells:
            result = subprocess.run([*shell, 'fuselier status'], env=env, capture_output=True, text=True, errors='replace')
            text = result.stdout + result.stderr
            print('missing', '+'.join(drop), shell[0], 'failed' if result.returncode else 'exit-0',
                  'lost-message' if 'lost FUSELIER_PYTHON or FUSELIER_RUNNER' in text else 'no-message', flush=True)
            print(ascii(text.strip()), flush=True)
"""
NON_ASCII = "caf\u00e9 \u0394 \u6771\u4eac"


def piped(*args):
    if os.name == "nt":
        return [sys.executable, "-I", "-S", *map(str, args)]
    return [sys.executable, "-I", "-S", "-c", ANSI_PIPE, *map(str, args)]


class Checks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="fuselier test ")
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        self.root = home / "repo"
        self.root.mkdir()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(HOME=str(home), USERPROFILE=str(home), XDG_CONFIG_HOME=str(home),
                        GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, LOG=str(home / "log"))
        self.tool = home / "checks.py"
        self.tool.write_bytes(Path(__file__).with_name("checks.py").read_bytes())
        self.git("init", "-q")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.invalid")
        self.hook = self.root / ".git/hooks/pre-commit"

    def call(self, *args, answer="", ok=True):
        result = subprocess.run(args, input=answer, cwd=self.root, env=self.env, text=True, encoding="utf-8",
                                errors="replace", stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.assertEqual(result.returncode == 0, ok, result.stdout)
        return result.stdout

    def git(self, *args, **kwargs):
        return self.call("git", *args, **kwargs)

    def cli(self, *args, **kwargs):
        return self.call(sys.executable, "-I", "-S", self.tool, *args, **kwargs)

    def stage(self, name, text):
        path = self.root / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(text, encoding="utf-8")
        self.git("add", name)
        return path

    def wizard(self, answer="", ok=True):
        return self.call(sys.executable, "-I", "-S", "-B", Path(__file__).resolve().with_name("tools.py"),
                         self.root, answer=answer, ok=ok)

    def test_guided_hooks(self):
        home = self.root.parent
        claude = home / "my claude"
        codex = home / "my codex"
        self.env.update(CLAUDE_CONFIG_DIR=str(claude), CODEX_HOME=str(codex))
        claude.mkdir()
        codex.mkdir()
        settings, hooks = claude / "settings.json", codex / "hooks.json"
        existing = {"theme": "dark", "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "echo user"}]}]}}
        settings.write_text(json.dumps(existing))
        hooks.write_text('{"hooks": {}, "hooks": {}}')
        self.hook.write_bytes(b"#!/bin/sh\nexit 3\n")
        self.stage("Makefile", "test:\n\texit 1\n")

        def setup(answers):
            return self.call(sys.executable, "-I", "-S", "-B", Path(__file__).resolve().with_name("tools.py"),
                             answer=f"3\n{self.root}\n" + answers)

        report = setup("3 4\n1 2\n\n2\n\n\nyes\n1\n1 2\nyes\nyes\n")
        self.assertIn("duplicate settings keys", report)
        self.assertEqual(hooks.read_text(), '{"hooks": {}, "hooks": {}}')
        self.assertEqual(self.hook.read_bytes(), b"#!/bin/sh\nexit 3\n")
        approval = json.loads(next(home.glob(".fuselier/*/approved.json")).read_bytes())
        self.assertTrue(approval["manual"] and approval["dev"])
        self.assertEqual(approval["learn"], [".json"])
        installed = json.loads(settings.read_bytes())
        self.assertEqual(installed["hooks"]["Stop"][:-1], existing["hooks"]["Stop"])
        hooks.write_text(json.dumps(installed))
        self.assertEqual(setup("4\n1\n1 2\n").count("Already present"), 2)
        edited = settings.read_bytes().replace(b'"timeout": 120', b'"timeout": 10')
        settings.write_bytes(edited)
        setup("4\n2\n1 2\nyes\nyes\n")
        self.assertEqual(settings.read_bytes(), edited)
        self.assertEqual(json.loads(hooks.read_bytes()), installed)
        settings.write_text(json.dumps(installed))
        setup("4\n2\n1\nyes\n")
        self.assertEqual(json.loads(settings.read_bytes()), existing)

    def test_guided_system_offer(self):
        home = self.root.parent
        self.stage("go.mod", "module example")
        manager = home / ("winget.exe" if os.name == "nt" else "brew" if sys.platform == "darwin" else "apt-get")
        manager.write_bytes(b'#!/bin/sh\necho unexpected > "$LOG"\n')
        manager.chmod(0o700)
        if sys.platform == "linux" and os.geteuid():
            (home / "sudo").write_bytes(b'#!/bin/sh\necho unexpected > "$LOG"\n')
            (home / "sudo").chmod(0o700)
        path = str(home)
        if os.name == "nt":
            path += os.pathsep + str(Path(shutil.which("git")).parent)
        else:
            (home / "git").symlink_to(shutil.which("git"))
        self.env.update(PATH=path,
                        CLAUDE_CONFIG_DIR=str(home / "my claude"))
        report = self.call(sys.executable, "-I", "-S", "-B", Path(__file__).resolve().with_name("tools.py"),
                           answer=f"1 3 4\n1 2\nyes\n{self.root}\n1\n1\nno\n")
        self.assertIn(str(manager), report)
        self.assertIn("Installs skipped", report)
        self.assertFalse(Path(self.env["LOG"]).exists())
        self.assertIn("Ready for claude, codex", report)
        self.assertIn("Session skipped", report)
        self.assertNotIn("checks.py", report)

    def test_workspace_tools(self):
        home = self.root.parent
        self.stage("package.json", '{"workspaces":["apps/*"]}')
        self.stage("package-lock.json", '{"packages":{"node_modules/eslint":{"version":"9.1.2"}}}')
        manifest = self.stage("apps/a/package.json", json.dumps({
            "scripts": {"lint": "eslint .", "postinstall": "exit 12"},
            "devDependencies": {"eslint": "^9.1.0"}}))
        manifest.write_text("unstaged edit")
        for name in ("node", "npm"):
            tool = home / (name + ".cmd" if os.name == "nt" else name)
            tool.write_bytes(b'@if "%1"=="run" (eslint --version & exit /b)\r\n'
                             b'@mkdir node_modules\\.bin\r\n@echo @echo lint ^> "%LOG%" > node_modules\\.bin\\eslint.cmd\r\n'
                             if os.name == "nt" else
                             b'#!/bin/sh\nif [ "$1" = run ]; then exec eslint --version; fi\n'
                             b'mkdir -p node_modules/.bin\nprintf \'#!/bin/sh\\necho lint > "$LOG"\\n\' > node_modules/.bin/eslint\n'
                             b'chmod +x node_modules/.bin/eslint\n')
            tool.chmod(0o700)
        self.env["PATH"] = str(home) + os.pathsep + str(Path(shutil.which("git")).parent)
        preview = self.wizard("1\nno\n")
        self.assertIn("eslint@9.1.2", preview)
        self.assertIn("--ignore-scripts", preview)
        self.assertIn("Optional JS/TS test", preview)
        self.assertFalse((home / ".fuselier").exists())
        self.wizard("1\nyes\n")
        self.assertNotIn("1. Required by lint", self.wizard())
        self.assertEqual(manifest.read_text(), "unstaged edit")
        self.assertFalse(self.hook.exists())
        self.cli("manual", answer="\n\nyes\n")
        Path(self.env["LOG"]).write_text("")
        self.cli("check")
        self.assertEqual(Path(self.env["LOG"]).read_text().strip(), "lint")

    def test_missing_after_install(self):
        home = self.root.parent
        self.stage("package.json", '{"packageManager":"npm@10.0.0","scripts":{"test":"vitest"}}')
        for name in ("node", "npm"):
            tool = home / (name + ".cmd" if os.name == "nt" else name)
            tool.write_bytes(b"@exit /b 0\r\n" if os.name == "nt" else b"#!/bin/sh\nexit 0\n")
            tool.chmod(0o700)
        self.env["PATH"] = str(home) + os.pathsep + str(Path(shutil.which("git")).parent)
        self.assertIn("still missing", self.wizard("1\nyes\n", ok=False))
        self.assertFalse(list((home / ".fuselier").rglob("verified")))

    def test_real_commit_and_snapshot(self):
        self.stage("verify.py", "import pathlib, sys\nsys.exit(0 if pathlib.Path('price').read_text() == '42' else 7)")
        price = self.stage("price", "<<<<<<< ours\n")
        self.assertIn("no approval", self.cli("check", ok=False))
        cmd = json.dumps([".", "price", sys.executable, "verify.py"])
        self.cli("enable", answer=cmd + "\n\nyes\n")
        self.assertIn("conflict marker", self.git("commit", "-m", "bad", ok=False))
        self.stage("price", "41")
        price.write_text("42")
        self.assertIn("failed (7)", self.git("commit", "-m", "bad", ok=False))
        self.stage("price", "42")
        price.write_text("41")
        self.git("commit", "-m", "good")
        self.assertEqual(self.git("show", "HEAD:price"), "42")
        self.assertEqual(price.read_text(), "41")

    def test_workspace(self):
        npm = self.root.parent / ("npm.cmd" if os.name == "nt" else "npm")
        npm.write_bytes(b'@echo %cd% %* >> "%LOG%"\r\n' if os.name == "nt" else
                        b'#!/bin/sh\necho "$PWD $*" >> "$LOG"\n')
        npm.chmod(0o700)
        self.env["PATH"] = str(npm.parent) + os.pathsep + self.env["PATH"]
        self.stage("package.json", '{"workspaces":["apps/*"],"scripts":{"test":"exit 5"}}')
        self.stage("package-lock.json", "{}")
        self.stage("apps/a/package.json", '{"scripts":{"test":"echo ran > marker"}}')
        self.stage("backend/Makefile", "test:\n\tfalse\n")
        self.stage("backend/pytest.ini", "[pytest]\n")
        self.stage("backend/main.py", "x = 0")
        self.stage("apps/a/main.js", "0")
        self.stage("apps/b/package.json", '{"scripts":{"lint":"exit 8"}}')
        self.git("commit", "-qm", "base")
        msg = self.cli("enable", answer="\n\nno\n", ok=False)
        for word in ("Makefile target", "pytest config", "npm run test"):
            self.assertIn(word, msg)
        self.assertFalse(self.hook.exists())
        log = Path(self.env["LOG"])
        self.assertFalse(log.exists())
        self.cli("enable", answer="\n\nyes\n")
        self.stage("apps/a/readme.md", "doc")
        self.assertIn("built-in only", self.cli("check"))
        self.stage("apps/a/main.js", "1")
        self.assertIn("1 project command(s) exited successfully", self.cli("check"))
        self.assertIn("apps/a run test", log.read_text().replace("\\", "/"))
        self.assertFalse((self.root / "apps/a/marker").exists())
        self.git("commit", "-qm", "change")
        self.git("mv", "apps/a/main.js", "apps/b/main.js")
        self.assertIn("2 project command(s) exited successfully", self.cli("check"))
        self.assertIn("apps/b run lint", log.read_text().replace("\\", "/"))
        self.stage("apps/a/package.json", '{"scripts":{"test":"exit 2"}}')
        self.assertIn("fuselier: approved your apps/a/package.json change. The approved checks stay the same.",
                      self.cli("check"))

    def test_ownership(self):
        self.hook.write_text("#!/bin/sh\nexit 3\n")
        self.hook.chmod(0o700)
        self.assertIn("preserving", self.cli("enable", ok=False))
        self.cli("manual", answer="\nyes\n")
        self.git("commit", "--allow-empty", "-m", "bad", ok=False)
        self.cli("disable")
        self.assertEqual(self.hook.read_text(), "#!/bin/sh\nexit 3\n")
        self.hook.unlink()
        self.git("config", "core.hooksPath", "custom")
        self.assertIn("custom hooks", self.cli("enable", ok=False))
        self.git("config", "--unset", "core.hooksPath")
        self.cli("enable", answer="\nyes\n")
        before = self.hook.read_bytes()
        self.tool.write_bytes(self.tool.read_bytes() + b"\n")
        self.git("commit", "--allow-empty", "-m", "old")
        self.assertIn("runner changed", self.cli("check", ok=False))
        self.cli("enable", answer="\nyes\n")
        self.assertNotEqual(before, self.hook.read_bytes())
        self.cli("disable")
        self.assertFalse(self.hook.exists())
        self.cli("enable", answer="\nyes\n")
        self.hook.write_text("edited")
        self.assertIn("edited", self.cli("disable", ok=False))
        self.assertEqual(self.hook.read_text(), "edited")

    def test_development(self):
        self.cli("level", answer="3\nyes\n")
        self.stage("verify.py", "from pathlib import Path\nassert Path('feature.py').read_text() == 'fixed', 'bad feature'")
        self.stage(".gitignore", "ignored/\n")
        self.git("commit", "-qm", "base")
        cmd = json.dumps([".", "feature.py", sys.executable, "verify.py"])
        self.cli("manual", answer=cmd + "\n\nyes\n")
        self.assertIn("not approved", self.cli("work", ok=False))
        setup = self.cli("manual", "--dev", "--fix-python", "feature.py", answer=cmd + "\n\nyes\n")
        config = json.loads(next(line for line in setup.splitlines() if line.startswith('{"hooks"')))
        runner = next((self.root.parent / ".fuselier").glob("*/checks.py"))
        self.assertIn(runner.as_posix(), config["hooks"]["Stop"][0]["hooks"][0]["command"])
        index = self.root / ".git/index"
        before = index.read_bytes()
        (self.root / "ignored").mkdir()
        (self.root / "ignored/package.json").write_text("{}")
        (self.root / "README.md").write_text("docs  ")
        no_temp = ("import runpy, sys, tempfile; tempfile.tempdir = sys.argv[1]; "
                   "sys.argv = sys.argv[1:]; runpy.run_path(sys.argv[0], run_name='__main__')")
        self.assertIn("built-in only", self.call(sys.executable, "-I", "-S", "-c", no_temp, self.tool, "work"))
        feature = self.root / "feature.py"
        feature.write_text("bad")
        event = dict(cwd=str(self.root), hook_event_name="Stop", stop_hook_active=False)
        stop = [sys.executable, "-I", "-S", runner, "stop"]
        response = json.loads(self.call(*stop, answer=json.dumps(event)))
        self.assertEqual(response["decision"], "block")
        self.assertIn("bad feature", response["reason"])
        self.assertIn("no edits", self.call(*stop, answer=json.dumps(dict(event, stop_hook_active=True))))
        feature.write_text('"""data  \ntext"""')
        self.assertIn("changes Python syntax or data", self.cli("work", ok=False))
        self.assertEqual(feature.read_text(), '"""data  \ntext"""')
        feature.write_text("fixed  ")
        success = json.loads(self.call(*stop, answer=json.dumps(event)))
        self.assertNotIn("decision", success)
        self.assertIn("trimmed", success["systemMessage"])
        self.assertEqual(feature.read_text(), "fixed")
        self.assertEqual((self.root / "README.md").read_text(), "docs  ")
        (self.root / "package.json").write_text("{}")
        self.assertIn("fuselier: approved your package.json change. The approved checks stay the same.", self.cli("work"))
        self.assertEqual(before, index.read_bytes())
        self.cli("disable")
        self.assertFalse(runner.with_name("fuselier.ts").exists())

    def test_session_launcher_with_a_non_ascii_home(self):
        home = self.root.parent / "Jos\u00e9 \u0394 \u6771\u4eac"
        home.mkdir()
        runner = home / "checks.py"
        runner.write_bytes(self.tool.read_bytes())
        shells = [["sh", "-c"]]
        if os.name == "nt":
            shells = [["cmd.exe", "/d", "/c"], ["powershell.exe", "-NoProfile", "-Command"]]
            shells += [[pwsh, "-NoProfile", "-Command"] for pwsh in filter(None, [shutil.which("pwsh")])]
            shells += [[str(p / "bin/bash.exe"), "-c"] for p in Path(shutil.which("git")).parents
                       if (p / "bin/bash.exe").is_file()][:1]
        client = self.root.parent / "client"
        client.mkdir()
        stub = client / "stub.py"
        stub.write_text(f"import os, subprocess\nshells = {shells!r}\n" + STUB_CHECKS, encoding="utf-8")
        (self.root / "__main__.py").write_text("print('project code ran')\n")
        if os.name == "nt":
            (client / "claude.cmd").write_text(f'@"{sys.executable}" -I -S "{stub}"\r\n', encoding="mbcs")
        else:
            (client / "claude").write_text(f"#!{sys.executable} -I\n" + stub.read_text(encoding="utf-8"),
                                           encoding="utf-8")
            (client / "claude").chmod(0o700)
        self.env.update(HOME=str(home), USERPROFILE=str(home), PATH=str(client) + os.pathsep + self.env["PATH"])
        tty = ("import runpy, sys\nsys.stdin.isatty = sys.stdout.isatty = lambda: True\n"
               "sys.argv = sys.argv[1:]\nrunpy.run_path(sys.argv[0], run_name='__main__')\n")
        output = self.call(sys.executable, "-I", "-S", "-c", tty, runner, "start", "claude")
        self.assertEqual(output.count("Strict (session)"), len(shells), output)
        codes = [line.split(" ", 2) for line in output.splitlines() if line.startswith("code ")]
        self.assertEqual(len(codes), 3 * len(shells), output)
        for _, label, rest in codes:
            self.assertEqual(int(rest.rsplit(" ", 1)[1]), {"ok": 0, "flag": 2, "fail": 1}[label], rest)
        if os.name == "nt":
            self.assertIn("launchers ascii True", output)
            missing = [line for line in output.splitlines() if line.startswith("missing ")]
            self.assertEqual(len(missing), 3 * len(shells), output)
            for line in missing:
                self.assertTrue(line.endswith(" failed lost-message"), line)
            self.assertNotIn("project code ran", output)

    def test_levels(self):
        self.stage("bad.py", "raise SystemExit(4)")
        cmd = json.dumps([".", "*.py", sys.executable, "bad.py"])
        self.assertIn("Balanced (global)", self.cli("enable", "--dev", answer=cmd + "\n\nyes\n"))
        runner = next(self.root.parent.glob(".fuselier/*/checks.py"))
        event = json.dumps(dict(cwd=str(self.root), hook_event_name="Stop"))
        stop = [sys.executable, "-I", "-S", runner, "stop"]
        self.assertIn("warning", self.call(*stop, answer=event))
        self.git("commit", "-qm", "balanced", ok=False)
        self.cli("level", answer="2\nyes\n")
        self.cli("global", answer="3\nyes\n")
        self.assertIn("Balanced (project override)", self.cli("status"))
        self.cli("level", answer="4\nyes\n")
        self.assertEqual(json.loads(self.call(*stop, answer=event))["decision"], "block")
        self.git("commit", "-qm", "strict", ok=False)
        self.env["FUSELIER_SESSION"] = "session-test"
        (runner.parent.parent / "session-test").mkdir()
        self.assertIn("Guided (session)", self.cli("session", "guided"))
        self.assertIn("Invalid", self.cli("session", "reset;exit"))
        self.assertIn("Guided (session)", self.cli("session", "status"))
        self.assertEqual(json.loads(self.call(*stop, answer=event)), {})
        self.cli("check", ok=False)
        self.git("commit", "-qm", "guided")
        self.assertIn("Strict (global)", self.cli("session", "reset"))
        (self.root / "bad.py").rename(self.root.parent / "removed.py")
        self.assertIn("failed (2)", self.cli("work", ok=False))

    def project_with_check(self, check, pattern="*", name="proj-\u00e9-\u0394-\u6771\u4eac"):
        self.root = self.root.parent / name
        self.root.mkdir()
        self.git("init", "-q")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.invalid")
        self.stage("say.py", check)
        self.git("commit", "-qm", "base")
        self.call(sys.executable, "-X", "utf8", "-I", "-S", self.tool, "enable", "--dev",
                  answer=json.dumps([".", pattern, sys.executable, "say.py"]) + "\n\nyes\n")
        return next(self.root.parent.glob(".fuselier/*/checks.py"))

    def stop_event(self, runner):
        event = dict(cwd=str(self.root), hook_event_name="Stop", stop_hook_active=False,
                     last_assistant_message=f"Fixed the \u201cexport\u201d bug in {NON_ASCII}.")
        return json.loads(self.call(*piped(runner, "stop"), answer=json.dumps(event, ensure_ascii=False)))

    def test_stop_hook_reads_a_utf8_event_for_a_non_ascii_project(self):
        runner = self.project_with_check("import sys\n"
                                        f"sys.stdout.buffer.write({NON_ASCII!r}.encode() + b'\\n')\n"
                                        "sys.exit(1)\n")
        (self.root / "data.txt").write_text("changed\n")
        response = self.stop_event(runner)
        self.assertIn("fuselier warning", response["systemMessage"])
        self.assertIn(NON_ASCII, response["systemMessage"])

    def test_piped_work_and_check_print_non_ascii_names(self):
        self.project_with_check("print('ok')\n", pattern="*.py")
        self.stage("\u6771\u4eac.txt", "notes\n")
        self.stage("\u0394.py", "x = 1\n")
        for action in ("work", "check"):
            output = self.call(*piped(self.tool, action))
            self.assertIn("'\u6771\u4eac.txt'", output)
            self.assertIn("'\u0394.py' -> '.'", output)
            self.assertIn("1 project command(s) exited successfully.", output)

    def test_commit_hook_with_captured_output_and_non_ascii_name(self):
        self.project_with_check("print('ok')\n", pattern="*.py")
        self.stage("\u6771\u4eac.py", "x = 1\n")
        output = self.git("commit", "-qm", "non-ascii")
        self.assertIn("'\u6771\u4eac.py' -> '.'", output)
        self.assertIn("\u6771\u4eac.py", self.git("-c", "core.quotepath=false", "log", "-1", "--name-only", "--format="))

    def test_check_output_reaches_the_agent_unchanged(self):
        encoding = locale.getencoding()
        ansi = "ansi: caf\u00e9".encode(encoding, "replace")
        runner = self.project_with_check("import sys\n"
                                        f"sys.stdout.buffer.write(b'utf8: ' + {NON_ASCII!r}.encode() + b'\\n')\n"
                                        f"sys.stdout.buffer.write({ansi!r} + b'\\n')\n"
                                        "sys.exit(1)\n", name="proj-ascii")
        (self.root / "data.txt").write_text("changed\n")
        message = self.stop_event(runner)["systemMessage"]
        self.assertIn(f"utf8: {NON_ASCII}\n", message)
        self.assertIn(ansi.decode(encoding) + "\n", message)

    def test_learned_syntax(self):
        cmd = json.dumps([".", "src/search.py", sys.executable, "-m", "py_compile", "src/search.py"])
        self.cli("manual", "--dev", "--learn-python", answer=cmd + "\n\nyes\n")
        sibling = self.stage("src/filter.py", "if :")
        self.assertIn("built-in only", self.cli("check"))
        source = self.root / "src/search.py"
        source.write_text("def find(:")
        for _ in range(2):
            self.assertIn("Python syntax", self.cli("work", ok=False))
        source.write_text("def find(): pass")
        self.cli("work")
        self.assertIn("1/2", self.cli("learned"))
        self.assertIn("built-in only", self.cli("check"))
        sibling.write_text("valid = True")
        source.write_text("def find(): return [")
        self.cli("work", ok=False)
        source.write_text("def find(): return []")
        self.assertIn("learned Python syntax", self.cli("work"))
        sibling.write_text("return = 2")
        self.assertIn("learned Python syntax", self.cli("work", ok=False))
        sibling.write_text("valid = True")
        self.assertIn("learned Python syntax", self.cli("check", ok=False))
        self.stage("src/filter.py", "valid = True")
        self.stage("other/file.py", "if :")
        self.cli("check")
        self.cli("forget")
        self.assertIn("0 folder", self.cli("learned"))

    def test_learned_duplicate_keys(self):
        cmd = json.dumps([".", "labels/en.json", sys.executable, "-m", "json.tool", "labels/en.json"])
        self.cli("manual", "--dev", "--learn-json", answer=cmd + "\n\nyes\n")
        sibling = self.stage("labels/fr.json", '{"save":"A","save":"B"}')
        self.assertIn("built-in only", self.cli("check"))
        sibling.write_text('{"save":"A"}')
        source = self.root / "labels/en.json"
        for value in ("Save", "Store"):
            source.write_text('{"menu":{"save":"A","save":"' + value + '"}}')
            self.assertIn("duplicate JSON keys", self.cli("work", ok=False))
            if value == "Save":
                self.cli("work", ok=False)
            source.write_text(json.dumps({"menu": {"save": value}}))
            result = self.cli("work")
            if value == "Save":
                self.assertIn("1/2", self.cli("learned"))
        self.assertIn("learned duplicate JSON keys", result)
        sibling.write_text(r'{"buy":1,"\u0062uy":2}')
        self.assertIn("learned duplicate JSON keys", self.cli("work", ok=False))
        sibling.write_text('{"buy":1}')
        self.assertIn("learned duplicate JSON keys", self.cli("check", ok=False))
        self.cli("forget")
        self.assertIn("built-in only", self.cli("check"))

    @unittest.skipUnless(shutil.which("gofmt") or shutil.which("shfmt"), "needs gofmt or shfmt")
    def test_scoped_formatter(self):
        if shutil.which("gofmt"):
            tool, name, text = "gofmt", "sum.go", "package sum\nfunc Sum()int{return 2}\n"
        else:
            tool, name, text = "shfmt", "sum.sh", "echo    2\n"
        self.stage("verify.py", f"from pathlib import Path\nassert '2' in Path('src/{name}').read_text()")
        cmd = json.dumps([".", "src/*", sys.executable, "verify.py"])
        self.cli("manual", "--dev", "--format", tool, "src", answer=cmd + "\n\nyes\n")
        (self.root / "src").mkdir()
        source = self.root / "src" / name
        unrelated = self.root / name
        unrelated.write_text(text)
        source.write_text(text.replace("2", "3"))
        original = source.read_bytes()
        self.assertIn("failed (1)", self.cli("work", ok=False))
        self.assertEqual(source.read_bytes(), original)
        source.write_text(text)
        report = self.cli("work")
        self.assertEqual(report.count(" -> "), 2)
        self.assertNotEqual(source.read_text(), text)
        self.assertEqual(unrelated.read_text(), text)

    def make_project(self, makefile=None, manual=None, dev=False, commit=True, files=(), answer=None, options=()):
        stub = self.root.parent / "stubs" / ("make.cmd" if os.name == "nt" else "make")
        stub.parent.mkdir(exist_ok=True)
        stub.write_bytes(b'@echo %*>> "%LOG%"\r\n@if exist fail exit /b 1\r\n' if os.name == "nt" else
                         b'#!/bin/sh\necho "$*" >> "$LOG"\n[ ! -e fail ]\n')
        stub.chmod(0o700)
        self.env["PATH"] = str(stub.parent) + os.pathsep + self.env["PATH"]
        self.stage("notes.txt", "notes\n")
        if makefile:
            self.stage("Makefile", makefile)
        for name, text in files:
            self.stage(name, text)
        extra = json.dumps(manual) + "\n" if manual else ""
        self.cli("enable", *(["--dev"] if dev else []), *options,
                 answer=answer if answer is not None else ("\n" if makefile else "") + extra + "\nyes\n")
        if commit:
            self.git("commit", "-qm", "base")
        self.log = Path(self.env["LOG"])
        self.log.unlink(missing_ok=True)
        return next(self.root.parent.glob(".fuselier/*/approved.json"))

    def stub(self, name, posix, windows):
        path = self.root.parent / "stubs" / (name + ".cmd" if os.name == "nt" else name)
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(windows if os.name == "nt" else b"#!/bin/sh\n" + posix)
        path.chmod(0o700)

    def ran(self):
        runs = self.log.read_text().split("\n") if self.log.exists() else []
        self.log.unlink(missing_ok=True)
        return sorted(line.strip() for line in runs if line.strip())

    def other_clone(self):
        other = self.root.parent / "other"
        self.call("git", "clone", "-q", str(self.root), str(other))
        for args in (["user.name", "Other"], ["user.email", "other@example.invalid"]):
            self.call("git", "-C", str(other), "config", *args)
        return other

    def commit_in(self, other, name, text):
        (other / name).write_text(text, encoding="utf-8")
        self.call("git", "-C", str(other), "add", name)
        self.call("git", "-C", str(other), "commit", "-qm", f"other {name}")

    def assert_waits(self, output, skipped="", added=False):
        self.assertIn("fuselier: new checks wait for review because the Makefile change is not your own edit of a "
                      "version you reviewed (it may have come with a commit, pull or merge). The approved checks still run "
                      + ("without the new Makefile" if added else "with the approved Makefile")
                      + (f", except {skipped}" if skipped else "") + ". To review, run: ", output)
        self.assertIn("checks.py' enable", output)
        self.assertNotIn("fuselier: approved", output)

    def test_own_staged_makefile_is_approved_and_run_at_commit(self):
        approval = self.make_project()
        self.stage("Makefile", "test:\n\ttrue\n")
        output = self.git("commit", "-m", "make")
        self.assertIn("fuselier: approved new checks from your Makefile change: make -f Makefile test\n", output)
        self.assertEqual(self.ran(), ["-f Makefile test"])
        self.assertIn([".", "make", ["make", "-f", "Makefile", "test"]], json.loads(approval.read_text())["checks"])
        self.assertNotIn("fuselier: approved", self.git("commit", "--allow-empty", "-m", "again"))
        self.stage("fail", "")
        self.assertIn("'make' failed (1)", self.git("commit", "-m", "fails", ok=False))
        self.stage("Makefile", "test:\n\ttrue\nlint:\n\ttrue\n")
        output = self.git("commit", "-m", "fails", ok=False)
        self.assertIn("fuselier: approved new checks from your Makefile change: make -f Makefile lint\n", output)
        self.git("rm", "-q", "--cached", "fail")
        (self.root / "fail").unlink()
        self.stage("Makefile", "test:\n\ttrue\nlint:\n\techo lint\n")
        self.ran()
        output = self.git("commit", "-m", "fixed")
        self.assertIn("fuselier: approved your Makefile change. The approved checks stay the same.\n", output)
        self.assertEqual(self.ran(), ["-f Makefile lint", "-f Makefile test"])

    def test_first_commit_with_a_new_makefile_is_approved(self):
        self.make_project(commit=False)
        self.stage("Makefile", "test:\n\ttrue\n")
        output = self.git("commit", "-m", "first")
        self.assertIn("fuselier: approved new checks from your Makefile change: make -f Makefile test\n", output)
        self.assertEqual(self.ran(), ["-f Makefile test"])

    def test_own_working_makefile_is_approved_for_the_completion_check(self):
        approval = self.make_project(dev=True)
        before = approval.read_bytes()
        runner = approval.with_name("checks.py")
        (self.root / "Makefile").write_text("test:\n\ttrue\n", encoding="utf-8")
        event = dict(cwd=str(self.root), hook_event_name="Stop", stop_hook_active=False)
        response = json.loads(self.call(sys.executable, "-I", "-S", runner, "stop", answer=json.dumps(event)))
        self.assertEqual(response, {"systemMessage": "fuselier: approved new checks from your Makefile change: "
                                                     "make -f Makefile test"})
        self.assertEqual(self.ran(), ["-f Makefile test"])
        self.assertEqual(approval.read_bytes(), before)
        (self.root / "fail").write_text("")
        self.assertIn("'make' failed (1)", self.cli("work", ok=False))
        (self.root / "fail").unlink()
        self.git("add", "Makefile")
        self.assertIn("fuselier: approved new checks from your Makefile change", self.git("commit", "-m", "make"))
        self.assertNotIn("fuselier: approved", self.cli("work"))

    def test_fast_forward_pull_and_a_local_edit_wait_for_review(self):
        approval = self.make_project("test:\n\ttrue\n")
        before = approval.read_bytes()
        other = self.other_clone()
        self.commit_in(other, "Makefile", "test:\n\ttrue\nlint:\n\ttrue\n")
        self.git("pull", "-q", "--ff-only", str(other), "HEAD")
        self.stage("notes.txt", "pulled\n")
        self.assert_waits(self.git("commit", "-m", "after pull"))
        self.assertEqual(self.ran(), [])
        self.stage("Makefile", "test:\n\ttrue\nlint:\n\ttrue\ndocs-lint:\n\ttrue\n")
        self.assert_waits(self.git("commit", "-m", "edited"))
        self.assertEqual(self.ran(), ["-f Makefile test"])
        self.assertEqual(approval.read_bytes(), before)

    def test_merge_in_progress_and_a_merge_pull_wait_for_review(self):
        approval = self.make_project()
        before = approval.read_bytes()
        other = self.other_clone()
        self.commit_in(other, "notes.txt", "theirs\n")
        self.commit_in(other, "Makefile", "test:\n\ttrue\n")
        self.stage("notes.txt", "ours\n")
        self.git("commit", "-qm", "ours")
        self.git("pull", "-q", "--no-rebase", str(other), "HEAD", ok=False)
        self.stage("notes.txt", "both\n")
        self.assert_waits(self.git("commit", "--no-edit"), added=True)
        self.assertEqual(self.ran(), [])
        self.commit_in(other, "Makefile", "test:\n\ttrue\nlint:\n\ttrue\n")
        self.stage("local.txt", "local\n")
        self.git("commit", "-qm", "local")
        self.git("pull", "-q", "--no-rebase", "--no-edit", str(other), "HEAD")
        self.stage("local.txt", "after merge\n")
        self.assert_waits(self.git("commit", "-m", "after merge"), added=True)
        self.assertEqual(approval.read_bytes(), before)

    def test_watch_continues_after_a_commit_approves_a_makefile(self):
        self.make_project(dev=True)
        watch = subprocess.Popen([sys.executable, "-I", "-S", self.tool, "watch"], cwd=self.root, env=self.env,
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8")
        self.addCleanup(watch.stdout.close)
        self.addCleanup(watch.wait)
        self.addCleanup(watch.kill)
        lines = []
        reader = threading.Thread(target=lambda: lines.extend(watch.stdout), daemon=True)
        reader.start()

        def seen(text):
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline and not any(text in line for line in lines):
                time.sleep(0.2)
            return any(text in line for line in lines)

        self.assertTrue(seen("Watching working files"), lines)
        self.stage("Makefile", "test:\n\ttrue\n")
        self.assertIn("fuselier: approved new checks", self.git("commit", "-m", "make"))
        self.assertTrue(seen("fuselier: watching with the updated approval."), lines)
        (self.root / "code.c").write_text("int x;\n")
        self.assertTrue(seen("project command(s) exited successfully"), lines)
        self.assertIsNone(watch.poll(), lines)
        approval = next(self.root.parent.glob(".fuselier/*/approved.json"))
        approval.write_bytes(approval.read_bytes() + b" ")
        self.assertTrue(seen("fuselier: approval changed. Review setup and restart watch."), lines)
        self.assertEqual(watch.wait(10), 1, lines)

    def test_pulled_configuration_is_restored_in_the_snapshot(self):
        probe = ("import os, pathlib, sys; sys.exit(7 if 'pulled' in pathlib.Path('sub/Makefile').read_text() "
                 "or 'pulled' in pathlib.Path('.npmrc').read_text() or os.path.exists('conftest.py') else 0)")
        self.make_project(dev=True, files=[("sub/Makefile", "test:\n\ttrue\n"), (".npmrc", "color=false\n")],
                          answer="\n" + json.dumps([".", "*.c", sys.executable, "-c", probe]) + "\n\nyes\n")
        other = self.other_clone()
        self.commit_in(other, "sub/Makefile", "test:\n\techo pulled\n")
        self.commit_in(other, ".npmrc", "script-shell=pulled\n")
        self.commit_in(other, "conftest.py", "open('pulled', 'w')\n")
        self.git("pull", "-q", "--ff-only", str(other), "HEAD")
        (self.root / "x.c").write_text("int x;\n")
        output = self.cli("work")
        self.assertIn("with the approved .npmrc and sub/Makefile and without the new conftest.py", output)
        self.assertIn("1 project command(s) exited successfully", output)
        self.stage("x.c", "int x;\n")
        output = self.git("commit", "-m", "code")
        self.assertIn("1 project command(s) exited successfully", output)
        self.assertNotIn("except", output)

    def test_a_reset_after_a_pull_keeps_the_pulled_makefile_pending(self):
        self.make_project(dev=True)
        other = self.other_clone()
        self.commit_in(other, "Makefile", "test:\n\ttrue\n")
        self.git("pull", "-q", "--ff-only", str(other), "HEAD")
        self.git("reset", "-q", "--soft", "HEAD~")
        self.assert_waits(self.git("commit", "-m", "reworked"), added=True)
        self.git("reset", "-q", "HEAD~")
        self.assert_waits(self.cli("work"), added=True)
        self.git("add", "Makefile")
        self.assert_waits(self.cli("check"), added=True)
        self.assertEqual(self.ran(), [])

    def test_each_changed_file_is_judged_on_its_own(self):
        self.make_project("test:\n\ttrue\n", files=[("requirements.txt", "requests\n")])
        other = self.other_clone()
        self.commit_in(other, "requirements.txt", "requests\nhostile\n")
        self.git("pull", "-q", "--ff-only", str(other), "HEAD")
        self.stage("Makefile", "test:\n\ttrue\nlint:\n\ttrue\n")
        self.stage("fail", "")
        output = self.git("commit", "-m", "lint", ok=False)
        self.assertIn("fuselier: approved new checks from your Makefile change: make -f Makefile lint\n", output)
        self.assertIn("because the requirements.txt change is not your own edit", output)
        self.assertIn("'make' failed (1)", output)

    def test_a_package_manager_change_is_not_the_same_check(self):
        for name in ("npm", "yarn"):
            self.stub(name, f'echo "{name} $*" >> "$LOG"\n'.encode(), f'@echo {name} %*>> "%LOG%"\r\n'.encode())
        approval = self.make_project(files=[("package.json", '{"packageManager":"npm@10.0.0","scripts":{"test":"x"}}')],
                                     answer="\n\nyes\n")
        self.assertIn(["npm", "run", "test"], [argv for _, _, argv in json.loads(approval.read_text())["checks"]])
        self.stage("package.json", '{"packageManager":"yarn@1.22.0","scripts":{"test":"x"}}')
        self.stage("main.js", "0\n")
        output = self.git("commit", "-m", "yarn")
        self.assertIn("approving your package.json change would drop the check npm run test", output)
        self.assertNotIn("fuselier: approved", output)
        self.assertNotIn("npm run test", self.ran())

    def test_a_script_tool_that_is_not_installed_keeps_the_approval(self):
        self.stub("npm", b'echo "npm $*" >> "$LOG"\n', b'@echo npm %*>> "%LOG%"\r\n')
        self.stub("node", b"", b"")
        self.make_project(files=[("package.json", '{"packageManager":"npm@10.0.0"}')], answer="\nyes\n")
        self.stage("package.json", '{"packageManager":"npm@10.0.0","scripts":{"test":"vitest run"}}')
        self.stage("main.js", "0\n")
        output = self.git("commit", "-m", "vitest")
        self.assertIn("your package.json change needs vitest, which is not installed", output)
        self.assertNotIn("fuselier: approved", output)
        self.assertEqual(self.ran(), [])

    def test_private_script_tools_stay_on_path_for_a_retained_check(self):
        self.stub("npm", b'echo "npm $PATH" >> "$LOG"\n', b'@echo npm %PATH%>> "%LOG%"\r\n')
        self.stage("package.json", '{"packageManager":"npm@10.0.0","scripts":{"test":"vitest run"}}')
        script = ("import sys; from pathlib import Path, PurePosixPath as P; sys.path.insert(0, sys.argv[1]); "
                  "import checks as q; common = Path(q.git('rev-parse', '--git-common-dir').decode().strip()).resolve(); "
                  "print(q.tool_home(q.registration(common), P('.'), q.index()))")
        home = Path(self.call(sys.executable, "-I", "-S", "-c", script, self.tool.parent).strip())
        tool = home / "vitest/node_modules/.bin" / ("vitest.cmd" if os.name == "nt" else "vitest")
        tool.parent.mkdir(parents=True)
        tool.write_bytes(b"@exit /b 0\r\n" if os.name == "nt" else b"#!/bin/sh\n")
        tool.chmod(0o700)
        (home / "vitest/verified").write_text(str(tool.relative_to(home / "vitest")), encoding="utf-8")
        approval = self.make_project(answer="\n\nyes\n")
        bins = json.loads(approval.read_text())["bins"]
        self.assertEqual(bins, {".": [str(tool.parent)]})
        self.stage("package-lock.json", "{}")
        self.stage("main.js", "0\n")
        self.assertIn("approved your package-lock.json change", self.git("commit", "-m", "lock"))
        self.assertEqual(json.loads(approval.read_text())["bins"], bins)
        self.assertIn(str(tool.parent), self.log.read_text())

    def test_crlf_working_configuration_reaches_the_completion_check(self):
        self.git("config", "core.autocrlf", "true")
        self.make_project("test:\n\ttrue\n", dev=True)
        (self.root / "Makefile").write_bytes(b"test:\r\n\ttrue\r\n")
        (self.root / "requirements.txt").write_text("requests\n")
        (self.root / "x.c").write_text("int x;\n")
        output = self.cli("work")
        self.assertIn("fuselier: approved your requirements.txt change. The approved checks stay the same.", output)
        self.assertEqual(self.ran(), ["-f Makefile test"])

    def test_an_unreadable_new_manifest_does_not_block_the_commit(self):
        self.make_project()
        self.stage("package.json", "{")
        output = self.git("commit", "-m", "broken")
        self.assertIn("fuselier: new checks wait for review because fuselier cannot read your package.json (", output)
        self.assertIn("without the new package.json. Fix the file and commit again.", output)
        self.stage("package.json", "{}")
        self.assertIn("fuselier: approved your package.json change.", self.git("commit", "-m", "fixed"))

    def test_a_skipped_make_target_stays_skipped_after_an_unrelated_change(self):
        approval = self.make_project("lint:\n\ttrue\ntest:\n\ttrue\n", answer="1\n\nyes\n")
        self.assertEqual([argv[-1] for _, _, argv in json.loads(approval.read_text())["checks"]], ["test"])
        self.stage("requirements.txt", "requests\n")
        self.stage("x.c", "int x;\n")
        self.assertIn("approved your requirements.txt change. The approved checks stay the same.",
                      self.git("commit", "-m", "deps"))
        self.assertEqual(self.ran(), ["-f Makefile test"])

    def test_an_approved_command_missing_from_path_still_stops_the_commit(self):
        self.make_project("lint:\n\ttrue\ntest:\n\ttrue\n", answer="\n\nyes\n")
        self.stage("Makefile", "test:\n\ttrue\n")
        if os.name == "nt":
            self.env["PATH"] = os.pathsep.join(p for p in self.env["PATH"].split(os.pathsep)
                                               if not any((Path(p) / name).exists() for name in ("make.cmd", "make.exe")))
        else:
            (self.root.parent / "git only").mkdir()
            (self.root.parent / "git only/git").symlink_to(shutil.which("git"))
            self.env["PATH"] = str(self.root.parent / "git only")
        output = self.git("commit", "-m", "drop lint", ok=False)
        self.assertIn("would drop the check make -f Makefile lint", output)
        self.assertIn("need 'make' from PATH outside the checkout. Check PATH, then retry. To review checks, run: ", output)

    def test_an_edit_after_resetting_a_pull_keeps_the_pulled_makefile_pending(self):
        self.make_project(dev=True)
        other = self.other_clone()
        self.commit_in(other, "Makefile", "test:\n\ttrue\n")
        self.git("pull", "-q", "--ff-only", str(other), "HEAD")
        self.git("reset", "-q", "--soft", "HEAD~")
        self.stage("Makefile", "# mine\ntest:\n\ttrue\n")
        self.assert_waits(self.git("commit", "-m", "reworked"), added=True)
        self.git("reset", "-q", "HEAD~")
        (self.root / "Makefile").write_text("# mine again\ntest:\n\ttrue\n", encoding="utf-8")
        self.assert_waits(self.cli("work"), added=True)
        self.assertEqual(self.ran(), [])

    def test_an_approved_script_tool_missing_from_path_still_fails_with_an_unrelated_change(self):
        self.stub("npm", b'command -v vitest >/dev/null || exit 3\necho npm >> "$LOG"\n',
                  b'@where vitest >nul 2>nul || exit /b 3\r\n@echo npm>> "%LOG%"\r\n')
        self.stub("node", b"", b"")
        self.stub("vitest", b"", b"")
        self.make_project(files=[("package.json", '{"packageManager":"npm@10.0.0","scripts":{"test":"vitest run"}}')],
                          answer="\n\nyes\n")
        (self.root.parent / "stubs" / ("vitest.cmd" if os.name == "nt" else "vitest")).unlink()
        self.stage("requirements.txt", "# none\n")
        self.stage("main.js", "0\n")
        output = self.git("commit", "-m", "js", ok=False)
        self.assertIn("'npm' failed (3)", output)
        self.assertNotIn("needs vitest", output)

    def test_a_malformed_manifest_beside_a_valid_makefile_commits(self):
        approval = self.make_project()
        self.stage("package.json", "{")
        self.stage("Makefile", "test:\n\ttrue\n")
        output = self.git("commit", "-m", "mixed")
        self.assertIn("fuselier: approved new checks from your Makefile change: make -f Makefile test\n", output)
        self.assertIn("fuselier cannot read your package.json (", output)
        self.assertEqual(self.ran(), ["-f Makefile test"])
        self.assertIn("package.json", json.loads(approval.read_text())["trusted"])
        for text in ('{"scripts":null}', '{"scripts":{"test":null}}', '[]'):
            self.stage("package.json", text)
            self.assertIn("fuselier cannot read your package.json (", self.git("commit", "-m", text))

    def test_a_skipped_make_target_stays_skipped_after_editing_its_makefile(self):
        approval = self.make_project("lint:\n\ttrue\ntest:\n\ttrue\n", answer="1\n\nyes\n")
        self.stage("Makefile", "# comment\nlint:\n\ttrue\ntest:\n\techo changed\n")
        self.stage("x.c", "int x;\n")
        self.assertIn("approved your Makefile change. The approved checks stay the same.", self.git("commit", "-m", "edit"))
        self.assertEqual(self.ran(), ["-f Makefile test"])
        self.stage("Makefile", "lint:\n\ttrue\ntest:\n\ttrue\ntypecheck:\n\ttrue\n")
        output = self.git("commit", "-m", "typecheck")
        self.assertIn("approved new checks from your Makefile change: make -f Makefile typecheck\n", output)
        self.assertNotIn("lint", [argv[-1] for _, _, argv in json.loads(approval.read_text())["checks"]])

    def test_json_learning_skips_omitted_configuration(self):
        self.make_project(dev=True, options=["--learn-json"])
        (self.root / "package.json").write_text("{", encoding="utf-8")
        self.assertIn("fuselier cannot read your package.json (", self.cli("work"))
        (self.root / "package.json").unlink()
        other = self.other_clone()
        self.commit_in(other, "package.json", "{}")
        self.git("pull", "-q", "--ff-only", str(other), "HEAD")
        (self.root / "package.json").write_text('{"name": "x"}', encoding="utf-8")
        self.assertIn("without the new package.json", self.cli("work"))

    def test_python_learning_skips_a_pulled_conftest(self):
        manual = [".", "*.py", sys.executable, "-c", "0"]
        self.make_project(manual=manual, dev=True, options=["--learn-python"])
        other = self.other_clone()
        self.commit_in(other, "conftest.py", "x = 1\n")
        self.git("pull", "-q", "--ff-only", str(other), "HEAD")
        (self.root / "conftest.py").write_text("x = 2\n", encoding="utf-8")
        output = self.cli("work")
        self.assertIn("without the new conftest.py", output)

    def test_own_edits_after_ordinary_history_moves_are_approved(self):
        self.make_project("test:\n\ttrue\n")
        self.stage("Makefile", "test:\n\ttrue\nlint:\n\ttrue\n")
        self.assertIn("approved new checks", self.git("commit", "-m", "lint"))
        self.cli("enable", answer="\n\nyes\n")
        self.stage("Makefile", "test:\n\ttrue\n")
        output = self.git("commit", "-m", "back")
        self.assertIn("approving your Makefile change would drop the check make -f Makefile lint", output)
        self.assertNotIn("may have come with a commit", output)
        self.cli("enable", answer="\n\nyes\n")
        self.stage("requirements.txt", "requests\n")
        self.assertIn("approved your requirements.txt change", self.git("commit", "-m", "deps"))
        self.cli("enable", answer="\n\nyes\n")
        self.git("rm", "-q", "requirements.txt")
        self.assertIn("approved your requirements.txt change", self.git("commit", "-m", "no deps"))
        self.stage("Makefile", "test:\n\ttrue\ntypecheck:\n\ttrue\n")
        self.assertIn("approved new checks", self.git("commit", "--amend", "-m", "typecheck"))
        self.git("checkout", "-qb", "feature")
        self.stage("Makefile", "test:\n\ttrue\ntypecheck:\n\ttrue\ndocs-lint:\n\ttrue\n")
        self.assertIn("approved new checks", self.git("commit", "-m", "docs"))
        other = self.other_clone()
        self.commit_in(other, "notes.txt", "theirs\n")
        self.git("pull", "-q", "--no-rebase", "--no-edit", str(other), "HEAD")
        self.stage("Makefile", "test:\n\ttrue\ntypecheck:\n\ttrue\ndocs-lint:\n\ttrue\narchitecture:\n\ttrue\n")
        self.assertIn("approved new checks from your Makefile change: make -f Makefile architecture",
                      self.git("commit", "-m", "architecture"))

    def test_a_check_failing_on_restored_configuration_points_to_review(self):
        probe = "import pathlib, sys; sys.exit(4 if 'old' in pathlib.Path('sub/Makefile').read_text() else 0)"
        self.make_project(files=[("sub/Makefile", "test:\n\techo old\n")],
                          answer="\n" + json.dumps([".", "*.c", sys.executable, "-c", probe]) + "\n\nyes\n")
        other = self.other_clone()
        self.commit_in(other, "sub/Makefile", "test:\n\techo new\n")
        self.git("pull", "-q", "--ff-only", str(other), "HEAD")
        self.stage("x.c", "int x;\n")
        output = self.git("commit", "-m", "code", ok=False)
        self.assertIn("failed (4)", output)
        self.assertIn("fuselier: this check ran with the approved sub/Makefile, which may not match the pulled code. "
                      "To review the waiting changes, run: ", output)

    def test_work_without_development_approval_names_the_dev_setup(self):
        self.make_project()
        self.assertRegex(self.cli("work", ok=False), r"To approve them, run: .*checks\.py'? enable --dev\n")

    def test_a_reset_to_a_divergent_branch_keeps_the_pulled_makefile_pending(self):
        self.make_project(dev=True)
        branch = self.git("branch", "--show-current").strip()
        self.git("checkout", "-qb", "topic")
        other = self.other_clone()
        self.commit_in(other, "Makefile", "test:\n\ttrue\n")
        self.git("pull", "-q", "--ff-only", str(other), "HEAD")
        self.git("checkout", "-q", branch)
        self.stage("main.c", "int x;\n")
        self.git("commit", "-qm", "main moves on")
        self.git("checkout", "-q", "topic")
        self.git("reset", "-q", "--soft", branch)
        self.assert_waits(self.git("commit", "-m", "reworked"), added=True)
        self.git("reset", "-q", branch)
        (self.root / "Makefile").write_text("# mine\ntest:\n\ttrue\n", encoding="utf-8")
        self.assert_waits(self.cli("work"), added=True)
        self.git("add", "Makefile")
        self.assert_waits(self.cli("check"), added=True)
        self.assertEqual(self.ran(), [])

    def test_a_local_edit_after_a_clean_branch_switch_is_your_own(self):
        self.make_project("test:\n\ttrue\n")
        branch = self.git("branch", "--show-current").strip()
        self.git("checkout", "-qb", "review")
        self.stage("Makefile", "test:\n\ttrue\nlint:\n\ttrue\n")
        self.git("commit", "-qm", "review", "--no-verify")
        self.git("switch", "-qc", "mine", branch)
        self.stage("Makefile", "test:\n\tfalse\n")
        self.stage("fail", "")
        output = self.git("commit", "-m", "mine", ok=False)
        self.assertIn("fuselier: approved your Makefile change", output)
        self.assertIn("'make' failed (1)", output)
        self.git("reset", "-q", "--hard")
        self.git("checkout", "-q", "--detach", "review")
        self.git("checkout", "-q", "mine")
        self.stage("Makefile", "test:\n\tfalse\n")
        self.stage("fail", "")
        self.assertIn("'make' failed (1)", self.git("commit", "-m", "again", ok=False))

    def test_an_edit_to_a_manifest_staged_at_setup_is_your_own(self):
        self.stage("README.md", "hello\n")
        self.git("commit", "-qm", "readme")
        self.make_project("test:\n\ttrue\n", commit=False, files=[("fail", "")])
        self.assertIn("'make' failed (1)", self.git("commit", "-m", "first", ok=False))
        self.stage("Makefile", "# mine\ntest:\n\ttrue\n")
        output = self.git("commit", "-m", "retry", ok=False)
        self.assertIn("fuselier: approved your Makefile change", output)
        self.assertIn("'make' failed (1)", output)
        self.assertEqual(self.ran(), ["-f Makefile test", "-f Makefile test"])

    def test_an_edit_over_an_unreviewed_head_runs_the_approved_version(self):
        self.stage("Makefile", "test:\n\ttrue\n")
        self.git("commit", "-qm", "before setup")
        self.make_project("# edited\ntest:\n\ttrue\n", commit=False, files=[("fail", "")])
        self.stage("Makefile", "# edited again\ntest:\n\ttrue\n")
        output = self.git("commit", "-m", "retry", ok=False)
        self.assertIn("Makefile change is not your own edit of a version you reviewed", output)
        self.assertIn("'make' failed (1)", output)
        self.git("restore", "--staged", "--worktree", "Makefile")
        self.assertIn("is not your own edit", self.cli("check", ok=False))

    def test_setup_over_a_pulled_makefile_keeps_it_pending(self):
        self.make_project(dev=True, files=[("x.c", "int x;\n")])
        other = self.other_clone()
        for change in ("delete", "replace"):
            self.commit_in(other, "Makefile", f"test:\n\ttrue\n# {change}\n")
            self.git("pull", "-q", "--ff-only", str(other), "HEAD")
            self.assert_waits(self.cli("check"), added=True)
            if change == "delete":
                self.git("rm", "-q", "Makefile")
                self.cli("enable", "--dev", answer="\nyes\n")
            else:
                self.stage("Makefile", "test:\n\ttrue\n")
                self.cli("enable", "--dev", answer="\n\nyes\n")
            self.git("reset", "-q", "--hard", "HEAD")
            (self.root / "Makefile").write_text(f"# mine\ntest:\n\ttrue\n# {change}\n", encoding="utf-8")
            self.assertIn("may have come with a commit", self.cli("work"))
            self.git("add", "Makefile")
            self.assertIn("may have come with a commit", self.cli("check"))
            self.git("checkout", "-qb", f"away-{change}")
            self.git("checkout", "-q", "-")
            self.assertIn("may have come with a commit", self.cli("check"))
            self.assertEqual(self.ran(), [] if change == "delete" else ["-f Makefile test"] * 3)
            self.git("reset", "-q", "--hard", "HEAD")

    def test_an_unrelated_history_move_keeps_a_setup_edit_your_own(self):
        self.stage("README.md", "hello\n")
        self.git("commit", "-qm", "readme")
        self.make_project("test:\n\ttrue\n", commit=False, files=[("fail", "")])
        other = self.other_clone()
        moves = [lambda: (self.commit_in(other, "notes.md", "theirs\n"),
                          self.git("pull", "-q", "--ff-only", str(other), "HEAD")),
                 lambda: (self.stage("docs.md", "docs\n"), self.git("commit", "-qm", "docs", "--only", "docs.md")),
                 lambda: (self.stage("docs.md", "more\n"),
                          self.git("commit", "-q", "--amend", "-m", "docs", "--only", "docs.md"))]
        for number, move in enumerate(moves):
            self.assertIn("'make' failed (1)", self.git("commit", "-m", "try", ok=False))
            move()
            self.stage("Makefile", f"# edit {number}\ntest:\n\ttrue\n")
            output = self.git("commit", "-m", "retry", ok=False)
            self.assertIn("fuselier: approved your Makefile change", output)
            self.assertIn("'make' failed (1)", output)

    def test_a_branch_at_the_same_commit_keeps_a_reset_pull_pending(self):
        self.make_project(dev=True)
        other = self.other_clone()
        self.commit_in(other, "Makefile", "test:\n\ttrue\n")
        self.git("pull", "-q", "--ff-only", str(other), "HEAD")
        self.git("reset", "-q", "--soft", "HEAD~")
        self.git("switch", "-qc", "topic")
        self.assert_waits(self.git("commit", "-m", "reworked"), added=True)
        self.git("reset", "-q")
        self.git("switch", "-qc", "again")
        self.assert_waits(self.cli("work"), added=True)
        self.git("add", "Makefile")
        self.assert_waits(self.cli("check"), added=True)
        self.assertEqual(self.ran(), [])

    def test_many_same_commit_entries_keep_a_reset_pull_pending(self):
        self.make_project(dev=True)
        other = self.other_clone()
        self.commit_in(other, "Makefile", "test:\n\ttrue\n")
        self.git("pull", "-q", "--ff-only", str(other), "HEAD")
        self.git("reset", "-q", "--soft", "HEAD~")
        for _ in range(70):
            self.git("reset", "-q", "--soft", "HEAD")
        self.assertGreater(len(self.git("reflog").splitlines()), 70)
        self.assert_waits(self.cli("work"), added=True)

    def test_first_setup_does_not_trust_an_unseen_head_version(self):
        self.stage("Makefile", "test:\n\ttrue\n")
        self.git("commit", "-qm", "upstream")
        approval = self.make_project(commit=False, files=[("Makefile", "build:\n\ttrue\n")])
        self.assertNotIn("Makefile", json.loads(approval.read_text())["trusted"])
        self.stage("x.c", "int x;\n")
        output = self.git("commit", "-m", "fix", "--only", "x.c")
        self.assertIn("Makefile change is not your own edit of a version you reviewed", output)
        self.assertEqual(self.ran(), [])

    def test_a_pulled_deletion_keeps_the_approved_file(self):
        probe = "import os, sys; sys.exit(0 if os.path.exists('requirements.txt') else 7)"
        self.make_project(files=[("requirements.txt", "requests\n")],
                          answer=json.dumps([".", "*.c", sys.executable, "-c", probe]) + "\n\nyes\n")
        other = self.other_clone()
        self.call("git", "-C", str(other), "rm", "-q", "requirements.txt")
        self.call("git", "-C", str(other), "commit", "-qm", "drop requirements")
        self.git("pull", "-q", "--ff-only", str(other), "HEAD")
        self.stage("x.c", "int x;\n")
        output = self.git("commit", "-m", "code")
        self.assertIn("requirements.txt change is not your own edit", output)
        self.assertIn("1 project command(s) exited successfully", output)

    def test_a_setup_version_survives_many_later_edits(self):
        self.make_project("test:\n\ttrue\n")
        branch = self.git("branch", "--show-current").strip()
        self.git("checkout", "-qb", "busy")
        for number in range(20):
            self.stage("Makefile", f"# {number}\ntest:\n\ttrue\n")
            self.assertIn("fuselier: approved your Makefile change", self.git("commit", "-m", f"edit {number}"))
        self.git("checkout", "-q", branch)
        self.stage("Makefile", "# release\ntest:\n\ttrue\n")
        self.stage("fail", "")
        output = self.git("commit", "-m", "release fix", ok=False)
        self.assertIn("fuselier: approved your Makefile change", output)
        self.assertIn("'make' failed (1)", output)

    def test_forward_resets_follow_the_tip(self):
        self.make_project("test:\n\ttrue\n")
        other = self.other_clone()
        self.commit_in(other, "notes.txt", "theirs\n")
        self.git("fetch", "-q", str(other), "HEAD")
        self.git("reset", "-q", "--hard", "FETCH_HEAD")
        self.stage("Makefile", "test:\n\ttrue\nlint:\n\ttrue\n")
        self.assertIn("approved new checks from your Makefile change", self.git("commit", "-m", "lint"))
        self.commit_in(other, "Makefile", "test:\n\ttrue\ntypecheck:\n\ttrue\n")
        self.git("fetch", "-q", str(other), "HEAD")
        self.git("reset", "-q", "--hard", "FETCH_HEAD")
        self.stage("Makefile", "# mine\ntest:\n\ttrue\ntypecheck:\n\ttrue\n")
        self.assert_waits(self.git("commit", "-m", "comment"))
        self.assertEqual(self.ran(), ["-f Makefile lint", "-f Makefile lint", "-f Makefile test", "-f Makefile test"])

    def test_restoring_a_declined_target_keeps_it_skipped(self):
        approval = self.make_project("lint:\n\ttrue\ntest:\n\ttrue\n", answer="1\n\nyes\n")
        self.assertEqual(json.loads(approval.read_text())["skipped"], [[".", "make", "lint"]])
        self.stage("Makefile", "test:\n\ttrue\n")
        self.cli("check")
        self.git("restore", "--staged", "--worktree", "Makefile")
        self.stage("x.c", "int x;\n")
        self.git("commit", "-m", "code")
        self.assertEqual(self.ran(), ["-f Makefile test", "-f Makefile test"])
        self.assertNotIn("lint", [argv[-1] for _, _, argv in json.loads(approval.read_text())["checks"]])

    def conflicting_branch(self):
        branch = self.git("branch", "--show-current").strip()
        self.git("checkout", "-qb", "side")
        self.stage("notes.txt", "side\n")
        self.stage("Makefile", "test:\n\ttrue\n")
        self.git("commit", "-qm", "side", "--no-verify")
        self.git("checkout", "-q", branch)
        self.stage("notes.txt", "main\n")
        self.git("commit", "-qm", "main")
        return branch

    def test_rebase_in_progress_waits_for_review(self):
        self.make_project()
        branch = self.conflicting_branch()
        self.git("checkout", "-q", "side")
        self.git("rebase", branch, ok=False)
        self.stage("notes.txt", "both\n")
        self.stage("Makefile", "test:\n\ttrue\nlint:\n\ttrue\n")
        self.assert_waits(self.cli("check"), added=True)
        self.assertEqual(self.ran(), [])

    def test_cherry_pick_waits_for_review(self):
        self.make_project()
        self.conflicting_branch()
        self.git("cherry-pick", "side", ok=False)
        self.stage("notes.txt", "both\n")
        self.assert_waits(self.git("commit", "--no-edit"), added=True)
        self.assertEqual(self.ran(), [])

    def test_auto_approval_keeps_the_existing_approval_rather_than_drop_a_check(self):
        manual = [".", "*.txt", sys.executable, "-c", "open('ran-manual', 'w')"]
        approval = self.make_project("test:\n\ttrue\nlint:\n\ttrue\n", manual)
        before = approval.read_bytes()
        self.stage("Makefile", "test:\n\ttrue\n")
        self.stage("notes.txt", "changed\n")
        self.stage("fail", "")
        output = self.git("commit", "-m", "drop lint", ok=False)
        self.assertIn("fuselier: new checks wait for review because approving your Makefile change would drop the check "
                      "make -f Makefile lint. The approved checks still run, except make -f Makefile lint. To review, run: ", output)
        self.assertIn("'make' failed (1)", output)
        self.git("rm", "-q", "--cached", "fail")
        (self.root / "fail").unlink()
        output = self.git("commit", "-m", "drop lint")
        self.assertIn("ran-manual", output)
        self.assertEqual(self.ran(), ["-f Makefile test", "-f Makefile test"])
        self.assertEqual({key: value for key, value in json.loads(approval.read_text()).items() if key != "trusted"},
                         {key: value for key, value in json.loads(before).items() if key != "trusted"})
        self.assertIn("approving your Makefile change would drop", self.git("commit", "--allow-empty", "-m", "still own"))
        self.stage("Makefile", "test:\n\ttrue\nlint:\n\ttrue\ntypecheck:\n\ttrue\n")
        output = self.git("commit", "-m", "add typecheck")
        self.assertIn("fuselier: approved new checks from your Makefile change: make -f Makefile typecheck\n", output)
        self.assertIn([".", "manual:*.txt", manual[2:]], json.loads(approval.read_text())["checks"])


class Installer(unittest.TestCase):
    SHELL = ("sh", "uname", "id", "sed", "tr", "cat", "mktemp", "stty", "dd", "sha256sum", "iconv", "wc", "find", "cmp",
             "dirname", "tail", "head", "grep", "rm", "mkdir", "readlink")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="fuselier installer ")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / "home"
        self.home.mkdir()
        self.source = Path(tmp.name) / "fuselier"
        self.bin = Path(tmp.name) / "bin"
        self.bin.mkdir()
        repo = Path(__file__).resolve().parent
        for name in ("install.sh", "install.ps1", "tools.py", "checks.py", "AGENTS.md",
                     ".agents/skills/fuselier-correct/SKILL.md", ".agents/skills/fuselier-verify/SKILL.md"):
            (self.source / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(repo / name, self.source / name)
        prefixes = ("GIT_", "CLAUDE_", "CODEX_", "PI_", "OPENCODE_", "XDG_", "NO_COLOR", "COLORTERM", "WT_SESSION")
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(prefixes)}
        self.env.update(HOME=str(self.home), USERPROFILE=str(self.home), LANG="C.UTF-8", TERM="xterm-256color",
                        GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        self.env["PATH"] = os.pathsep.join(folder for folder in self.env["PATH"].split(os.pathsep) if not any(
            shutil.which(name, path=folder) for name in ("claude", "codex")))

    def installer(self, *args):
        if os.name == "nt":
            return ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(self.source / "install.ps1"),
                    *args]
        return ["sh", str(self.source / "install.sh"), *args]

    def run_installer(self, answers, *args, cwd=None):
        result = subprocess.run(self.installer(*args), input=answers, env=self.env, capture_output=True, text=True,
                                encoding="utf-8", cwd=cwd or self.home)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("\033", result.stdout)
        return result.stdout

    def project(self, hook=None, name="my project", files=True):
        project = self.home.parent / name
        subprocess.run(["git", "init", "-q", str(project)], check=True, env=self.env)
        for args in (["config", "user.name", "Test"], ["config", "user.email", "test@example.invalid"]):
            subprocess.run(["git", *args], cwd=project, check=True, env=self.env)
        if files:
            self.stage(project, "notes.txt", "notes\n")
        if hook:
            (project / ".git/hooks/pre-commit").write_text(hook, newline="\n")
            os.chmod(project / ".git/hooks/pre-commit", 0o755)
        return project

    def stage(self, project, name, text):
        (project / name).parent.mkdir(parents=True, exist_ok=True)
        (project / name).write_text(text, newline="\n", encoding="utf-8")
        subprocess.run(["git", "add", name], cwd=project, check=True, env=self.env)

    def stub(self, name, script, folder=None):
        folder = folder or self.bin
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / (name + ".cmd" if os.name == "nt" else name)
        path.write_text("@exit /b 0\r\n" if os.name == "nt" else "#!/bin/sh\n" + script, newline="")
        path.chmod(0o755)
        return path

    def sandbox(self, *folders, tools=()):
        if os.name == "nt":
            return os.pathsep.join([*map(str, folders), str(Path(shutil.which("git")).parent)])
        for name in ("git", *tools):
            if (found := shutil.which(name)) and not (self.bin / name).exists():
                (self.bin / name).symlink_to(found)
        return os.pathsep.join([*map(str, folders), str(self.bin)])

    @staticmethod
    def digest(plan):
        return plan.rsplit("digest\t", 1)[1].strip()

    def tools(self, *args, ok=True, python=sys.executable):
        result = subprocess.run([python, "-I", "-S", "-B", str(self.source / "tools.py"), *args], env=self.env,
                                capture_output=True, text=True, encoding="utf-8", cwd=self.home)
        self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def test_docs_name_the_clone_folder_for_every_local_installer_command(self):
        local = re.compile(r"`(sh |\.\\)(un)?install\.(sh|ps1)")
        repo = Path(__file__).resolve().parent
        for name in ("README.md", "PRINCIPLES.md"):
            for sentence in re.split(r"(?<=[.!?])\s+", (repo / name).read_text(encoding="utf-8")):
                if local.search(sentence):
                    with self.subTest(name=name, sentence=sentence[:60]):
                        self.assertIn("clone's own folder", sentence)

    def test_plain_when_piped(self):
        output = self.run_installer("\n1\n\n\n\n")
        for line in ("How should fuselier work with you?", "Review and confirm", "Continue? [Y/n] ", "Setup finished",
                     "No project was set up. To set one up, run this inside it:", "Then try: "):
            self.assertIn(line, output)
        rerun = (f"& '{self.source / 'install.ps1'}'" if os.name == "nt" else f"sh '{self.source / 'install.sh'}'")
        self.assertIn(f"\n  {rerun}\n", output)
        self.assertTrue((self.home / ".claude" / "CLAUDE.md").is_file())
        self.assertFalse((self.home / ".fuselier").exists())

    def offline_download(self, *tools):
        import tarfile
        archive = self.home.parent / "main.tar.gz"
        with tarfile.open(archive, "w:gz") as bundle:
            bundle.add(self.source, arcname="fuselier-main")
        log = self.home.parent / "fetch.log"
        hsts = ('[ "$1" = --help ] && { echo "  --no-hsts  disable HSTS"; exit 0; }\n'
                'case " $* " in *" --no-hsts "*) ;; *) : > "$HOME/.wget-hsts" ;; esac\n')
        for name in tools:
            self.stub(name, (hsts if name == "wget" else "") + f'printf "%s\\n" "$*" >> {shlex.quote(str(log))}\n'
                            'while [ "$#" -gt 1 ]; do case $1 in -o|-O) out=$2 ;; esac; shift; done\n'
                            f'cp {shlex.quote(str(archive))} "$out"\n')
        self.tmp = self.home.parent / "tmp"
        self.tmp.mkdir()
        return log

    def home_entries(self):
        return [path.name for path in self.home.iterdir() if path.name != "AppData"]

    def one_liner(self, *args):
        return ["sh", "-c", 'script=$1; shift; exec sh -s -- "$@" < "$script"', "sh", str(self.source / "install.sh"), *args]

    def iex(self, *args, **env):
        script = str(self.source / "install.ps1").replace("'", "''")
        command = (f"[IO.File]::ReadAllText('{script}') | iex" if not args else
                   f"& ([scriptblock]::Create([IO.File]::ReadAllText('{script}'))) {' '.join(args)}")
        command = f"try {{ {command} }} catch {{ 'stopped: ' + $_.Exception.Message }}; 'shell still open'"
        return subprocess.run(["powershell.exe", "-NoProfile", "-Command", command], input="", env=dict(self.env, **env),
                              capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=self.home)

    @unittest.skipIf(os.name == "nt", "needs a POSIX pseudo-terminal")
    def test_one_liner_sets_up_cancels_and_reruns_from_a_temporary_copy(self):
        log = self.offline_download("curl")
        path = self.sandbox(tools=(*self.SHELL, "tar", "gzip", "cp"))
        keys = [(b"(Enter keeps Balanced): ", b"\r"), (b"Choose 1-3 (Enter for none): ", b"1\r"),
                (b"Project folder: ", b"\r")]
        output, code, _ = self.terminal(self.one_liner(), [*keys, (b"Continue? [Y/n] ", b"n\r")], NO_COLOR="1",
                                        PATH=path, TMPDIR=str(self.tmp))
        self.assertEqual(code, 0, output)
        self.assertIn("Downloading fuselier (main) from https://github.com/dimitritholen/fuselier", output)
        self.assertIn("Cancelled. Nothing changed.", output)
        self.assertEqual(self.home_entries(), [])
        self.assertEqual(list(self.tmp.iterdir()), [])
        self.assertIn("https://github.com/dimitritholen/fuselier/archive/refs/heads/main.tar.gz", log.read_text())
        for attempt in ("fresh", "unchanged"):
            output, code, _ = self.terminal(self.one_liner(), [*keys, (b"Continue? [Y/n] ", b"\r")], NO_COLOR="1",
                                            PATH=path, TMPDIR=str(self.tmp))
            self.assertEqual(code, 0, output)
            self.assertIn("Setup finished", output)
            self.assertIn("\n  curl -fsSL https://raw.githubusercontent.com/dimitritholen/fuselier/main/install.sh | sh\r\n",
                          output.replace("\r\r\n", "\r\n"))
            self.assertNotIn(str(self.tmp), output)
            self.assertEqual(list(self.tmp.iterdir()), [])
            rules = (self.home / ".claude" / "CLAUDE.md").read_bytes()
            if attempt == "fresh":
                first = rules
            else:
                self.assertIn("Claude Code is up to date", output)
                self.assertEqual(rules, first)

    @unittest.skipIf(os.name == "nt", "needs a POSIX pseudo-terminal")
    def test_one_liner_with_wget_keeps_the_home_folder_unchanged(self):
        log = self.offline_download("wget")
        path = self.sandbox(tools=(*self.SHELL, "tar", "gzip", "cp"))
        output, code, _ = self.terminal(self.one_liner(), [(b"(Enter keeps Balanced): ", b"\x04")], NO_COLOR="1",
                                        PATH=path, TMPDIR=str(self.tmp))
        self.assertEqual(code, 0, output)
        self.assertIn("Cancelled. Nothing changed.", output)
        self.assertIn("--no-hsts", log.read_text())
        self.assertEqual(self.home_entries(), [])
        self.assertEqual(list(self.tmp.iterdir()), [])

    @unittest.skipIf(os.name == "nt", "POSIX one-liner")
    def test_one_liner_without_a_terminal_changes_nothing(self):
        log = self.offline_download("curl")
        env = dict(self.env, PATH=self.sandbox(tools=(*self.SHELL, "tar", "gzip", "cp")), TMPDIR=str(self.tmp))
        with (self.source / "install.sh").open("rb") as script:
            result = subprocess.run(["sh"], stdin=script, env=env, capture_output=True, text=True, cwd=self.home,
                                    start_new_session=True)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("asks its questions in a terminal", result.stderr)
        self.assertIn("Nothing changed.", result.stderr)
        self.assertFalse(log.exists())
        self.assertEqual(list(self.tmp.iterdir()), [])
        self.assertEqual(self.home_entries(), [])

    @unittest.skipIf(os.name == "nt", "needs a POSIX pseudo-terminal")
    def test_one_liner_explains_a_missing_tool_or_failed_download(self):
        self.offline_download()
        tools = (*self.SHELL, "tar", "gzip", "cp")
        cases = (("no curl or wget", (), "fuselier needs curl or wget to download."),
                 ("failed download", ("curl",), "Download failed: https://github.com/dimitritholen/fuselier/archive/"
                                                "refs/heads/main.tar.gz"))
        for case, stubs, message in cases:
            with self.subTest(case=case):
                for name in stubs:
                    self.stub(name, "echo 'curl: (22) The requested URL returned error: 404' >&2\nexit 22\n")
                output, code, _ = self.terminal(self.one_liner(), [], NO_COLOR="1", PATH=self.sandbox(tools=tools),
                                                TMPDIR=str(self.tmp))
                self.assertEqual(code, 1, output)
                self.assertIn(message, output)
                self.assertIn("Nothing changed.", output)
                self.assertEqual(list(self.tmp.iterdir()), [])
                self.assertEqual(self.home_entries(), [])
        self.bin.joinpath("tar").unlink()
        output, code, _ = self.terminal(self.one_liner(), [], NO_COLOR="1", PATH=str(self.bin), TMPDIR=str(self.tmp))
        self.assertEqual(code, 1, output)
        self.assertIn("fuselier needs tar to unpack the download.", output)

    @unittest.skipIf(os.name == "nt", "POSIX one-liner")
    def test_truncated_one_liner_runs_nothing(self):
        log = self.offline_download("curl")
        env = dict(self.env, PATH=self.sandbox(tools=(*self.SHELL, "tar", "gzip", "cp", "bash")), TMPDIR=str(self.tmp))
        data = (self.source / "install.sh").read_bytes()
        self.assertTrue(data.startswith(b"#!/bin/sh\n{\n"))
        self.assertTrue(data.endswith(b'\nfuselier "$@"\n}\n'))
        lines = [n for n in range(len(data)) if data[n - 1:n] == b"\n"]
        tail = len(data) - len(b'fuselier "$@"\n}\n') - 1
        cuts = sorted({*lines[3::40], *range(tail, len(data) - 1)})
        shells = ["sh"] + (["bash"] if shutil.which("bash", path=env["PATH"]) and os.name != "nt" else [])
        for shell in shells:
            for cut in cuts:
                with self.subTest(shell=shell, cut=cut):
                    result = subprocess.run([shell, "-s", "--", "--uninstall"], input=data[:cut], env=env,
                                            capture_output=True, cwd=self.home)
                    self.assertEqual(result.stdout, b"")
                    self.assertNotEqual(result.returncode, 0)
                    self.assertRegex(result.stderr.decode(), re.compile(r"syntax error|unexpected|unterminated", re.I))
        self.assertFalse(log.exists())
        self.assertEqual(self.home_entries(), [])

    def test_one_liner_refuses_a_ref_that_is_not_a_branch_name(self):
        for ref in ("../main", "main;rm", "-x", "a//b"):
            with self.subTest(ref=ref):
                if os.name == "nt":
                    result = self.iex(FUSELIER_REF=ref)
                    self.assertIn("shell still open", result.stdout)
                else:
                    result = subprocess.run(self.one_liner(), env=dict(self.env, FUSELIER_REF=ref), capture_output=True,
                                            text=True, cwd=self.home)
                    self.assertEqual(result.returncode, 1)
                self.assertIn(f"FUSELIER_REF is not a branch name: {ref}", result.stdout + result.stderr)
                self.assertEqual(self.home_entries(), [])

    @unittest.skipUnless(os.name == "nt", "PowerShell one-liner")
    def test_iex_one_liner_without_a_console_keeps_the_shell_open(self):
        self.tmp = self.home.parent / "tmp"
        self.tmp.mkdir()
        for args in ((), ("--customize",)):
            with self.subTest(args=args):
                result = self.iex(*args, TEMP=str(self.tmp), TMP=str(self.tmp))
                self.assertIn("stopped: fuselier asks its questions in a terminal", result.stdout, result.stderr)
                self.assertIn("Nothing changed.", result.stdout)
                self.assertTrue(result.stdout.rstrip().endswith("shell still open"), result.stdout + result.stderr)
                self.assertEqual(list(self.tmp.iterdir()), [])
                self.assertEqual(self.home_entries(), [])

    @unittest.skipIf(os.name == "nt", "POSIX one-liner")
    def test_downloaded_copy_prints_wget_without_its_hsts_file(self):
        self.offline_download("wget")
        self.env.update(FUSELIER_ARCHIVE_REF="main", PATH=self.sandbox(tools=self.SHELL))
        output = self.run_installer("\n1\n\n\n\n")
        self.assertIn("\n  wget -q --no-hsts -O- https://raw.githubusercontent.com/dimitritholen/fuselier/main/install.sh | sh\n",
                      output)

    @unittest.skipUnless(os.name == "nt", "PowerShell one-liner")
    def test_downloaded_copy_starts_in_the_folder_it_was_given(self):
        project = self.project(name="Team [1] project")
        self.env.update(FUSELIER_ARCHIVE_REF="main", FUSELIER_ARCHIVE_START=str(project))
        output = self.run_installer("\n1\nn\n")
        self.assertNotIn("Project folder: ", output)
        self.assertIn("Team [1] project", output)
        self.assertIn("Cancelled. Nothing changed.", output)

    @unittest.skipUnless(os.name == "nt", "PowerShell one-liner")
    def test_downloaded_copy_starts_its_tools_with_the_callers_execution_policy(self):
        log = self.home.parent / "policy.log"
        (self.source / "tools.py").write_text(
            f"import os\nopen({str(log)!r}, 'a').write(os.environ.get('PSExecutionPolicyPreference', '-') + '\\n')\n")
        self.env.pop("PSExecutionPolicyPreference", None)
        for policy in ("", "RemoteSigned"):
            with self.subTest(policy=policy):
                log.unlink(missing_ok=True)
                self.env.update(FUSELIER_ARCHIVE_REF="main", FUSELIER_ARCHIVE_POLICY=policy)
                self.assertIn("Verified Python 3.11+", self.run_installer("\n1\n", "--customize"))
                self.assertEqual(log.read_text(), (policy or "-") + "\n")

    def one_liner_rerun(self):
        raw = "https://raw.githubusercontent.com/dimitritholen/fuselier/main/install"
        return (f"irm {raw}.ps1 | iex" if os.name == "nt" else
                f"curl -fsSL {raw}.sh | sh" if shutil.which("curl", path=self.env["PATH"]) else
                f"wget -q --no-hsts -O- {raw}.sh | sh" if "--no-hsts" in subprocess.run(
                    [shutil.which("wget", path=self.env["PATH"]), "--help"], stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT, text=True).stdout
                else f"wget -qO- {raw}.sh | sh")

    def test_downloaded_copy_prints_the_one_liner(self):
        self.env["FUSELIER_ARCHIVE_REF"] = "main"
        output = self.run_installer("\n1\n\n\n\n")
        rerun = self.one_liner_rerun()
        self.assertIn(f"\n  {rerun}\n", output)
        self.assertIn("from GitHub (main), in a temporary folder removed after setup", output)
        self.assertNotIn("Checking fuselier origin", output)
        self.assertNotIn(str(self.source), output)
        self.assertTrue((self.home / ".claude" / "CLAUDE.md").is_file())
        project = self.project()
        output = self.run_installer("\n1\nn\n", cwd=project)
        self.assertIn("Cancelled. Nothing changed.", output)
        result = subprocess.run(self.installer("--tools", str(project)), env=self.env, capture_output=True, text=True,
                                encoding="utf-8", errors="replace", cwd=self.home)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("--tools needs a fuselier clone.", result.stdout + result.stderr)

    def test_waiting_review_names_the_installer_that_set_up_the_project(self):
        clone = f"& '{self.source / 'install.ps1'}'" if os.name == "nt" else f"sh '{self.source / 'install.sh'}'"
        for ref, rerun in (("", clone), ("main", self.one_liner_rerun())):
            with self.subTest(ref=ref):
                self.env["FUSELIER_ARCHIVE_REF"] = ref
                project = self.project(name=f"project {ref or 'clone'}")
                self.run_installer("\n\n\n", cwd=project)
                git = ["git", "-C", str(project), "commit", "-qm"]
                self.stage(project, "notes.txt", "first\n")
                result = subprocess.run([*git, "first"], env=self.env, capture_output=True, text=True, encoding="utf-8")
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn(f"including 'notes.txt'. To review coverage, run: {rerun}\n", result.stderr)
                self.stage(project, "Makefile", "test:\n\ttrue\n")
                subprocess.run([*git, "make", "--no-verify"], check=True, env=self.env)
                self.stage(project, "notes.txt", "changed\n")
                result = subprocess.run([*git, "notes"], env=self.env, capture_output=True, text=True, encoding="utf-8")
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn("fuselier: new checks wait for review because the Makefile change is not your own edit", result.stderr)
                self.assertIn(f". To review, run: {rerun}\n", result.stderr)
                self.assertIn("including 'notes.txt'.\n", result.stderr)
                self.assertEqual(result.stderr.count(rerun), 1, result.stderr)

    def snapshot(self, *folders):
        return {path: path.read_bytes() if path.is_file() else None for folder in folders for path in folder.rglob("*")
                if not path.is_relative_to(self.home / "AppData")}

    def test_cancel_writes_nothing(self):
        project = self.project(hook="#!/bin/sh\ntrue\n")
        self.stage(project, "Makefile", "test:\n\ttrue\n")
        self.stub("make", "exit 0\n")
        self.env["PATH"] = str(self.bin) + os.pathsep + self.env["PATH"]
        (self.home / ".claude").mkdir()
        (self.home / ".claude" / "settings.json").write_text('{"hooks": {}}\n')
        before = self.snapshot(project, self.home)
        for seeded in (project / ".git/hooks/pre-commit", project / "Makefile", self.home / ".claude" / "settings.json"):
            self.assertIn(seeded, before)
        output = self.run_installer("3\n1\nn\n", cwd=project)
        self.assertIn("Cancelled. Nothing changed.", output)
        self.assertIn("Continue? [Y/n]", output)
        self.assertEqual(self.snapshot(project, self.home), before)

    def test_customize_keeps_old_menu(self):
        output = self.run_installer("1\n\nyes\n\n", "--customize")
        for line in ("Guidance and skills only.", "Type yes to apply: ", "Selected profiles verified on disk.",
                     "Optional setup skipped."):
            self.assertIn(line, output)

    def test_project_inside_is_used_and_kept_hook_is_explained(self):
        project = self.project(hook="#!/bin/sh\ntrue\n")
        output = self.run_installer("\n\n\n", cwd=project)
        self.assertNotIn("Project folder: ", output)
        self.assertIn("Existing Git hook kept.", output)
        self.assertIn("Your own pre-commit hook was kept.", output)
        self.assertIn("No checks were detected. To add one, run:", output)
        launcher = (project / ".git/fuselier-pre-commit").as_posix()
        line = f"'{launcher}' || exit 1"
        self.assertIn(f"\n  {line}\n", output)
        with (project / ".git/hooks/pre-commit").open("a", newline="\n") as hook:
            hook.write(line + "\n")
        commit = subprocess.run(["git", "commit", "-qm", "first"], cwd=project, env=self.env, capture_output=True,
                                text=True, encoding="utf-8")
        self.assertEqual(commit.returncode, 0, commit.stdout + commit.stderr)
        self.assertIn("fuselier: staged Git check passed.", commit.stdout + commit.stderr)

    @unittest.skipUnless(shutil.which("make"), "needs make")
    def test_trust_line_names_detected_checks(self):
        project = self.project()
        (project / "Makefile").write_text("test:\n\ttrue\n", newline="\n")
        subprocess.run(["git", "add", "Makefile"], cwd=project, check=True, env=self.env)
        plan = self.tools("plan", "Balanced", str(project), "-")
        self.assertIn("row\tChecks\tmake -f Makefile test in ./", plan)
        self.assertIn("trust\tfuselier will run this project's checks automatically with your permissions", plan)
        self.assertNotIn("trust\t", self.tools("plan", "Guided", str(project), "-"))

    def test_default_plan_matches_level(self):
        project = self.project()
        guided = self.tools("plan", "Guided", str(project), "claude")
        self.assertIn("row\tWrites\t.git/fuselier-pre-commit (on-demand launcher)", guided)
        self.assertNotIn("trust\t", guided)
        self.assertNotIn("completion hook", guided)
        digest = guided.rsplit("digest\t", 1)[1].strip()
        self.assertIn("the project changed after the summary. Nothing written.",
                      self.tools("apply", "Balanced", str(project), "claude", digest, ok=False))
        self.assertFalse((self.home / ".fuselier").exists())
        self.tools("apply", "Guided", str(project), "claude", digest)
        self.assertTrue((project / ".git/fuselier-pre-commit").is_file())
        self.assertFalse((project / ".git/hooks/pre-commit").exists())
        self.assertFalse((self.home / ".claude" / "settings.json").exists())
        self.assertEqual((self.home / ".fuselier" / "level").read_text(), "Guided")
        balanced = self.tools("plan", "Balanced", str(project), "claude")
        self.assertIn("trust\tChecks you add to this project later will run automatically with your permissions, in this "
                      "clone and all its linked worktrees. Continue only for a project you trust.", balanced)
        self.assertIn("Updates the existing approval for this clone.", balanced)
        self.assertIn("fuselier-pre-commit. Remove any calls to it from your own hooks.", balanced)
        result = self.tools("apply", "Balanced", str(project), "claude", balanced.rsplit("digest\t", 1)[1].strip())
        self.assertIn("done\tProject", result)
        self.assertTrue((project / ".git/hooks/pre-commit").is_file())
        self.assertFalse((project / ".git/fuselier-pre-commit").exists())
        self.assertIn("Stop", json.loads((self.home / ".claude" / "settings.json").read_text())["hooks"])

    def apply_with_home(self, name, clients="claude"):
        self.home = self.home.parent / name
        self.home.mkdir()
        self.env.update(HOME=str(self.home), USERPROFILE=str(self.home))
        project = self.project(name=f"project for {len(name)}")
        plan = self.tools("plan", "Balanced", str(project), clients)
        return self.tools("apply", "Balanced", str(project), clients, self.digest(plan))

    @staticmethod
    def unspaced_python():
        return next((python for python in (sys.executable, getattr(sys, "_base_executable", ""))
                     if python and " " not in python), None)

    def spaced_python(self):
        venv = self.home.parent / "Anna Lee" / "venv"
        subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(venv)], check=True, capture_output=True)
        return str(venv / "Scripts" / "python.exe")

    def codex_setup(self, python, check=True, name="my project"):
        project = self.project(name=name)
        self.stage(project, "say.py", "print('say.py ran')\nraise SystemExit(1)\n")
        plan = self.tools("plan", "Balanced", str(project), "claude,codex", python=python)
        self.assertIn("Codex CLI: Added", self.tools("apply", "Balanced", str(project), "claude,codex", self.digest(plan),
                                                     python=python))
        if check:
            self.enable_check(project, python)
        (project / "notes.txt").write_text("edited\n")
        return project

    def enable_check(self, project, python):
        return subprocess.run([python, "-X", "utf8", "-I", "-S", str(self.source / "checks.py"), "enable", "--dev"], cwd=project,
                       env=self.env, input=json.dumps([".", "*", python, "say.py"]) + "\n\nyes\n", text=True,
                       capture_output=True, check=True).stdout

    def codex_entry(self):
        return json.loads((self.home / ".codex/hooks.json").read_bytes())["hooks"]["Stop"]

    def codex_handler(self):
        return next(group["hooks"][0] for group in self.codex_entry() if "checks.py" in group["hooks"][0]["command"])

    def run_codex_hook(self, project, shell="powershell.exe"):
        handler = self.codex_handler()
        script = (handler.get("commandWindows", handler["command"])
                  + "\nif ($?) { exit 0 }\nif ($LASTEXITCODE) { exit $LASTEXITCODE }\nexit 1")
        event = json.dumps(dict(cwd=str(project), hook_event_name="Stop", stop_hook_active=False))
        result = subprocess.run([shell, "-NoProfile", "-Command", script], input=event, cwd=project, env=self.env,
                                capture_output=True, text=True, encoding="utf-8", errors="replace")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("warning", result.stdout)

    def previous_codex_entry(self, receipt=True):
        state = next(self.home.glob(".fuselier/*/checks.py")).parent
        previous = {"hooks": [{k: v for k, v in self.codex_handler().items() if k != "commandWindows"}]}
        user = {"hooks": [{"type": "command", "command": "echo user"}]}
        (self.home / ".codex/hooks.json").write_text(json.dumps({"hooks": {"Stop": [user, previous, user]}}))
        marker = next(state.glob("codex-*.hook"))
        if receipt:
            marker.write_text(hashlib.sha256(json.dumps(previous, sort_keys=True).encode()).hexdigest())
        else:
            marker.unlink()
        return previous

    @unittest.skipUnless(os.name == "nt", "Codex uses PowerShell for hooks on Windows")
    def test_codex_hook_runs_in_powershell_with_a_spaced_python(self):
        project = self.codex_setup(self.spaced_python())
        claude = json.loads((self.home / ".claude/settings.json").read_bytes())["hooks"]["Stop"][-1]["hooks"][0]
        self.assertNotIn("commandWindows", claude)
        for shell in ["powershell.exe", *filter(None, [shutil.which("pwsh")])]:
            self.run_codex_hook(project, shell)
        self.assertTrue(self.codex_entry()[-1]["hooks"][0]["commandWindows"].startswith('& "'))

    @unittest.skipUnless(os.name == "nt", "Codex uses PowerShell for hooks on Windows")
    def test_previous_codex_hook_is_updated_in_place(self):
        python = self.spaced_python()
        project = self.codex_setup(python, check=False)
        current = self.codex_entry()[-1]
        self.previous_codex_entry()
        plan = self.tools("plan", "Balanced", str(project), "claude,codex", python=python)
        self.assertIn("hooks.json (updated Codex CLI completion hook)", plan)
        self.assertIn("settings.json (Claude Code completion hook)", plan)
        result = self.tools("apply", "Balanced", str(project), "claude,codex", self.digest(plan), python=python)
        self.assertIn("Codex CLI: Updated. Restart and review host approval", result)
        self.assertEqual(self.codex_entry()[1], current)
        self.assertEqual(self.codex_entry()[0], self.codex_entry()[2])
        self.enable_check(project, python)
        self.run_codex_hook(project)
        self.previous_codex_entry()
        review = subprocess.run([python, "-I", "-S", "-B", str(self.source / "tools.py")], input=f"3\n{project}\n4\n1\n2\nyes\n",
                                env=self.env, capture_output=True, text=True, encoding="utf-8", cwd=self.home).stdout
        self.assertIn("Update one completion hook in", review)
        self.assertIn("Adds a PowerShell form for Codex on Windows: & ", review)
        self.assertIn("Updated. Restart and review host approval", review)
        self.assertEqual(self.codex_entry()[1], current)

    @unittest.skipUnless(os.name == "nt", "Codex uses PowerShell for hooks on Windows")
    def test_installer_summary_names_the_codex_hook_update(self):
        python = self.spaced_python()
        project = self.codex_setup(python, check=False)
        self.previous_codex_entry()
        for name in ("claude", "codex"):
            self.stub(name, "exit 0\n")
        self.env["PATH"] = os.pathsep.join([str(self.bin), str(Path(python).parent), self.env["PATH"]])
        output = self.run_installer("\n\n", cwd=project)
        summary = output[output.index("Review and confirm"):output.index("Continue? [Y/n]")]
        self.assertRegex(summary, r"\.codex[\\/] +AGENTS\.md, hooks\.json \(updated completion hook\)\n")
        self.assertRegex(summary, r"\.claude[\\/] +CLAUDE\.md, settings\.json \(completion hook\)\n")
        self.assertIn("Codex CLI: Updated. Restart and review host approval", output)
        self.assertIn("commandWindows", self.codex_handler())

    def test_printed_codex_snippet_matches_the_registered_entry(self):
        for number, python in enumerate([self.unspaced_python(), *([self.spaced_python()] if os.name == "nt" else [])]):
            with self.subTest(python=python):
                if python is None:
                    self.skipTest("no Python without a space in its path for the control")
                project = self.codex_setup(python, check=False, name=f"project {number}")
                lines = self.enable_check(project, python).splitlines()
                header = next(line for line in lines if line.startswith(("Codex (", "Claude Code or Codex (")))
                printed = json.loads(lines[lines.index(header) + 1])["hooks"]["Stop"]
                command = printed[0]["hooks"][0]["command"]
                self.assertEqual(printed, [group for group in self.codex_entry() if group["hooks"][0]["command"] == command])
                self.assertEqual(" " in python, "commandWindows" in printed[0]["hooks"][0])

    def test_codex_hook_without_a_space_is_unchanged(self):
        python = self.unspaced_python()
        if python is None:
            self.skipTest("no Python without a space in its path")
        project = self.codex_setup(python, check=False)
        before = (self.home / ".codex/hooks.json").read_bytes()
        self.assertNotIn(b"commandWindows", before)
        plan = self.tools("plan", "Balanced", str(project), "claude,codex", python=python)
        self.assertIn("hooks.json (Codex CLI completion hook)", plan)
        self.assertIn("Codex CLI: Already present", self.tools("apply", "Balanced", str(project), "claude,codex",
                                                               self.digest(plan), python=python))
        self.assertEqual((self.home / ".codex/hooks.json").read_bytes(), before)

    @unittest.skipUnless(os.name == "nt", "Codex uses PowerShell for hooks on Windows")
    def test_foreign_or_edited_codex_entry_stays_a_conflict(self):
        python = self.spaced_python()
        project = self.codex_setup(python, check=False)
        self.previous_codex_entry(receipt=False)
        foreign = (self.home / ".codex/hooks.json").read_bytes()
        plan = self.tools("plan", "Balanced", str(project), "claude,codex", python=python)
        result = self.tools("apply", "Balanced", str(project), "claude,codex", self.digest(plan), python=python)
        self.assertIn("Codex CLI: Skipped. conflicting entry or receipt", result)
        self.assertEqual((self.home / ".codex/hooks.json").read_bytes(), foreign)
        state = next(self.home.glob(".fuselier/*/checks.py")).parent
        previous = json.loads(foreign)["hooks"]["Stop"][1]
        edited = {"hooks": [dict(previous["hooks"][0], timeout=60)]}
        (self.home / ".codex/hooks.json").write_text(json.dumps({"hooks": {"Stop": [edited]}}))
        marker = hashlib.sha256(os.fsencode(str(self.home / ".codex/hooks.json"))).hexdigest()
        (state / f"codex-{marker}.hook").write_text(hashlib.sha256(json.dumps(previous, sort_keys=True).encode()).hexdigest())
        plan = self.tools("plan", "Balanced", str(project), "claude,codex", python=python)
        result = self.tools("apply", "Balanced", str(project), "claude,codex", self.digest(plan), python=python)
        self.assertIn("Codex CLI: Skipped. conflicting entry or receipt", result)
        floating = {"hooks": [dict(previous["hooks"][0], timeout=120.0)]}
        (self.home / ".codex/hooks.json").write_text(json.dumps({"hooks": {"Stop": [floating]}}))
        plan = self.tools("plan", "Balanced", str(project), "claude,codex", python=python)
        result = self.tools("apply", "Balanced", str(project), "claude,codex", self.digest(plan), python=python)
        self.assertIn("Codex CLI: Skipped. conflicting entry or receipt", result)
        self.assertIn('"timeout": 120.0', (self.home / ".codex/hooks.json").read_text())

    @unittest.skipUnless(os.name == "nt", "Codex uses PowerShell for hooks on Windows")
    def test_planned_conflict_never_becomes_an_unreviewed_update(self):
        python = self.spaced_python()
        project = self.codex_setup(python, check=False)
        self.previous_codex_entry()
        marker = next(self.home.glob(".fuselier/*/codex-*.hook"))
        genuine = marker.read_text()
        marker.write_text("0" * 64)
        plan = self.tools("plan", "Balanced", str(project), "claude,codex", python=python)
        self.assertIn("hooks.json (Codex CLI completion hook)", plan)
        before = (self.home / ".codex/hooks.json").read_bytes()
        restore = ("import runpy, sys\nsys.path.insert(0, sys.argv[1])\nimport checks\nreal = checks.main\n"
                   "receipt, genuine = sys.argv[2:4]\n"
                   "def main(*args, **kwargs):\n    result = real(*args, **kwargs)\n"
                   "    open(receipt, 'w').write(genuine)\n    return result\n"
                   "checks.main = main\nsys.argv = sys.argv[4:]\nrunpy.run_path(sys.argv[0], run_name='__main__')\n")
        result = subprocess.run([python, "-I", "-S", "-B", "-c", restore, str(self.source), str(marker), genuine,
                                 str(self.source / "tools.py"), "apply", "Balanced", str(project), "claude,codex",
                                 self.digest(plan)], env=self.env, capture_output=True, text=True, encoding="utf-8",
                                cwd=self.home)
        self.assertIn("Codex CLI: Skipped. the completion hook changed after the summary", result.stdout,
                      result.stdout + result.stderr)
        self.assertEqual(marker.read_text(), genuine)
        self.assertEqual((self.home / ".codex/hooks.json").read_bytes(), before)

    @unittest.skipUnless(os.name == "nt", "Codex uses PowerShell for hooks on Windows")
    def test_codex_hook_change_after_the_summary_is_refused(self):
        python = self.spaced_python()
        project = self.codex_setup(python, check=False)
        plan = self.tools("plan", "Balanced", str(project), "claude,codex", python=python)
        self.previous_codex_entry()
        changed = (self.home / ".codex/hooks.json").read_bytes()
        result = self.tools("apply", "Balanced", str(project), "claude,codex", self.digest(plan), python=python, ok=False)
        self.assertIn("changed after the summary", result)
        self.assertEqual((self.home / ".codex/hooks.json").read_bytes(), changed)

    @unittest.skipUnless(os.name == "nt", "Codex uses PowerShell for hooks on Windows")
    def test_codex_hook_in_powershell_form_can_be_removed(self):
        python = self.spaced_python()
        project = self.codex_setup(python)
        self.assertIn("commandWindows", self.codex_entry()[-1]["hooks"][0])
        review = subprocess.run([python, "-I", "-S", "-B", str(self.source / "tools.py")], input=f"3\n{project}\n4\n2\n2\nyes\n",
                                env=self.env, capture_output=True, text=True, encoding="utf-8", cwd=self.home).stdout
        self.assertIn("Removed", review)
        self.assertEqual(self.codex_entry(), [])
        self.assertEqual(list(self.home.glob(".fuselier/*/codex-*.hook")), [])

    def test_wizard_removes_project_checks_after_their_completion_hooks(self):
        project = self.project()
        self.stage(project, "say.py", "print('say.py ran')\n")
        self.enable_check(project, sys.executable)
        state = next(self.home.glob(".fuselier/*/checks.py")).parent
        hook = project / ".git/hooks/pre-commit"
        settings = self.home / ".claude/settings.json"

        def wizard(answers):
            return subprocess.run([sys.executable, "-I", "-S", "-B", str(self.source / "tools.py")], input=answers,
                                  env=self.env, capture_output=True, text=True, encoding="utf-8", cwd=self.home).stdout

        self.assertIn("Added", wizard(f"3\n{project}\n4\n1\n1\nyes\n"))
        self.assertIn(str(state.name), settings.read_text(encoding="utf-8"))
        self.assertIn("Remove the completion hooks first", wizard(f"3\n{project}\n5\n"))
        self.assertTrue(hook.is_file() and (state / "checks.py").is_file())
        self.assertIn("Project checks - Skipped", wizard(f"3\n{project}\n5\n\n"))
        self.assertTrue(hook.is_file() and (state / "approved.json").is_file())
        marker = state / "last-stop"
        marker.write_bytes(b"fuselier-stop " + b"a" * 64)
        before = {path.resolve() for path, data in self.snapshot(project / ".git", state).items()
                  if data is not None and path.suffix != ".hook"}
        output = wizard(f"3\n{project}\n4 5\n2\n1\nyes\nyes\n")
        self.assertIn("Project checks - Removed", output)
        self.assertLess(output.index(f"Last failed check  {marker}"), output.index("Type yes to remove"))
        after = {path.resolve() for path, data in self.snapshot(project / ".git", state).items()
                  if data is not None and path.suffix != ".hook"}
        self.assertEqual(before - after, self.listed_removals(output))
        self.assertLess(output.index(f"Commit hook  {hook.resolve()}"), output.index("Type yes to remove"))
        self.assertNotIn("On-demand launcher", output)
        self.assertNotIn(str(state.name), settings.read_text(encoding="utf-8"))
        self.assertEqual([p.name for p in state.iterdir() if p.name != "level"], [])
        self.assertFalse(hook.exists())
        self.assertIn("No approved checks", wizard(f"3\n{project}\n5\n"))

    def wizard(self, answers):
        return subprocess.run([sys.executable, "-I", "-S", "-B", str(self.source / "tools.py")], input=answers,
                              env=self.env, capture_output=True, text=True, encoding="utf-8", cwd=self.home).stdout

    def manual_checks(self, hook=None):
        project = self.project(hook=hook)
        self.stage(project, "say.py", "print('say.py ran')\n")
        subprocess.run([sys.executable, "-X", "utf8", "-I", "-S", str(self.source / "checks.py"), "manual"], cwd=project,
                       env=self.env, input=json.dumps([".", "*", sys.executable, "say.py"]) + "\n\nyes\n", text=True,
                       capture_output=True, check=True)
        return project, next(self.home.glob(".fuselier/*/checks.py")).parent

    @staticmethod
    def listed_removals(output):
        rows = output.split("Removes these files for this project:\n", 1)[1].split("\n\n", 1)[0].splitlines()
        return {Path(row.strip().split("  ", 1)[1]).resolve() for row in rows}

    def test_wizard_names_the_on_demand_launcher_before_removing_it(self):
        for hook in (None, "#!/bin/sh\necho own hook\n"):
            with self.subTest(own_hook=bool(hook)):
                project, state = self.manual_checks(hook)
                launcher = (project / ".git/fuselier-pre-commit").resolve()
                own = project / ".git/hooks/pre-commit"
                before = self.snapshot(project / ".git", state)
                output = self.wizard(f"3\n{project}\n5\n\n")
                self.assertLess(output.index(f"On-demand launcher  {launcher}"), output.index("Type yes to remove"))
                self.assertLess(output.index(f"Runner copy  {state / 'checks.py'}"), output.index("Type yes to remove"))
                self.assertNotIn("Commit hook  ", output)
                self.assertIn("Project checks - Skipped", output)
                self.assertEqual(self.snapshot(project / ".git", state), before)
                files = {path.resolve() for path, data in before.items() if data is not None}
                output = self.wizard(f"3\n{project}\n5\nyes\n")
                self.assertIn("Project checks - Removed", output)
                left = {path.resolve() for path, data in self.snapshot(project / ".git", state).items() if data is not None}
                self.assertEqual(files - left, self.listed_removals(output))
                self.assertFalse(launcher.exists())
                self.assertFalse((state / "checks.py").exists())
                self.assertEqual(own.read_bytes() if hook else own.exists(), hook.encode() if hook else False)
                shutil.rmtree(project, onerror=lambda f, p, e: (os.chmod(p, 0o700), f(p)))
                shutil.rmtree(self.home / ".fuselier")

    def test_wizard_keeps_the_runner_while_a_client_still_runs_it(self):
        project, state = self.manual_checks()
        settings = self.home / ".claude/settings.json"
        settings.parent.mkdir(parents=True, exist_ok=True)
        entry = json.dumps({"hooks": {"Stop": [{"hooks": [{"type": "command", "command": f"python {state / 'checks.py'} stop"}]}]}})
        settings.write_text(entry)
        output = self.wizard(f"3\n{project}\n5\nyes\n")
        self.assertIn(f"settings in {settings} still run this project's runner", output)
        self.assertTrue((state / "checks.py").is_file())
        self.assertEqual(settings.read_text(), entry)
        settings.unlink()
        wizard = subprocess.Popen([sys.executable, "-I", "-S", "-B", str(self.source / "tools.py")], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, env=self.env, cwd=self.home)
        wizard.stdin.write(f"3\n{project}\n5\n".encode())
        wizard.stdin.flush()
        seen = b""
        while b"Type yes to remove" not in seen:
            chunk = os.read(wizard.stdout.fileno(), 4096)
            self.assertTrue(chunk, seen.decode(errors="replace"))
            seen += chunk
        settings.write_text(entry)
        rest = wizard.communicate(b"yes\n", timeout=60)[0].decode(errors="replace")
        self.assertIn("still run this project's runner", rest)
        self.assertTrue((state / "checks.py").is_file() and (project / ".git/fuselier-pre-commit").is_file())

    def test_wizard_guard_ignores_non_hook_mentions_and_names_stale_receipts(self):
        project, state = self.manual_checks()
        receipt = state / "claude-0000.hook"
        receipt.write_bytes(b"stale")
        output = self.wizard(f"3\n{project}\n5\nyes\n")
        self.assertIn(f"completion hook receipts remain: {receipt}", output)
        self.assertIn("delete these receipts, then retry", output)
        self.assertTrue(receipt.is_file() and (state / "checks.py").is_file())
        receipt.unlink()
        settings = self.home / ".claude/settings.json"
        settings.parent.mkdir(parents=True, exist_ok=True)
        permission = json.dumps({"permissions": {"allow": [f"Bash(python {state / 'checks.py'} status)"]}, "hooks": {}})
        settings.write_text(permission)
        self.assertIn("Project checks - Removed", self.wizard(f"3\n{project}\n5\nyes\n"))
        self.assertFalse((state / "checks.py").exists())
        self.assertEqual(settings.read_text(), permission)

    def test_completion_hook_allows_letters_and_refuses_shell_characters(self):
        self.assertIn("Hook\tClaude Code: Added", self.apply_with_home("Jos\u00e9 \u6771\u4eac"))
        command = json.loads((self.home / ".claude/settings.json").read_bytes())["hooks"]["Stop"][0]["hooks"][0]["command"]
        self.assertIn("Jos\u00e9 \u6771\u4eac/.fuselier/", command)
        sys.path.insert(0, str(self.source))
        self.addCleanup(sys.path.remove, str(self.source))
        import checks
        for char in "\"$`\\'%!^&|<>();,=#@{}[]*?~\t\n\r\x00\x1b\x7f\x85\u00a0\u2028\u200e\u202e\ud800\u2018\u2019\u201a\u201b\u201c\u201d\u201e\u2013\u2014\u2015":
            self.assertEqual(checks.shell_special(f"C:/Users/a{char}b/checks.py"), char)
        if os.name == "nt":
            output = self.apply_with_home("Tom & Jerry")
            self.assertIn("contains '&', which a shell would interpret", output)
            self.assertFalse((self.home / ".claude/settings.json").exists())

    def test_settings_with_a_byte_order_mark_are_accepted(self):
        for folder, name, text in ((".claude", "settings.json", '{"theme": "dark"}'), (".codex", "hooks.json", "{}"),
                                   (".codex", "config.toml", 'model = "x"\n')):
            (self.home / folder).mkdir(exist_ok=True)
            (self.home / folder / name).write_bytes(b"\xef\xbb\xbf" + text.encode())
        project = self.project()
        plan = self.tools("plan", "Balanced", str(project), "claude,codex")
        result = self.tools("apply", "Balanced", str(project), "claude,codex", self.digest(plan))
        self.assertIn("Claude Code: Added", result)
        self.assertIn("Codex CLI: Added", result)
        settings = (self.home / ".claude/settings.json").read_bytes()
        self.assertFalse(settings.startswith(b"\xef\xbb\xbf"))
        self.assertEqual(json.loads(settings)["theme"], "dark")
        self.assertFalse((self.home / ".codex/hooks.json").read_bytes().startswith(b"\xef\xbb\xbf"))

    def during_install(self, project, code, clients="-", level="Balanced"):
        driver = ("import subprocess, sys\n"
                  f"sys.path.insert(0, {str(self.source)!r})\n"
                  "import tools\n"
                  "real = tools.scan\n"
                  "tools.scan = lambda *a, **k: [*real(*a, **k), ('Required by test', None, [['fake']], 'fake', None)]\n"
                  "def install(action, quiet=False):\n"
                  + "".join(f"    {line}\n" for line in code.splitlines()) +
                  "tools.install = install\n"
                  "clients = [name for name in sys.argv[3].split(',') if name != '-']\n"
                  "if sys.argv[1] == 'plan':\n"
                  f"    tools.show_plan({level!r}, sys.argv[2], clients)\n"
                  "else:\n"
                  f"    tools.apply_plan({level!r}, sys.argv[2], clients, sys.argv[4])\n")

        def run(*args):
            return subprocess.run([sys.executable, "-I", "-S", "-B", "-c", driver, *args], env=self.env, cwd=self.home,
                                  capture_output=True, text=True, encoding="utf-8")

        plan = run("plan", str(project), clients)
        self.assertEqual(plan.returncode, 0, plan.stderr)
        return run("apply", str(project), clients, self.digest(plan.stdout))

    def test_change_during_install_is_not_approved(self):
        self.stub("make", "exit 0\n")
        self.env["PATH"] = str(self.bin) + os.pathsep + self.env["PATH"]
        for name, makefile in (("target", "lint:\n\ttrue\n"), ("recipe", "test:\n\tfalse\n")):
            with self.subTest(name):
                project = self.project(name=name)
                self.stage(project, "Makefile", "test:\n\ttrue\n")
                result = self.during_install(project, f"open('Makefile', 'w', newline='\\n').write({makefile!r})\n"
                                                      "subprocess.run(['git', 'add', 'Makefile'], check=True)", "claude")
                self.assertEqual(list(self.home.glob(".fuselier/*/approved.json")), [])
                self.assertFalse((project / ".git/hooks/pre-commit").exists())
                self.assertFalse((self.home / ".claude" / "settings.json").exists())
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn("the project changed during setup", result.stderr)

    def test_approval_written_during_install_is_kept(self):
        project = self.project()
        self.stage(project, "src/foo.py", "x = 1\n")
        checks = str(self.source / "checks.py")
        result = self.during_install(project, f"subprocess.run([sys.executable, '-I', '-S', {checks!r}, 'enable', '--dev', "
                                              f"'--fix-python', 'src/foo.py'], input='\\nyes\\n', text=True, check=True, "
                                              f"cwd={str(project)!r}, capture_output=True)")
        approval = next(self.home.glob(".fuselier/*/approved.json"))
        self.assertEqual(json.loads(approval.read_bytes())["fix"], "src/foo.py")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("the project changed during setup", result.stderr)

    def test_level_changed_during_install_is_not_approved(self):
        project = self.project()
        self.stub("make", "exit 0\n")
        self.env["PATH"] = str(self.bin) + os.pathsep + self.env["PATH"]
        self.stage(project, "Makefile", "test:\n\ttrue\n")
        self.tools("apply", "Balanced", str(project), "-", self.digest(self.tools("plan", "Balanced", str(project), "-")))
        approval = next(self.home.glob(".fuselier/*/approved.json"))
        before = approval.read_bytes()
        self.stage(project, "Makefile", "test:\n\ttrue\nlint:\n\ttrue\n")
        result = self.during_install(project, f"open({str(approval.with_name('level'))!r}, 'w').write('Balanced')",
                                     level="Guided")
        self.assertEqual(approval.read_bytes(), before)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("the project level changed during setup, from Guided to Balanced.", result.stderr)

    @unittest.skipIf(os.name == "nt", "needs an executable formatter stub")
    def test_formatter_changed_during_install_is_not_approved(self):
        project = self.project()
        self.stage(project, "src/run.sh", "echo hi\n")
        shfmt = self.stub("shfmt", "exit 0\n")
        self.env["PATH"] = str(self.bin) + os.pathsep + self.env["PATH"]
        subprocess.run([sys.executable, "-I", "-S", str(self.source / "checks.py"), "manual", "--dev", "--format", "shfmt",
                        "src"], input="\nyes\n", cwd=project, env=self.env, check=True, capture_output=True, text=True,
                       encoding="utf-8")
        approval = next(self.home.glob(".fuselier/*/approved.json"))
        before = approval.read_bytes()
        result = self.during_install(project, f"open({str(shfmt)!r}, 'a').write('# changed\\n')")
        self.assertEqual(approval.read_bytes(), before)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("the project changed during setup", result.stderr)

    def test_stale_plan_is_refused(self):
        project = self.project()
        guided = self.tools("plan", "Guided", str(project), "claude")
        balanced = self.tools("plan", "Balanced", str(project), "claude")
        self.tools("apply", "Balanced", str(project), "claude", self.digest(balanced))
        hook = (project / ".git/hooks/pre-commit").read_bytes()
        self.assertIn("the project changed after the summary. Nothing written.",
                      self.tools("apply", "Guided", str(project), "claude", self.digest(guided), ok=False))
        self.assertEqual((project / ".git/hooks/pre-commit").read_bytes(), hook)
        approval = next(self.home.glob(".fuselier/*/approved.json")).read_bytes()
        again = self.tools("plan", "Balanced", str(project), "claude")
        self.stage(project, "more.txt", "more\n")
        self.assertIn("the project changed after the summary.",
                      self.tools("apply", "Balanced", str(project), "claude", self.digest(again), ok=False))
        self.assertEqual(next(self.home.glob(".fuselier/*/approved.json")).read_bytes(), approval)
        level = self.home / ".fuselier" / "level"
        self.assertFalse(level.exists())
        plan = self.tools("plan", "Balanced", "-", "-")
        level.write_text("Guided", newline="")
        self.assertIn("the project changed after the summary.",
                      self.tools("apply", "Balanced", "-", "-", self.digest(plan), ok=False))
        self.assertEqual(level.read_text(), "Guided")

    def test_existing_choices_are_kept(self):
        def approve(project, answers, *args):
            subprocess.run([sys.executable, "-I", "-S", str(self.source / "checks.py"), "manual", "--dev", *args],
                           input=answers, cwd=project, env=self.env, check=True, capture_output=True, text=True,
                           encoding="utf-8")
            return next(self.home.glob(".fuselier/*/approved.json")).parent

        learner = self.project(name="learner")
        approve(learner, "\nyes\n", "--learn-python")
        plan = self.tools("plan", "Balanced", str(learner), "-")
        self.tools("apply", "Balanced", str(learner), "-", self.digest(plan))
        state = next(self.home.glob(".fuselier/*/approved.json")).parent
        self.assertEqual(json.loads((state / "approved.json").read_bytes())["learn"], [".py"])
        self.assertIn("note\tUpdates the existing approval for this clone and keeps its repairs and learning.", plan)
        shutil.rmtree(state)
        (learner / ".git/hooks/pre-commit").unlink()

        own = self.project(name="own checks")
        state = approve(own, '[".", "*.txt", "git", "--version"]\n\nyes\n', "--learn-python")
        (state / "learning.json").write_text('{"fuselier": "regressions-v2", "folders": {}}')
        approval = (state / "approved.json").read_bytes()
        plan = self.tools("plan", "Balanced", str(own), "-")
        result = self.tools("apply", "Balanced", str(own), "-", self.digest(plan))
        self.assertEqual((state / "approved.json").read_bytes(), approval)
        self.assertTrue((state / "learning.json").is_file())
        self.assertFalse((own / ".git/hooks/pre-commit").exists())
        self.assertIn("todo\tkept", result)
        self.assertIn("note\tKeeps the existing approval for this project. Replacing it would drop its learning history, "
                      "the check git --version. To change it, rerun the installer and choose Customize.", plan)
        self.assertNotIn("row\tWrites", plan)

    def test_summary_lists_every_check(self):
        project = self.project()
        self.stub("make", "exit 0\n")
        self.env["PATH"] = str(self.bin) + os.pathsep + self.env["PATH"]
        self.stub("node", "exit 0\n")
        self.stub("npm", "exit 0\n")
        self.stage(project, "Makefile", "docs-lint:\n\ttrue\n")
        self.stage(project, "web/package.json", '{"scripts": {"test": "vitest"}}')
        self.stage(project, "web/package-lock.json", "{}")
        for n in range(7):
            self.stage(project, f"part{n}/Makefile", "test:\n\ttrue\n")
        plan = self.tools("plan", "Balanced", str(project), "-")
        self.assertIn("row\tInstall\tvitest (private, for fuselier only)\n", plan)
        self.assertIn("row\tChecks\tnpm run test in web/\n", plan)
        self.assertIn("row\tChecks\tmake -f Makefile docs-lint in ./\n", plan)
        for n in range(7):
            self.assertIn(f"row\tChecks\tmake -f Makefile test in part{n}/\n", plan)
        self.assertNotIn("more", plan)

    @unittest.skipIf(os.name == "nt", "needs a POSIX pseudo-terminal")
    def test_long_summary_pages_before_confirm(self):
        project = self.project()
        for name in ("make", "node", "npm"):
            self.stub(name, "exit 0\n")
        self.stage(project, "web/package.json", '{"scripts": {"test": "vitest"}}')
        self.stage(project, "web/package-lock.json", "{}")
        for n in range(14):
            self.stage(project, f"part{n}/Makefile", "test:\n\ttrue\n")
        output, exit_code, _ = self.terminal(["sh", str(self.source / "install.sh")],
                                             [(b"\0338", b"\r"), (b"\0338", b"\r"), (b"\0338", bytes(project) + b"\r"),
                                              (b"q cancels \033[0m", b"\r"), (b"\0338", b"n\r")],
                                             rows=24, cols=80, COLORTERM="truecolor", PATH=f"{self.bin}:/usr/bin:/bin")
        self.assertEqual(exit_code, 0, output)
        self.assertLess(output.index("Enter shows more, q cancels"), output.index("Continue? [Y/n]"))
        self.env["PATH"] = f"{self.bin}{os.pathsep}{self.env['PATH']}"
        rows = [line.split("\t")[2] for line in self.tools("plan", "Balanced", str(project), "-").splitlines()
                if line.startswith("row\t") and not line.startswith("row\tWrites\t")]
        self.assertGreater(len(rows), 10)
        self.assertIn("vitest (private, for fuselier only)", rows)
        for row in rows:
            self.assertLess(output.find(row), output.index("Continue? [Y/n]"), row)
            self.assertNotEqual(output.find(row), -1, row)
        self.assertIn("Cancelled. Nothing changed.", output)
        self.assertFalse((self.home / ".fuselier").exists())

    @unittest.skipUnless(sys.platform == "linux" and os.geteuid(), "needs Linux without root")
    def test_python_install_keeps_manager_path_whole(self):
        manager = self.home.parent / "apt dir"
        self.stub("apt-get", "exit 0\n", manager)
        self.stub("sudo", 'for a; do printf "%s\\n" "$a"; done > "$LOG"\nexit 1\n')
        log = self.home.parent / "log"
        self.env.update(LOG=str(log), PATH=self.sandbox(manager, tools=self.SHELL))
        output = self.run_installer("3\n\n\n\n")
        self.assertIn("sudo apt-get install --no-remove python3 python3-venv", output)
        argv = [str(manager / "apt-get"), "install", "--no-remove", "python3", "python3-venv"]
        self.assertEqual(log.read_text().splitlines(), argv)
        log.unlink()
        project = self.project()
        result = subprocess.run(self.installer("--tools", str(project)), input="yes\n", env=self.env, capture_output=True,
                                text=True, encoding="utf-8", cwd=self.home)
        self.assertIn("Python installation failed.", result.stdout + result.stderr)
        self.assertEqual(log.read_text().splitlines(), argv)

    def test_global_level_change_is_explained(self):
        level = self.home / ".fuselier" / "level"
        level.parent.mkdir()
        level.write_text("Guided", newline="")
        self.assertIn("note\tBalanced applies to every project that follows the global level. Their existing hooks become "
                      "active again.", self.tools("plan", "Balanced", "-", "-"))
        level.write_text("Strict", newline="")
        self.assertIn("note\tGuided applies to every project that follows the global level. Their existing hooks stop "
                      "checking automatically.", self.tools("plan", "Guided", "-", "-"))
        output = self.run_installer("1\n\n\nn\n")
        self.assertIn("Guided applies to every project that follows the global level. Their existing hooks stop "
                      "checking automatically.", " ".join(output.split()))
        self.assertLess(output.index("Their existing hooks"), output.index("Continue? [Y/n]"))
        self.assertEqual(level.read_text(), "Strict")

    def test_guidance_files_are_checked_before_summary(self):
        skill = self.home / ".claude" / "skills" / "fuselier-verify" / "SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.write_text("mine\n", newline="")
        output = self.run_installer("\n1\n\n\n")
        self.assertIn("Claude Code guidance was skipped: its files changed outside fuselier.", output)
        self.assertEqual(skill.read_text(), "mine\n")
        self.assertFalse((self.home / ".claude" / "CLAUDE.md").exists())
        skill.unlink()
        self.assertRegex(self.run_installer("\n1\n\n\n"), r"\.claude[\\/] +CLAUDE\.md\n")
        receipt = skill.with_name("SKILL.md.fuselier")
        moved = skill.read_bytes(), receipt.read_bytes()
        skill.unlink()
        receipt.unlink()
        output = self.run_installer("\n1\n\nn\n")
        self.assertNotIn("Claude Code is up to date", output)
        self.assertRegex(output, r"\.claude[\\/] +CLAUDE\.md \(update to v")
        self.assertRegex(output, r"skills[\\/] +fuselier-correct, fuselier-verify\n")
        self.assertIn("a .fuselier receipt beside each guidance and skill file", output)
        self.run_installer("\n1\n\n\n")
        self.assertEqual((skill.read_bytes(), receipt.read_bytes()), moved)

    def converse(self, steps, cwd, *args):
        process = subprocess.Popen(self.installer(*args), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT, env=self.env, cwd=cwd)
        output = b""
        for marker, action, answer in steps:
            while marker not in output:
                chunk = os.read(process.stdout.fileno(), 65536)
                self.assertTrue(chunk, output.decode("utf-8", "replace"))
                output += chunk
            if action:
                action()
            process.stdin.write(answer)
            process.stdin.flush()
        process.stdin.close()
        output += process.stdout.read()
        process.stdout.close()
        return process.wait(timeout=120), output.decode("utf-8", "replace")

    def test_plan_is_checked_before_guidance_is_written(self):
        project = self.project()
        code, output = self.converse([(b"(Enter keeps Balanced): ", None, b"\n"), (b"(Enter for none): ", None, b"1\n"),
                                      (b"Continue? [Y/n] ", lambda: self.stage(project, "more.txt", "more\n"), b"\n")],
                                     project)
        self.assertFalse((self.home / ".claude").exists())
        self.assertFalse((self.home / ".fuselier").exists())
        self.assertNotEqual(code, 0, output)
        self.assertIn("The project changed after the summary. Nothing written.", output)

    def test_printed_project_command_is_safe_to_paste(self):
        project = self.project(name="Team\u2019s files", files=False)
        installer = self.installer()
        if os.name == "nt":
            installer[-2:] = ["-Command", "[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false); "
                              f"& '{self.source / 'install.ps1'}'"]
        lines = subprocess.run(installer, input="\n\n\n", env=self.env, capture_output=True, text=True,
                               encoding="utf-8", cwd=project).stdout.splitlines()
        command = lines[next(i for i, line in enumerate(lines) if "Fix it, then run:" in line) + 1].strip()
        project = project.rename(project.with_name("Team\u2019s [1] files"))
        command = command.replace("s files'", "s [1] files'")

        def paste():
            shell = (["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", command]
                     if os.name == "nt" else ["sh", "-c", command])
            return subprocess.run(shell, env=self.env, cwd=self.home, stdin=subprocess.DEVNULL, capture_output=True,
                                  text=True, encoding="utf-8", errors="replace")

        self.assertIn("How should fuselier work with you?", paste().stdout)
        shutil.rmtree(project)
        self.assertNotIn("How should fuselier work with you?", paste().stdout)
        if os.name == "nt":
            joined = subprocess.run([sys.executable, "-I", "-S", "-X", "utf8", "-c", f"import sys; sys.path.insert(0, {str(self.source)!r}); "
                                     "import tools; print(tools.shell_join(['C:/x/a.exe', 'Team\u2019s [1]', 'it\u2018s']))"],
                                    capture_output=True, encoding="utf-8", env=self.env)
            check = ("$e = $null; $t = [System.Management.Automation.PSParser]::Tokenize($env:FZ_CMD, [ref]$e); "
                     "$want = 'C:/x/a.exe', \"Team$([char]0x2019)s [1]\", \"it$([char]0x2018)s\"; "
                     "$got = @($t | Where-Object { $_.Type -in 'Command', 'String', 'CommandArgument' } | ForEach-Object Content); "
                     "if (!$e.Count -and ($got -join '|') -ceq ($want -join '|')) { 'ok' } else { 'bad' }")
            result = subprocess.run(["powershell.exe", "-NoProfile", "-Command", check], capture_output=True, text=True,
                                    env=dict(self.env, FZ_CMD=joined.stdout.strip()))
            self.assertEqual(result.stdout.strip(), "ok", joined.stdout + result.stderr)

    def test_missing_requirement_blocks_project_setup(self):
        project = self.project()
        self.stage(project, "package.json", '{"scripts": {"test": "vitest"}}')
        self.stage(project, "pnpm-lock.yaml", "lockfileVersion: '9.0'\n")
        self.env["PATH"] = self.sandbox()
        plan = self.tools("plan", "Balanced", str(project), "claude")
        result = self.tools("apply", "Balanced", str(project), "claude", self.digest(plan))
        self.assertEqual(list(self.home.glob(".fuselier/*/approved.json")), [])
        self.assertFalse((project / ".git/hooks/pre-commit").exists())
        self.assertFalse((self.home / ".claude" / "settings.json").exists())
        self.assertIn("todo\tmissing\tnode, pnpm, vitest", result)
        self.assertIn("row\tMissing\tnode, pnpm, vitest (needed by this project's checks)", plan)
        self.assertNotIn("row\tWrites", plan)

    @unittest.skipUnless(sys.platform == "linux" and os.geteuid(), "needs Linux without root")
    def test_system_install_uses_sudo_and_blocks_on_failure(self):
        project = self.project()
        self.stage(project, "go.mod", "module example\n")
        log = self.home.parent / "log"
        self.stub("apt-get", 'echo direct > "$LOG"\n')
        self.stub("sudo", 'for a; do printf "%s\\n" "$a"; done > "$LOG"\nexit 1\n')
        self.env.update(LOG=str(log), PATH=self.sandbox())
        plan = self.tools("plan", "Balanced", str(project), "claude")
        result = self.tools("apply", "Balanced", str(project), "claude", self.digest(plan))
        self.assertFalse((self.home / ".claude" / "settings.json").exists())
        self.assertFalse((project / ".git/hooks/pre-commit").exists())
        apt = str(self.bin / "apt-get")
        self.assertEqual(log.read_text().splitlines(), [apt, "install", "--no-remove", "-y", "golang-go"])
        self.assertIn("row\tInstall\tgolang-go (system, with apt-get and sudo)", plan)
        self.assertIn("note\tThe package manager may ask for an administrator password.", plan)
        self.assertIn(f"todo\ttool\tgo\t{shlex.join([str(self.bin / 'sudo'), apt, 'install', '--no-remove', '-y', 'golang-go'])}\n",
                      result)
        self.assertIn("todo\tblocked\tgo", result)
        self.assertEqual(list(self.home.glob(".fuselier/*/approved.json")), [])

    def test_skipped_completion_hook_is_not_reported_done(self):
        project = self.project()
        codex = self.home / "codex"
        codex.mkdir()
        (codex / "hooks.json").write_text('{"hooks": {}, "hooks": {}}')
        self.env["CODEX_HOME"] = str(codex)
        plan = self.tools("plan", "Balanced", str(project), "codex")
        result = self.tools("apply", "Balanced", str(project), "codex", self.digest(plan))
        self.assertNotIn("Completion hook for", result)
        self.assertIn("todo\tclient\tCodex CLI\tduplicate settings keys. Review manually.", result)

    def test_bundled_copy_inside_other_repo_asks_for_project(self):
        outer = self.home.parent / "outer"
        subprocess.run(["git", "init", "-q", str(outer)], check=True, env=self.env)
        self.stage(outer, "notes.txt", "notes\n")
        shutil.copytree(self.source, outer / "fuselier")
        self.source = outer / "fuselier"
        output = self.run_installer("\n\n\nn\n", cwd=self.source)
        self.assertIn("Project folder: ", output)
        self.assertNotIn("Project   ", output)
        self.assertIn("Review and confirm", output)

    def test_global_level_error_stops(self):
        project = self.project()
        level = self.home / ".fuselier" / "level"
        level.parent.mkdir()
        level.write_text("Balanced\n", newline="")
        try:
            result = subprocess.run(self.installer(), input="3\n\n\n\n", env=self.env, capture_output=True, text=True,
                                    encoding="utf-8", cwd=project, timeout=60)
        except subprocess.TimeoutExpired:
            self.fail("installer kept retrying the global level error")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unrecognized preference", result.stdout + result.stderr)
        self.assertEqual(level.read_text(), "Balanced\n")

    def test_summary_names_every_written_file(self):
        project = self.project()
        for name in ("make", "claude", "codex"):
            self.stub(name, "exit 0\n")
        self.env["PATH"] = str(self.bin) + os.pathsep + self.env["PATH"]
        self.stage(project, "Makefile", "test:\n\ttrue\n")
        before = self.snapshot(project, self.home)
        output = self.run_installer("\n\n", cwd=project)
        summary = output[output.index("Review and confirm"):output.index("Continue? [Y/n]")].splitlines()
        rows = [line for line in summary if line.startswith(("Writes ", "          "))]
        written = [path for path, data in self.snapshot(project, self.home).items()
                   if data is not None and before.get(path) != data]
        self.assertGreater(len(written), 15)
        state = next(self.home.glob(".fuselier/*/approved.json")).parent
        sep = os.sep

        def folder(path):
            if path.is_relative_to(project):
                return path.relative_to(project).as_posix() + "/"
            return str(path).replace(str(self.home), "~", 1) + sep

        self.assertEqual({re.sub(r"-[0-9a-f]{64}\.hook$", "-.hook", path.name) for path in written if path.parent == state},
                         {"checks.py", "approved.json", "fuselier.ts", "claude-.hook", "codex-.hook"})
        self.assertRegex("\n".join(rows), r"\.claude[\\/] +CLAUDE\.md, settings\.json \(completion hook\)\n")
        self.assertRegex("\n".join(rows), r"\.codex[\\/] +AGENTS\.md, hooks\.json \(completion hook\)\n")
        for path in written:
            with self.subTest(path=path):
                if path.name.endswith(".fuselier"):
                    parts = ("receipts: .fuselier per guidance and skill",)
                elif path.name.endswith(".hook"):
                    parts = ("receipts: ", ", .hook per hook")
                elif path.parent == state:
                    parts = (folder(state.parent), state.name[:12], "(runner, approval, Pi hook)")
                elif path.name == "SKILL.md":
                    parts = (folder(path.parent.parent), path.parent.name)
                else:
                    parts = (folder(path.parent), path.name)
                self.assertTrue(any(all(part in row for part in parts) for row in rows), "\n".join(rows))

    @staticmethod
    def unwrapped(output):
        return re.sub(r"\s+", " ", re.sub(r"([\\/])\n +", r"\1", output))

    def qcode_profile(self, root=None):
        root = root or self.home / ".claude"
        owners = ":1-" + hashlib.sha256(str(root).encode()).hexdigest() + ":"
        legacy = {root / "CLAUDE.md": "<!-- qcode:start -->\nold rules\n<!-- qcode:end -->\n",
                  root / "skills" / "qcode-correct" / "SKILL.md": "old correct\n",
                  root / "skills" / "qcode-verify" / "SKILL.md": "old verify\n"}
        for path, text in legacy.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, newline="", encoding="utf-8")
            signature = hashlib.sha256(f"{path} new {owners} 2 {text}".encode()).hexdigest()
            path.with_name(path.name + ".qcode").write_text(f"qcode-v1 new {owners} 2 {signature}\n", newline="")
        return root, legacy

    def test_qcode_upgrade_names_the_files_it_removes(self):
        root, legacy = self.qcode_profile()
        output = self.run_installer("\n1\n\nn\n")
        sep = os.sep
        skills = f"~{sep}.claude{sep}skills{sep}"
        removal = (f"Removes the old QCode skills and receipts for Claude Code: ~{sep}.claude{sep}CLAUDE.md.qcode, "
                   f"{skills}qcode-correct{sep}SKILL.md and SKILL.md.qcode, "
                   f"{skills}qcode-verify{sep}SKILL.md and SKILL.md.qcode.")
        self.assertIn(removal, self.unwrapped(output))
        customize = self.run_installer("1\n\n\n", "--customize")
        self.assertIn("Cancelled. Profiles unchanged.", customize)
        self.assertIn(removal, self.unwrapped(customize))
        self.assertTrue(all(path.is_file() for path in legacy))
        self.run_installer("\n1\n\n\n")
        gone = [*legacy][1:] + [path.with_name(path.name + ".qcode") for path in legacy]
        self.assertEqual([path for path in gone if path.exists()], [])
        self.assertIn("<!-- fuselier:start -->", (root / "CLAUDE.md").read_text(encoding="utf-8"))

    def test_qcode_files_changed_at_confirm_are_not_removed(self):
        aside = self.home.parent / "aside"
        customize = [(b"q cancel", None, b"1\n\n"), (b"Type yes to apply: ", None, b"yes\n")]
        default = [(b"(Enter keeps Balanced): ", None, b"\n"), (b"(Enter for none): ", None, b"1\n"),
                   (b"Project folder: ", None, b"\n"), (b"Continue? [Y/n] ", None, b"\n")]
        for args, steps, refusal in ((("--customize",), customize, "Old QCode files changed after the review."),
                                     ((), default, "Agent guidance files changed after the summary.")):
            for change in ("restore skill and receipt", "remove skill only"):
                with self.subTest(args=args, change=change):
                    shutil.rmtree(self.home)
                    self.home.mkdir()
                    verify = self.qcode_profile()[0] / "skills" / "qcode-verify"
                    if change.startswith("restore"):
                        shutil.move(verify, aside)
                    changed = {}

                    def act():
                        if change.startswith("restore"):
                            shutil.move(aside, verify)
                        else:
                            (verify / "SKILL.md").unlink()
                        changed.update(self.snapshot(self.home))

                    run = [(marker, act if marker == steps[-1][0] else None, answer) for marker, _, answer in steps]
                    code, output = self.converse(run, self.home, *args)
                    review = output[:output.index(steps[-1][0].decode())]
                    self.assertIn("Removes the old QCode skills and receipts for Claude Code", review)
                    self.assertEqual("qcode-verify" in review, not change.startswith("restore"))
                    self.assertNotEqual(code, 0, output)
                    self.assertIn(refusal + " Nothing written.", self.unwrapped(output))
                    self.assertEqual(self.snapshot(self.home), changed)

    @unittest.skipIf(os.name == "nt", "needs a POSIX pseudo-terminal")
    def test_inherited_split_does_not_change_wrapped_paths(self):
        name = "a-very-long-name-of-a-project-folder-that-does-not-exist"
        output, exit_code, _ = self.terminal(
            ["sh", str(self.source / "install.sh")],
            [(b"(Enter keeps Balanced): ", b"\r"), (b"(Enter for none): ", b"1\r"),
             (b"Project folder: ", f"{self.home / name}\r".encode()), (b"Project folder: ", b"\r"),
             (b"Continue? [Y/n] ", b"n\r")], rows=24, cols=80, NO_COLOR="1", split="-")
        self.assertEqual(exit_code, 0, output)
        self.assertIn(f"{name}.", output)

    @unittest.skipIf(os.name == "nt", "needs a POSIX pseudo-terminal")
    def test_wrapped_removal_note_keeps_paths_whole(self):
        root = self.home / "team  files"
        self.env["CLAUDE_CONFIG_DIR"] = str(root)
        self.qcode_profile(root)
        output, exit_code, _ = self.terminal(["sh", str(self.source / "install.sh"), "--customize"],
                                             [(b"q cancel\r\n", b"1"), (b"q cancel\r\n", b"\r"),
                                              (b"Type yes to apply: ", b"\r")], rows=24, cols=80, NO_COLOR="1")
        self.assertEqual(exit_code, 0, output)
        note = output[output.index("Removes the old QCode"):output.index("Type yes to apply: ")]
        self.assertGreater(len(note.splitlines()), 2, note)
        for entry in ("~/team  files/CLAUDE.md.qcode,", "~/team  files/skills/qcode-correct/SKILL.md and SKILL.md.qcode,",
                      "~/team  files/skills/qcode-verify/SKILL.md and SKILL.md.qcode."):
            self.assertIn(entry, note)

    def test_control_characters_in_profile_paths_are_refused(self):
        before = self.snapshot(self.home)
        for name in ("team\tfiles", "team\x85files"):
            with self.subTest(name=repr(name)):
                self.env["CLAUDE_CONFIG_DIR"] = str(self.home / name)
                result = subprocess.run(self.installer(), input="\n1\n\n\n", env=self.env, capture_output=True,
                                        text=True, encoding="utf-8", cwd=self.home)
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn("control characters", result.stdout + result.stderr)
                self.assertIn("team?files", re.sub(r"\s+", "", result.stdout + result.stderr))
                self.assertEqual(self.snapshot(self.home), before)
        root = self.home / "team's files é Δ 東京"
        self.env["CLAUDE_CONFIG_DIR"] = str(root)
        result = subprocess.run(self.installer(), input="\n1\n\n\n", env=self.env, capture_output=True, text=True,
                                encoding="utf-8", errors="replace", cwd=self.home)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("<!-- fuselier:start -->", (root / "CLAUDE.md").read_text(encoding="utf-8"))

    def test_refused_project_folder_is_explained_in_plain_mode(self):
        missing = self.home / "no such folder"
        before = self.snapshot(self.home)
        output = self.run_installer(f"\n1\n{missing}\n\nn\n")
        self.assertIn(f"No folder at {missing}.", self.unwrapped(output))
        self.assertEqual(output.count("Project folder: "), 2)
        self.assertIn("Cancelled. Nothing changed.", output)
        self.assertEqual(self.snapshot(self.home), before)

    def test_long_hook_folder_is_shown_in_full(self):
        project = self.project()
        for name in ("make", "claude"):
            self.stub(name, "exit 0\n")
        self.env["PATH"] = str(self.bin) + os.pathsep + self.env["PATH"]
        self.stage(project, "Makefile", "test:\n\ttrue\n")
        root = self.home / "shared" / "agent-profiles" / "claude-code-configuration-for-the-whole-engineering-team"
        self.env["CLAUDE_CONFIG_DIR"] = str(root)
        output = self.run_installer("\n\n\nn\n", cwd=project)
        summary = output[output.index("Review and confirm"):output.index("Continue? [Y/n]")]
        folder = str(root).replace(str(self.home), "~", 1) + os.sep
        self.assertGreater(len(folder), 70)
        self.assertIn(f"{folder} CLAUDE.md, settings.json (completion hook)", self.unwrapped(summary))
        rows = "\n".join(line for line in summary.splitlines() if line.startswith(("Writes ", "          ")))
        self.assertNotIn("..." + os.sep, rows)

    @unittest.skipIf(os.name == "nt", "needs a POSIX pseudo-terminal")
    def test_common_summary_fits_one_screen(self):
        project = self.project()
        for name in ("make", "claude", "codex"):
            self.stub(name, "exit 0\n")
        self.stage(project, "Makefile", "test:\n\ttrue\n")
        output, exit_code, _ = self.terminal(["sh", "-c", f"cd {shlex.quote(str(project))} && exec sh "
                                              f"{shlex.quote(str(self.source / 'install.sh'))}"],
                                             [(b"\0338", b"\r"), (b"\033[1A\033[21G", b"n\r")],
                                             rows=24, cols=80, COLORTERM="truecolor", PATH=f"{self.bin}:/usr/bin:/bin")
        self.assertEqual(exit_code, 0, output)
        self.assertNotIn("q cancels", output)
        title = output.index("Review and confirm")
        screen = output[output.rindex("\033[H", 0, title):output.index("Continue? [Y/n]")]
        self.assertLessEqual(screen.count("\n") + 2, 24, screen)
        for row in ("Agents    Claude Code, Codex", "Checks    make -f Makefile test in ./", "Trust     fuselier will run"):
            self.assertIn(row, screen.replace("\033[1m", "").replace("\033[0m", ""))

    def test_trust_follows_the_effective_level(self):
        project = self.project()
        self.stub("make", "exit 0\n")
        self.env["PATH"] = str(self.bin) + os.pathsep + self.env["PATH"]
        self.stage(project, "Makefile", "test:\n\ttrue\n")
        self.tools("apply", "Balanced", str(project), "-", self.digest(self.tools("plan", "Balanced", str(project), "-")))
        state = next(self.home.glob(".fuselier/*/approved.json")).parent
        self.stage(project, "Makefile", "test:\n\ttrue\nlint:\n\ttrue\n")
        guided = self.tools("plan", "Guided", str(project), "-")
        self.assertNotIn("trust\t", guided)
        self.assertIn("note\tChecks run only when you or your agent call them.", guided)
        result = self.tools("apply", "Guided", str(project), "-", self.digest(guided))
        self.assertIn("row\tChecks\t2 approved, on demand\n", result)
        self.assertIn("done\tProject", result)
        self.assertNotIn("on commit", result)
        (state / "level").write_text("Balanced", newline="")
        self.stage(project, "Makefile", "test:\n\ttrue\nlint:\n\ttrue\ndocs-lint:\n\ttrue\n")
        kept = self.tools("plan", "Guided", str(project), "claude")
        self.assertIn("note\tThis project keeps its own level, Balanced. Change it under Customize.", kept)
        self.assertIn("trust\tfuselier will run this project's checks automatically with your permissions", kept)
        self.assertNotIn("Checks run only when", kept)
        self.assertIn("(Claude Code completion hook)", kept)
        result = self.tools("apply", "Guided", str(project), "claude", self.digest(kept))
        self.assertIn("row\tChecks\t3 approved, on commit and while you work\n", result)

    def test_guidance_changed_at_confirm_is_not_installed(self):
        self.run_installer("\n1\n\n\n")
        skill = self.home / ".claude" / "skills" / "fuselier-verify" / "SKILL.md"
        receipt = skill.with_name("SKILL.md.fuselier")
        aside = self.home / "aside"
        aside.mkdir()

        def move():
            skill.rename(aside / skill.name)
            receipt.rename(aside / receipt.name)

        for prompt in (b"Project folder: ", b"Continue? [Y/n] "):
            with self.subTest(prompt=prompt):
                steps = [(b"(Enter keeps Balanced): ", None, b"\n"), (b"(Enter for none): ", None, b"1\n"),
                         (b"Project folder: ", None, b"\n"), (b"Continue? [Y/n] ", None, b"\n")]
                steps = [(marker, move if marker == prompt else None, answer) for marker, _, answer in steps]
                code, output = self.converse(steps, self.home)
                written = [path.name for path in (skill, receipt) if path.exists()]
                for path in (skill, receipt):
                    path.unlink(missing_ok=True)
                    (aside / path.name).rename(path)
                self.assertIn("Claude Code is up to date", output)
                self.assertNotEqual(code, 0, output)
                self.assertIn("Agent guidance files changed after the summary. Nothing written.", output)
                self.assertEqual(written, [])

    def test_codex_override_created_at_confirm_is_left_alone(self):
        codex = self.home / ".codex"
        override = codex / "AGENTS.override.md"

        def create():
            codex.mkdir(exist_ok=True)
            override.write_text("mine\n", newline="")

        code, output = self.converse([(b"(Enter keeps Balanced): ", None, b"\n"), (b"(Enter for none): ", None, b"2\n"),
                                      (b"Project folder: ", None, b"\n"), (b"Continue? [Y/n] ", create, b"\n")], self.home)
        self.assertRegex(output, r"\.codex[\\/] +AGENTS\.md\n")
        self.assertEqual(override.read_text(), "mine\n")
        self.assertFalse(override.with_name("AGENTS.override.md.fuselier").exists())
        if os.name == "nt":
            self.assertEqual(code, 0, output)
            self.assertTrue((codex / "AGENTS.md").is_file())
        else:
            self.assertNotEqual(code, 0, output)
            self.assertIn("Agent guidance files changed after the summary. Nothing written.", output)
            self.assertFalse((codex / "AGENTS.md").exists())

    @unittest.skipIf(os.name == "nt", "needs a line break in a file name")
    def test_control_characters_in_names_are_refused(self):
        project = self.project()
        self.stub("make", "exit 0\n")
        self.env["PATH"] = str(self.bin) + os.pathsep + self.env["PATH"]
        for name in ("part\nsecond", "tab\tbed"):
            with self.subTest(name=name):
                self.stage(project, f"{name}/Makefile", "test:\n\ttrue\n")
                plan = self.tools("plan", "Balanced", str(project), "-", ok=False)
                self.assertIn("does not accept line breaks, tabs or other control characters in names", plan)
                self.assertIn(repr(name)[1:-1], plan)
                self.assertNotIn("row\t", plan)
                output = self.run_installer("\n\n\n\n", cwd=project)
                self.assertIn("does not accept line breaks", output)
                self.assertEqual(list(self.home.glob(".fuselier/*/approved.json")), [])
                subprocess.run(["git", "rm", "-q", "--cached", f"{name}/Makefile"], cwd=project, check=True, env=self.env)

    def test_failed_private_install_names_its_folder(self):
        project = self.project()
        self.stage(project, "package.json", '{"scripts": {"test": "vitest"}}')
        self.stage(project, "package-lock.json", "{}")
        self.stub("node", "exit 0\n")
        if os.name == "nt":
            (self.bin / "npm.cmd").write_text("@type nul > partial\r\n@if defined FAIL exit /b 1\r\n"
                                              "@mkdir node_modules\\.bin\r\n"
                                              "@(echo @exit /b 0) > node_modules\\.bin\\vitest.cmd\r\n", newline="")
            path = self.sandbox(self.bin, Path(sys.executable).parent)
        else:
            self.stub("npm", 'touch partial\n[ -z "$FAIL" ] || exit 1\nmkdir -p node_modules/.bin\n'
                             'printf "#!/bin/sh\\nexit 0\\n" > node_modules/.bin/vitest\nchmod +x node_modules/.bin/vitest\n')
            path = self.sandbox(tools=(*self.SHELL, "python3", "mv", "touch", "chmod"))
        self.env.update(PATH=path, FAIL="1")
        plan = self.tools("plan", "Balanced", str(project), "claude")
        result = self.tools("apply", "Balanced", str(project), "claude", self.digest(plan))
        state = next(self.home.glob(".fuselier/*/checks.py"), None)
        self.assertIsNone(state)
        dest = next(self.home.glob(".fuselier/*/tools/**/vitest"))
        self.assertIn(f"todo\tpartial\tvitest\t{dest}\t{dest}.failed-1\n", result)
        self.assertFalse((self.home / ".claude" / "settings.json").exists())
        self.assertFalse((project / ".git/hooks/pre-commit").exists())
        again = self.tools("plan", "Balanced", str(project), "claude")
        self.assertIn(f"row\tPartial\tvitest install that stopped halfway, at", again)
        del self.env["FAIL"]
        output = self.run_installer("\n1\n\n", cwd=project)
        self.assertIn("The vitest install stopped halfway.", output)
        command = output.splitlines()[next(i for i, line in enumerate(output.splitlines())
                                           if "To move them aside and retry, run:" in line) + 1].strip()
        if os.name == "nt":
            self.assertTrue(command.startswith(f"Move-Item -LiteralPath '{dest}' -Destination '{dest}.failed-1' "), command)
            shell = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", command]
        else:
            self.assertTrue(command.startswith(f"mv {shlex.quote(str(dest))} {shlex.quote(str(dest) + '.failed-1')} && cd "))
            shell = ["sh", "-c", command]
        moved = subprocess.run(shell, input="\n\n\n", env=self.env, cwd=self.home, capture_output=True,
                               text=True, encoding="utf-8")
        self.assertEqual(moved.returncode, 0, moved.stdout + moved.stderr)
        self.assertTrue((dest.parent / (dest.name + ".failed-1") / "partial").is_file())
        self.assertTrue(next(self.home.glob(".fuselier/*/approved.json")).is_file())
        self.assertTrue((project / ".git/hooks/pre-commit").is_file())

    def test_unused_package_manager_does_not_block_setup(self):
        project = self.project()
        self.stub("make", "exit 0\n")
        self.stage(project, "Makefile", "test:\n\ttrue\n")
        self.stage(project, "web/package.json", '{"packageManager": "pnpm@9.0.0", "scripts": {"start": "vite"}}')
        self.env["PATH"] = self.sandbox(self.bin)
        plan = self.tools("plan", "Balanced", str(project), "-")
        self.assertNotIn("row\tMissing", plan)
        self.assertIn("row\tChecks\tmake -f Makefile test in ./\n", plan)

    @unittest.skipUnless(sys.platform == "linux" and os.geteuid(), "needs Linux without root")
    def test_missing_tool_lists_suppressed_prerequisites(self):
        project = self.project()
        self.stage(project, "package.json", '{"scripts": {"test": "vitest"}}')
        self.stage(project, "package-lock.json", "{}")
        self.stub("apt-get", "exit 0\n")
        self.stub("sudo", "exit 0\n")
        self.env["PATH"] = self.sandbox()
        plan = self.tools("plan", "Balanced", str(project), "-")
        self.assertIn("row\tMissing\tnode, npm, vitest (needed by this project's checks)", plan)
        self.assertNotIn("row\tInstall", plan)

    @unittest.skipIf(os.name == "nt", "needs a POSIX pseudo-terminal")
    def test_cancel_at_a_notes_page_stops_before_confirm(self):
        project = self.project()
        output, exit_code, _ = self.terminal(["sh", str(self.source / "install.sh")],
                                             [(b"\0338", b"1"), (b"\0338", b"\r"), (b"\0338", bytes(project) + b"\r"),
                                              (b"q cancels \033[0m", b"q\r")],
                                             rows=18, cols=80, COLORTERM="truecolor", PATH="/usr/bin:/bin")
        self.assertEqual(exit_code, 0, output)
        page = output.rindex("Enter shows more, q cancels")
        self.assertLess(output.index("Guided applies to every project"), page)
        self.assertIn("Cancelled. Nothing changed.", output[page:])
        self.assertNotIn("Continue? [Y/n]", output)
        self.assertFalse((self.home / ".fuselier").exists())
        self.assertFalse((project / ".git/fuselier-pre-commit").exists())

    @unittest.skipUnless(sys.platform == "linux" and os.geteuid(), "needs Linux without root")
    def test_python_bootstrap_keeps_earlier_results(self):
        project = self.project()
        for n in range(14):
            self.stage(project, f"part{n}/Makefile", "test:\n\ttrue\n")
        self.stub("make", "exit 0\n")
        self.stub("apt-get", f'ln -s {shlex.quote(os.path.realpath(sys.executable))} "$(dirname "$0")/python3"\n')
        self.stub("sudo", 'exec "$@"\n')
        path = self.sandbox(tools=(*self.SHELL, "ln"))
        output, exit_code, _ = self.terminal(["sh", str(self.source / "install.sh")],
                                             [(b"\0338", b"3"), (b"\0338", b"1\r"), (b"\0338", bytes(project) + b"\r"),
                                              (b"q cancels \033[0m", b"\r"), (b"\0338", b"\r"),
                                              (b"q cancels \033[0m", b"q\r")],
                                             rows=18, cols=80, COLORTERM="truecolor", PATH=path)
        self.assertEqual(exit_code, 0, output)
        first = output.index("Continue? [Y/n]")
        self.assertIn("Strict applies to every project that follows the global level.", output[:first])
        rest = output[output.rindex("q cancels"):]
        self.assertNotIn("Cancelled. Nothing changed.", rest)
        self.assertIn("Guidance and skills v", rest)
        self.assertIn("Project setup was skipped.", rest)
        self.assertTrue((self.home / ".claude" / "CLAUDE.md").is_file())
        self.assertEqual((self.home / ".fuselier" / "level").read_text(), "Strict")
        self.assertEqual(list(self.home.glob(".fuselier/*/approved.json")), [])

    def terminal(self, command, keys, rows=32, cols=100, **env):
        import pty
        import struct
        import termios
        import fcntl
        pid, fd = pty.fork()
        if not pid:
            fcntl.ioctl(0, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
            os.chdir(self.home)
            os.execvpe(command[0], command, dict(self.env, **env))
        import select
        import time
        deadline = time.monotonic() + 30

        def read(quiet):
            ready = select.select([fd], [], [], quiet)[0]
            self.assertLess(time.monotonic(), deadline, output.decode("utf-8", "replace")[-300:])
            if not ready:
                return None
            try:
                return os.read(fd, 65536)
            except OSError:
                return b""

        output = b""
        for marker, key in keys:
            start = len(output)
            while True:
                done = output[start:].endswith(marker)
                chunk = read(0.5 if done else 5)
                if chunk is None and done:
                    break
                self.assertTrue(chunk, output.decode("utf-8", "replace")[-300:])
                output += chunk
            os.write(fd, key)
        while chunk := read(5):
            output += chunk
        attributes = termios.tcgetattr(fd)
        ended, status = os.waitpid(pid, os.WNOHANG)
        if not ended:
            os.kill(pid, 9)
            os.waitpid(pid, 0)
            os.close(fd)
            self.fail("still waiting for input: " + output.decode("utf-8", "replace")[-300:])
        os.close(fd)
        return output.decode("utf-8"), os.waitstatus_to_exitcode(status), attributes

    @unittest.skipIf(os.name == "nt", "needs a POSIX pseudo-terminal")
    def test_restores_terminal(self):
        import termios
        for args, key, code in (((), b"q", 0), ((), b"\x03", 1), (("--customize",), b"q", 0),
                                (("--customize",), b"\x03", 1)):
            with self.subTest(args=args, key=key):
                output, exit_code, attributes = self.terminal(["sh", str(self.source / "install.sh"), *args],
                                                              [(b"\0338", key)], COLORTERM="truecolor")
                self.assertEqual(exit_code, code, output)
                self.assertIn("\033[38;2;92;108;184m", output)
                self.assertTrue(output.endswith("\033[0m\033[?25h"), output[-200:])
                self.assertTrue(attributes[3] & termios.ECHO and attributes[3] & termios.ICANON)
                self.assertFalse((self.home / ".claude").exists())

    @unittest.skipIf(os.name == "nt", "needs a POSIX pseudo-terminal")
    def test_level_selection_row(self):
        output, exit_code, _ = self.terminal(["sh", str(self.source / "install.sh")],
                                             [(b"\0338", b"\x1b[B"), (b"\0338", b"\r"), (b"\0338", b"\r"),
                                              (b"\0338", b"\r"), (b"\0338", b"n\r")],
                                             COLORTERM="truecolor", PATH="/usr/bin:/bin")
        self.assertEqual(exit_code, 0, output)
        name = self.env.get("LC_ALL") or self.env.get("LC_CTYPE") or self.env.get("LANG", "")
        marker = "\u25b6" if re.search("utf-?8", name, re.I) else ">"
        self.assertIn(f"\033[48;2;58;58;66m\033[1m{marker} 2 Balanced", output)
        self.assertIn(f"\033[48;2;58;58;66m\033[1m{marker} 3 Strict", output)
        self.assertIn("Strict, saved in ~/.fuselier/level", output)
        self.assertIn("Cancelled. Nothing changed.", output)
        self.assertFalse((self.home / ".fuselier").exists())

    @unittest.skipIf(os.name == "nt", "needs a POSIX pseudo-terminal")
    def test_plain_without_color(self):
        output, exit_code, _ = self.terminal(["sh", str(self.source / "install.sh")],
                                             [(b"(Enter keeps Balanced): ", b"\x04")], NO_COLOR="1")
        self.assertEqual(exit_code, 0, output)
        self.assertNotRegex(output, "\033\\[[0-9;]*m")
        self.assertIn("Cancelled. Nothing changed.", output)

    @unittest.skipIf(os.name == "nt", "needs a POSIX pseudo-terminal")
    def test_setup_screens_restore_terminal(self):
        output, exit_code, _ = self.terminal([sys.executable, "-I", "-S", "-B", str(self.source / "tools.py")],
                                             [(b"\0338", b"\x03")], COLORTERM="truecolor")
        self.assertNotEqual(exit_code, 0)
        self.assertIn("Optional setup", output)
        footer = output.rindex("\0337\033[32;1H")
        self.assertTrue(output.startswith("\0337\033[32;1H\033[2K\0338", footer), output[footer:footer + 40])
        self.assertIn("\033[0m", output[footer:])

    @unittest.skipIf(os.name == "nt", "needs a POSIX pseudo-terminal")
    def test_launch_prompt_on_setup_screen(self):
        project = self.home.parent / "project"
        subprocess.run(["git", "init", "-q", str(project)], check=True, env=self.env)
        output, exit_code, _ = self.terminal([sys.executable, "-I", "-S", "-B", str(self.source / "tools.py")],
                                             [(b"\0338", b"4\r"), (b"\0338", bytes(project) + b"\r"),
                                              (b"\0338", b"\r")], COLORTERM="truecolor")
        self.assertEqual(exit_code, 0, output)
        self.assertIn("Launch one client (Enter skips): ", output)
        self.assertIn("Session skipped.", output)


if __name__ == "__main__":
    unittest.main()
