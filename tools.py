"""fuselier implementation of optional, interactive project tool setup."""

import contextlib
import io
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import tomllib

sys.path.insert(0, str(Path(__file__).resolve().parent))
import checks as q


SYSTEM = {
    "node": ("OpenJS.NodeJS.LTS", "nodejs", "node"),
    "npm": ("OpenJS.NodeJS.LTS", "npm", "node"),
    "go": ("GoLang.Go", "golang-go", "go"),
    "make": (None, "make", "make"),
    "shfmt": (None, "shfmt", "shfmt"),
}
JS_TOOLS = {"eslint": "eslint", "tsc": "typescript", "jest": "jest", "vitest": "vitest",
            "prettier": "prettier", "biome": "@biomejs/biome", "mocha": "mocha",
            "markdownlint": "markdownlint-cli"}
WINDOWS = os.name == "nt"
BIN = "Scripts" if WINDOWS else "bin"
EXE = ".exe" if WINDOWS else ""
LOGO = (("        ⣤", "        g"), ("       ⢰⣿⡆", "       ggg"), ("       ⠸⣿⠇", "       ggg"),
        ("     ⣀⣤⠚⠛⠓⣤⣀", "     nngggnn"), ("   ⣴⣿⣿⣿⣿⣀⣿⣿⣿⣿⣦", "   nnnnngnnnnn"),
        ("  ⣼⣿⣿⢲⣤⣠⣿⣄⣠⡔⣿⣿⣷", "  nnngggggggnnn"), (" ⢸⣿⣿⣀⣠⣿⣿⣿⣿⣿⣄⣀⣿⣿⡇", " nnngggggggggnnn"),
        (" ⣼⣿⣿⠉⠙⣿⣿⣿⣿⣿⠋⠉⣿⣿⣷", " nnngggggggggnnn"), (" ⣿⣿⣿⣿⠼⠛⠙⣿⠋⠛⠧⣿⣿⣿⣿", " nnnngggggggnnnn"),
        ("⠸⣿⣿⣿⣿⣿⣿⣿⠉⣿⣿⣿⣿⣿⣿⣿⠧", "nnnnnnnngnnnnnnnn"), (" ⢸⡇⠉⠙⠛⠻⠿⠿⠿⠟⠛⠋⠉⢸⡇", " ggnnnnnnnnnnngg"),
        ("  ⢿⡀         ⢀⡾", "  gg         gg"), ("  ⠈⠳⣄⣀     ⣀⣠⡞⠁", "  gggo     oggg"),
        ("    ⠲⠻⠶⣦⣤⣴⠶⠟⠖", "    orrrrrrro"))
PALETTE = {24: ("38;2;140;140;150", "38;2;92;108;184", "38;2;227;177;64", "38;2;243;137;29", "38;2;219;37;46"),
           256: ("38;5;245", "38;5;61", "38;5;179", "38;5;208", "38;5;160"),
           16: ("90", "34", "33", "33", "31")}
PROMPTS = (("Type yes to apply", ("Apply", "yes Enter"), ("Cancel", "Enter")),
           ("Type yes to save", ("Save", "yes Enter"), ("Cancel", "Enter")),
           ("Type yes to launch", ("Launch", "yes Enter"), ("Skip", "Enter")),
           ("Allow these checks", ("Allow", "yes Enter"), ("Decline", "Enter")),
           ("Choose a number", ("Choose", "number Enter"), ("Keep", "Enter"), ("Cancel", "q Enter")),
           ("Launch one client", ("Launch", "number Enter"), ("Skip", "Enter")),
           ("Skip numbers", ("Skip", "numbers Enter"), ("Keep all", "Enter")),
           ("Extra check executable", ("Add", "name Enter"), ("Finish", "Enter")),
           ("Relative folder", ("Folder", "path Enter"), ("Project root", "Enter")),
           ("File pattern", ("Pattern", "glob Enter"), ("All files", "Enter")),
           ("One literal argument", ("Add", "argument Enter"), ("Finish", "Enter")))


class Screen:
    def __init__(self):
        self.out = None
        self.styled = False
        self.console = None
        self.pinned = False
        self.pending = ""
        self.used = 0
        self.column = 1

    def start(self):
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            return
        self.out = sys.stdout
        q.note = self.note
        q.input = self.prompt
        sys.stdout = self
        self.size()
        term = os.getenv("TERM") or ("" if WINDOWS else "dumb")
        if os.getenv("NO_COLOR") or term == "dumb" or not self.roomy or not self.virtual_terminal():
            return
        locale = os.getenv("LC_ALL") or os.getenv("LC_CTYPE") or os.getenv("LANG") or ""
        self.unicode = (bool(os.getenv("WT_SESSION") or os.getenv("TERM_PROGRAM")) if WINDOWS
                        else bool(re.search("utf-?8", locale, re.I)))
        depth = 24 if WINDOWS or os.getenv("WT_SESSION") or os.getenv("COLORTERM") in ("truecolor", "24bit") else (
            256 if "256color" in term else 16)
        self.dim, *colors = (f"\033[{code}m" for code in PALETTE[depth])
        self.colors = dict(zip("ngor", colors))
        found = re.search(r"coding rules \(v(\d+)\)", (Path(__file__).parent / "AGENTS.md").read_text(encoding="utf-8"))
        self.version = "v" + found[1] if found else ""
        self.styled = True
        self.size()

    def virtual_terminal(self):
        if not WINDOWS:
            return True
        try:
            import ctypes
            kernel = ctypes.windll.kernel32
            handle = kernel.GetStdHandle(-11)
            mode = ctypes.c_uint32()
            if kernel.GetConsoleMode(handle, ctypes.byref(mode)) and kernel.SetConsoleMode(handle, mode.value | 4):
                self.console = kernel, handle, mode.value
                return True
        except (ImportError, AttributeError, OSError):
            pass
        return False

    def stop(self):
        if self.out:
            self.flush()
            self.clear_footer()
            if self.styled:
                self.out.write("\033[0m")
            self.out.flush()
            sys.stdout = self.out
            q.note = print
            q.input = input
            self.out = None
            self.styled = False
        if self.console:
            kernel, handle, mode = self.console
            kernel.SetConsoleMode(handle, mode)
            self.console = None

    def size(self):
        self.cols, self.rows = os.get_terminal_size(self.out.fileno())
        self.roomy = self.cols >= 60 and self.rows >= 18
        if self.styled and not self.roomy:
            self.out.write("\033[0m")
            self.styled = False
        self.width = min(self.cols - 2, 72) if self.styled else max(self.cols - 1, 20)
        self.pad = " " * ((self.cols - self.width) // 2) if self.styled else ""

    def wrap(self, text):
        indent = text[:len(text) - len(text.lstrip(" "))]
        room = self.width - len(indent)
        lines, line = [], ""
        for word in text.split():
            if len(word) > room:
                word = self.shorten(word, room)
            if len(word) > room:
                if line:
                    lines.append(line)
                line = ""
                for piece in re.findall(r"[^\\/]+[\\/]?|[\\/]", word):
                    if line and len(line) + len(piece) > room:
                        lines.append(line)
                        line = ""
                    line += piece
            elif line and len(line) + 1 + len(word) > room:
                lines.append(line)
                line = word
            else:
                line = f"{line} {word}" if line else word
        return [indent + part for part in [*lines, line]]

    @staticmethod
    def shorten(word, room):
        word = word.replace(str(Path.home()), "~", 1)
        if len(word) > room:
            word = re.sub(r"[0-9a-f]{40,}", lambda digest: digest[0][:12] + "...", word)
        pieces = re.findall(r"[^\\/]+[\\/]?|[\\/]", word)
        if len(word) > room and len(pieces) > 2:
            head, tail = pieces[0], ""
            for piece in reversed(pieces[1:]):
                if len(head) + 4 + len(piece + tail) > room:
                    break
                tail = piece + tail
            if tail:
                word = head + "..." + ("\\" if "\\" in word else "/") + tail
        return word

    def emit(self, text, style=""):
        plain = re.sub(r"\033\[[0-9;]*m", "", text)
        for part in [text] if len(plain) <= self.width else self.wrap(plain):
            if self.styled:
                self.out.write(f"{self.pad}{style}{part}\033[0m\033[K\n")
            else:
                self.out.write(part + "\n")
            self.used += 1

    def write(self, text):
        self.pending += text
        while "\n" in self.pending:
            line, self.pending = self.pending.split("\n", 1)
            if self.styled and (option := re.fullmatch(r"(\d+)\.? (\S.*?)(?: - (.*))?", line)):
                number, label, detail = option.groups()
                line = f"{self.dim}{number}\033[0m  \033[1m{label}\033[0m" + (f"  {self.dim}{detail}" if detail else "")
            self.emit(line)
        return len(text)

    def flush(self):
        if self.out and self.pending:
            text, self.pending = self.pending, ""
            if len(text) > self.width:
                *lines, text = self.wrap(text.rstrip())
                text += " "
                for line in lines:
                    self.emit(line, "\033[1m")
            self.out.write(f"{self.pad}\033[1m{text}\033[0m" if self.styled else text)
            self.column = len(self.pad) + len(text) + 1
        if self.out:
            self.out.flush()

    def fileno(self):
        raise OSError("wrapped output has no file descriptor")

    def isatty(self):
        return self.out.isatty()

    def center(self, text, style=""):
        self.out.write(" " * max((self.cols - len(text)) // 2, 0) + f"{style}{text}\033[0m\033[K\n")
        self.used += 1

    def frame(self, prompt, body=0):
        if not self.styled:
            return False
        self.flush()
        self.size()
        if not self.styled:
            return False
        self.out.write(f"\033[{self.rows};1H" + "\n" * self.rows + "\033[H\n")
        self.used = 1
        if body + 21 <= self.rows:
            for glyphs, colors in LOGO:
                line = " " * ((self.cols - 17) // 2)
                for glyph, color in zip(glyphs, colors):
                    if glyph != " " and not self.unicode:
                        glyph = " .:#"[(bin(ord(glyph) - 0x2800).count("1") + 3) // 3]
                    line += f"{self.colors[color]}{glyph}\033[0m" if glyph != " " else glyph
                self.out.write(line + "\033[K\n")
            self.used += len(LOGO)
        self.center("fuselier", "\033[1m")
        self.center(self.version, self.dim)
        self.out.write("\n")
        self.center(prompt, self.dim)
        self.out.write("\n")
        self.used += 2
        return True

    def line(self, text, style=""):
        if self.out:
            self.flush()
            self.emit(text, style if self.styled else "")
        else:
            print(text)

    def note(self, *parts):
        self.line(" ".join(map(str, parts)), self.dim if self.styled else "")

    def blank(self):
        if self.styled:
            self.emit("")

    def footer(self, hints):
        if not hints:
            return
        bar = f" {self.dim}|\033[0m ".join(f"{action} {self.dim}{keys}\033[0m" for action, keys in hints)
        if self.used + 1 < self.rows:
            self.out.write(f"\0337\033[{self.rows};1H{self.pad}{bar}\033[K\0338")
            self.pinned = True
        else:
            self.out.write(f"\n{self.pad}{bar}\033[K")
            self.used += 1

    def clear_footer(self):
        if self.pinned:
            self.out.write(f"\0337\033[{self.rows};1H\033[2K\0338")
            self.pinned = False

    def prompt(self, text):
        return self.ask(text, *next((hints for start, *hints in PROMPTS if text.startswith(start)), ()))

    def ask(self, prompt, *hints):
        if not self.styled:
            return input(prompt)
        self.flush()
        self.pending = prompt
        self.flush()
        self.used += 1
        self.footer(hints)
        if hints and not self.pinned:
            self.out.write(f"\033[1A\033[{self.column}G")
        self.out.flush()
        try:
            answer = sys.stdin.readline()
        finally:
            self.clear_footer()
        if not answer:
            raise EOFError
        return answer.removesuffix("\n")


screen = Screen()


def external(name):
    try:
        path = q.executable(name)
    except SystemExit:
        return None
    if sys.platform == "linux" and re.match(r"/mnt/[a-zA-Z]/", path):
        return None
    return path


def system_command(name):
    winget, apt, brew = SYSTEM.get(name, (None, None, None))
    if WINDOWS and winget and (tool := external("winget.exe")):
        return [tool, "install", "--exact", "--source", "winget", "--id", winget, "--no-upgrade"]
    if sys.platform == "darwin" and brew and (tool := external("brew")):
        return [tool, "install", brew]
    if sys.platform == "linux" and apt and (tool := external("apt-get")):
        command = [tool, "install", "--no-remove", "-y", apt]
        if not os.geteuid():
            return command
        if sudo := external("sudo"):
            return [sudo, *command]


def python_spec(folder, files, name):
    if any(root / lock in files for root in (folder, *folder.parents)
           for lock in ("uv.lock", "poetry.lock", "Pipfile.lock", "pdm.lock")):
        return None
    requirements = []
    project = folder / "pyproject.toml"
    if project in files:
        data = tomllib.loads(q.manifest(files, project))
        if "poetry" in data.get("tool", {}):
            return None
        meta = data.get("project", {})
        requirements.extend(meta.get("dependencies", []))
        for group in [*meta.get("optional-dependencies", {}).values(), *data.get("dependency-groups", {}).values()]:
            requirements.extend(group)
    path = folder / "requirements.txt"
    if path in files:
        requirements.extend(q.manifest(files, path).splitlines())
    specs = set()
    for line in requirements:
        if not isinstance(line, str) or line.strip().startswith("-"):
            return None
        line = line.partition("#")[0].strip().lower()
        if re.match(name + r"(?![\w.-])", line):
            if not re.fullmatch(name + r"(?: *(?:==|>=|<=|~=|>|<)\d+(?:\.\d+){0,3})?", line):
                return None
            specs.add(line.replace(" ", ""))
    return next(iter(specs), name) if len(specs) <= 1 else None


def npm_spec(package, roots, packages, files):
    for root in roots:
        data = packages[root]
        spec = data.get("devDependencies", {}).get(package, data.get("dependencies", {}).get(package))
        if spec is not None:
            if not re.fullmatch(r"[~^]?\d+\.\d+\.\d+", spec):
                return None
            for parent in roots:
                for lock in ("npm-shrinkwrap.json", "package-lock.json"):
                    if parent / lock not in files:
                        continue
                    entries = json.loads(q.manifest(files, parent / lock)).get("packages", {})
                    for member in roots:
                        if parent != member and parent not in member.parents:
                            continue
                        entry = entries.get(str(member.relative_to(parent) / "node_modules" / package), {})
                        version = entry.get("version", "")
                        if version:
                            if not re.fullmatch(r"\d+\.\d+\.\d+", version):
                                return None
                            low = tuple(map(int, spec.lstrip("^~").split(".")))
                            locked = tuple(map(int, version.split(".")))
                            fixed = 3
                            if spec.startswith("~"):
                                fixed = 2
                            if spec.startswith("^"):
                                fixed = 1 if low[0] else 2 if low[1] else 3
                            if locked >= low and low[:fixed] == locked[:fixed]:
                                return package + "@" + version
                            return None
                    return None
            return None if WINDOWS and "^" in spec else package + "@" + spec
    return package


def scan(state, files, missing=None):
    lack = missing.append if missing is not None else lambda name: None
    packages = {p.parent: json.loads(q.manifest(files, p)) for p in files if p.name == "package.json"}
    jobs = list(q.discover(files, packages))
    actions = []
    systems = set()

    def system(name, reason):
        if name in systems:
            return
        systems.add(name)
        if path := external(name):
            print(f"  {name} on PATH: {path!r}")
        elif cmd := system_command(name):
            if not any(a[2] == [cmd] for a in actions):
                package = "node with npm" if name == "node" and sys.platform != "linux" else name
                actions.append((f"{reason} Missing {package}", None, [cmd], name, None))
        else:
            print(f"  {reason} missing {name}: manual install, no supported manager/package on PATH.")
            if reason.startswith("Required"):
                lack(name)

    used = {argv[0] for _, _, argv, _ in jobs}
    for folder, kind, argv, why in jobs:
        print(f"{str(folder)!r} required {argv!r} ({why})")
        if argv[0] == "make":
            system("make", "Required Makefile target. Review recipe dependencies manually.")
        elif kind == "go":
            system("go", "Required go test. Includes go vet and gofmt.")
    if any(p.suffix == ".go" or p.name == "go.mod" for p in files):
        system("go", "Optional Go vet, test and gofmt.")
        if not external("gofmt"):
            print("  Optional gofmt missing from PATH. Check the Go installation.")
    if any(p.suffix == ".sh" for p in files):
        system("shfmt", "Optional shell formatting.")

    roots = {p.parent for p in files if p.name in q.MANIFESTS or p.name == "requirements.txt"}
    if any(p.suffix in q.JS - {".css", ".json"} and not packages.keys() & set(p.parents) for p in files):
        print("JS/TS without package.json: consider Biome and Vitest.")
        q.note("Stage a manifest and manager first.")
    python = {p.parent for p in files if p.name in q.PYTHON or p.name == "requirements.txt"}
    for p in files:
        if p.suffix in q.PY:
            python.add(next((parent for parent in p.parents if parent in roots), q.P(".")))
    for folder in sorted(python | packages.keys()):
        home = q.tool_home(state, folder, files)
        installed = dict(q.configured(home))
        print(f"Package {str(folder)!r}")
        if folder in python:
            for name in ("ruff", "pytest"):
                required = any(d == folder and k == name for d, k, _, _ in jobs)
                reason = ("Required by config" if required else "Optional Python " +
                          ("lint" if name == "ruff" else "tests")) + ": " + name
                venv = Path(folder) / ".venv" / BIN
                if (venv / (name + EXE)).is_file():
                    print(f"  {name} in local .venv; checkout tools are excluded from snapshots.")
                if name in installed:
                    print(f"  {reason} verified install {installed[name]!r}")
                    continue
                if name == "ruff" and (path := external(name)):
                    print(f"  {reason} on PATH: {path!r}")
                    continue
                if name == "pytest":
                    prefix = Path(sys.executable).parent.parent
                    if not (prefix / "pyvenv.cfg").is_file():
                        prefix = Path(sys.prefix)
                    site = "Lib" if WINDOWS else f"lib/python{sys.version_info.major}.{sys.version_info.minor}"
                    module = prefix / site / "site-packages/pytest/__main__.py"
                    if module.is_file():
                        print(f"  {reason} module found for {sys.executable!r}; import untested.")
                        continue
                spec = python_spec(folder, files, name)
                if not spec:
                    print(f"  {reason}: manual install with project constraints/lock.")
                    if required:
                        lack(name)
                    continue
                dest = home / name
                interpreter = str(dest / BIN / ("python" + EXE))
                binary = Path(BIN) / (("python" if name == "pytest" else name) + EXE)
                actions.append((f"{reason} in {str(folder)!r}", dest, [[sys.executable, "-I", "-S", "-m", "venv", str(dest)],
                                               [interpreter, "-I", "-m", "pip", "--isolated", "install",
                                                "--only-binary=:all:", spec]], name, binary))
        if folder not in packages:
            continue
        pm = q.manager(folder, packages, files)
        if not pm:
            print("  JS/TS: missing or ambiguous manager. Resolve it before setup.")
            print("  Consider Biome and Vitest.")
            continue
        owners = list(q.package_roots(folder, packages))
        scripts = packages[folder].get("scripts", {})
        needs = {}
        if pm != "bun":
            system("node", "Required by package scripts." if used & set(q.LOCKS.values()) - {"bun"} else f"Optional for {pm}.")
        system(pm, ("Required" if pm in used else "Optional") + " package manager.")
        for d, _, argv, _ in jobs:
            if d != folder or argv[0] != pm:
                continue
            task = argv[-1]
            for key in ("pre" + task, task, "post" + task):
                if key not in scripts:
                    continue
                for part in re.split(r"&&|\|\||[;|]", scripts[key]):
                    if not part.split():
                        continue
                    name = part.split()[0]
                    if name in JS_TOOLS:
                        needs[name] = "Required by " + key
                    elif name not in ("node", pm):
                        print(f"  Review {name!r} in {key} manually; script dependencies unverified.")
        for task, candidates in [("lint", ("eslint", "biome")), ("test", ("jest", "mocha", "vitest"))]:
            if task not in scripts and not packages[folder].get("workspaces"):
                candidate = next((name for name in candidates if any(
                    JS_TOOLS[name] in packages[root].get(group, {}) for root in owners
                    for group in ("dependencies", "devDependencies"))), candidates[-1])
                needs.setdefault(candidate, "Optional JS/TS " + task)
        for name, why in needs.items():
            reason = f"{why}: {name} in {str(folder)!r}"
            if name in installed or external(name):
                print(f"  {reason} at {installed.get(name) or external(name)!r}")
                continue
            if any((Path(root) / "node_modules/.bin" / (name + (".cmd" if WINDOWS else ""))).is_file()
                   for root in owners):
                print(f"  {name} local only; ignored node_modules absent in snapshots.")
            spec = npm_spec(JS_TOOLS[name], owners, packages, files) if pm == "npm" else None
            if not spec or not external("npm") or not external("node"):
                print(f"  {reason}: manual with {pm} constraints or rerun after prerequisites.")
                if why.startswith("Required"):
                    lack(name)
                continue
            cmd = [external("npm"), "install", "--prefix", ".", "--no-save", "--package-lock=false",
                   "--ignore-scripts", "--engine-strict", "--no-audit", "--no-fund", spec]
            actions.append((reason, home / name, [cmd], name,
                            Path("node_modules/.bin") / (name + (".cmd" if WINDOWS else ""))))
    available = []
    for action in actions:
        dest = action[1]
        if dest and (dest.exists() or dest.is_symlink()):
            print(f"{action[0]}: missing or incomplete.")
            print(f"Preserving {str(dest)!r}")
            q.note("Inspect and move it before retry.")
            if not action[0].startswith("Optional"):
                lack((package(action), dest))
        else:
            available.append(action)
    return sorted(available, key=lambda a: a[0].startswith("Optional"))


def probe(name):
    if name == "pytest":
        return ["-m", "pytest", "--version"]
    return ["version"] if name == "go" else ["--version"]


def install(action, quiet=False):
    _, dest, commands, name, binary = action
    with tempfile.TemporaryDirectory(prefix="fuselier-probe-") as tmp:
        if dest:
            dest.mkdir(mode=0o700, parents=True)
        for command in commands:
            subprocess.run(command, cwd=dest or tmp, check=True, capture_output=quiet)
        path = external(str(dest / binary) if dest else name)
        if not path:
            q.fail(f"{name} still missing. Refresh PATH and retry.")
        subprocess.run([path, *probe(name)], cwd=tmp, check=True, timeout=30, stdin=subprocess.DEVNULL,
                       env=q.check_environment(), capture_output=quiet)
        if dest:
            with (dest / "verified").open("x", encoding="utf-8") as marker:
                marker.write(str(binary))


def project(folder):
    os.chdir(folder)
    root = Path.cwd()
    os.environ["GIT_NO_LAZY_FETCH"] = "1"
    if any(os.getenv(key) for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR")):
        q.fail("unset Git directory and index overrides before selecting a project.")
    if Path(os.fsdecode(q.git("rev-parse", "--show-toplevel").rstrip(b"\n"))).resolve() != root:
        q.fail("choose the Git worktree root.")
    common = Path(os.fsdecode(q.git("rev-parse", "--git-common-dir").rstrip(b"\n"))).resolve()
    state = q.registration(common)
    for item in (state.parent, state, state / "approved.json"):
        if item.exists() or item.is_symlink():
            q.safe(item)
    if state.resolve().is_relative_to(root) or Path(sys.executable).resolve().is_relative_to(root):
        q.fail("Python and tool storage must be outside the checkout.")
    if b"worktree " + os.fsencode(root.as_posix()) not in q.git("worktree", "list", "--porcelain", "-z").split(b"\0"):
        q.fail("expected a registered worktree.")
    return common, state


def setup_tools(state, guided=False):
    root = Path.cwd()
    screen.frame("Missing tools", 30)
    print(f"Scanning staged files in {str(root)!r}", flush=True)
    q.note(f"Python {sys.version.split()[0]} at {sys.executable!r}")
    q.note("Snapshots exclude ignored dependencies.")
    q.note("PATH and file detection do not prove that scripts or imports work.")
    if (state / "approved.json").exists():
        q.note("Existing approvals unchanged.")
        q.note("Review checks again before using new tools.")
    print()
    files = q.index()
    if not files:
        q.fail("no staged or committed files. Stage project manifests and retry.")
    if not guided and sys.stdin.isatty() and sys.stdout.isatty():
        q.choose_level(state)
    print(q.status(state))

    def summary():
        if guided:
            return
        command = q.cli_command()
        print(q.status(state))
        print("Check approvals unchanged. No project tests run. From the project root, review before enabling:")
        print(command, "manual --dev" if q.level(state)[0] == "Guided" else "enable --dev")
        print("Use manual --dev for existing hooks. Add the printed Stop entry for automatic agent feedback.")
        print("Then run", command, "work")
        print("Optional launcher banner and session controls. Review command files with", command, "commands")
        print("Undo: remove any added Stop entry, run", command, "disable if enabled, then remove unused private tool folders.")

    actions = scan(state, files)
    if not actions:
        print()
        print("Summary: no automatic installs to offer.")
        q.note("Review PATH and manual items above.")
        summary()
        return "No installs offered"
    print()
    print("Select installs to review.")
    q.note("Private tools require check approval.")
    q.note("System packages use manager defaults.")
    print()
    for i, (reason, dest, commands, name, binary) in enumerate(actions, 1):
        print(f"{i}. {reason} ({'private' if dest else 'system'})")
    answer = screen.ask("Numbers separated by spaces (Enter cancels): ",
                        ("Choose", f"1-{len(actions)}"), ("Several", "Space"), ("Cancel", "Enter")).split()
    if not answer or answer in (["q"], ["no"]):
        print("Cancelled. No installs or check changes.")
        summary()
        return "Installs skipped"
    if not all(n.isdecimal() for n in answer):
        q.fail("choose only listed numbers. No installations attempted.")
    selected = {int(n) for n in answer}
    if not selected <= set(range(1, len(actions) + 1)):
        q.fail("invalid selection.")
    chosen = [actions[i - 1] for i in sorted(selected)]
    for reason, dest, commands, name, binary in chosen:
        print()
        print(reason, repr(str(dest)) if dest else "system")
        for command in commands:
            print(shlex.join(command) if guided else json.dumps(command))
        verify = [str(dest / binary) if dest else name, *probe(name)]
        print("Verify in a clean directory:", shlex.join(verify) if guided else json.dumps(verify))
        if dest:
            print(f"Record {str(binary)!r} in verified for next review")
            q.note("(Python command or package PATH).")
    print()
    q.note("No project edits or hook changes.")
    print("Trust these managers and downloads?")
    screen.blank()
    if screen.ask("Type yes to apply: ", ("Apply", "yes Enter"), ("Cancel", "Enter")) != "yes":
        print("Cancelled. No installs or check changes.")
        summary()
        return "Installs skipped"
    if q.index() != files:
        q.fail("staged files changed during review. Retry setup.")
    results = []
    for action in chosen:
        print("Installing and verifying", action[0], flush=True)
        try:
            install(action)
            results.append("Version verified: " + (action[0] if action[1] else action[3]))
        except (OSError, SystemExit, subprocess.SubprocessError) as error:
            results.append(f"Failed: {action[0]}: {error}. Inspect partial installation before retry.")
    print("Rechecking staged requirements and optional tools...")
    remaining = scan(state, q.index())
    print(f"Summary: selected {len(chosen)}, skipped {len(actions) - len(chosen)}.")
    print(*results, sep="\n")
    for action in remaining:
        print("Still missing:", action[0])
    if any(not a[1] for a in chosen):
        q.note("Undo system installations through the package manager.")
        q.note("Refresh PATH before retrying.")
    summary()
    if guided:
        return f"Skipped {len(actions) - len(chosen)}, still missing {len(remaining)}. " + ", ".join(results)
    if any(result.startswith("Failed:") for result in results):
        q.fail("Some installations were not verified.")


def unique_keys(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        q.fail("duplicate settings keys. Review manually.")
    return result


def owned(entry):
    return q.digest(json.dumps(entry, sort_keys=True).encode()).encode()


def hook_change(client, path, state, remove):
    runner = state / "checks.py"
    entry = q.stop_entry(runner, client)
    previous = {"hooks": [q.stop_handler(runner)]}
    if (not path.is_absolute() or ".." in path.parts or path.is_relative_to(Path.cwd())
            or (WINDOWS and not re.fullmatch("[a-zA-Z]:", path.drive))
            or (sys.platform == "linux" and re.match(r"/mnt/[a-zA-Z]/", str(path)))
            or not all(str(value).isprintable() for value in entry["hooks"][0].values())):
        q.fail("unsupported hook path. Review manually.")
    for arg in q.hook_args(runner) if WINDOWS else ():
        if char := q.shell_special(arg):
            q.fail(f"{arg} contains {char!r}, which a shell would interpret. "
                   "Use a Python and home folder without it for the completion hook.")
    marker = state / (client + "-" + q.digest(os.fsencode(str(path))) + ".hook")
    for item in (*path.parents, path, state.parent, state, marker):
        if item.exists() or item.is_symlink():
            q.safe(item)
    if path.exists() and not path.is_file():
        q.fail("expected a regular settings file.")
    if client == "codex" and not remove:
        config = path.with_name("config.toml")
        if config.exists() or config.is_symlink():
            q.safe(config)
            inline = tomllib.loads(config.read_text(encoding="utf-8-sig")).get("hooks", {})
            if not isinstance(inline, dict) or "Stop" in inline or state.name in str(inline):
                q.fail(f"review inline hooks in {config} first.")
    before = path.read_bytes() if path.exists() else None
    data = json.loads(before.decode("utf-8-sig"), object_pairs_hook=unique_keys) if before is not None else {}
    if before and json.loads(before, parse_float=str) != json.loads(json.dumps(data), parse_float=str):
        q.fail("cannot preserve numeric settings exactly. Review manually.")
    if not isinstance(data, dict) or not isinstance(data.get("hooks", {}), dict):
        q.fail("expected settings and hooks objects.")
    groups = data.setdefault("hooks", {}).setdefault("Stop", [])
    for event, entries in data["hooks"].items():
        if not isinstance(entries, list):
            q.fail(f"unsupported settings for {event!r}.")
        for group in entries:
            if not isinstance(group, dict) or not isinstance(group.get("hooks"), list):
                q.fail(f"unsupported hook group for {event!r}.")
            for item in group["hooks"]:
                if (not isinstance(item, dict) or not isinstance(item.get("type"), str)
                        or (item["type"] == "command" and not isinstance(item.get("command"), str))):
                    q.fail(f"unsupported hook for {event!r}.")
    matches = [group for group in groups if state.name in str(group).lower()]
    receipt = marker.read_bytes() if marker.exists() else None
    if len(matches) > 1:
        q.fail("multiple entries for this runner. Review manually.")
    if remove:
        if receipt and (not matches or receipt != owned(matches[0])):
            q.fail("managed entry changed or missing. Review manually.")
        status = "remove" if receipt else "absent"
    elif matches == [entry]:
        status = "present"
    elif entry != previous and matches == [previous] and receipt == owned(previous) == owned(matches[0]):
        status = "update"
    elif matches or receipt:
        q.fail("conflicting entry or receipt. Review manually.")
    else:
        status = "add"
    return dict(status=status, before=before, data=data, groups=groups, matches=matches, receipt=receipt,
                marker=marker, entry=entry)


def hook_status(client, path, state):
    try:
        return hook_change(client, path, state, False)["status"]
    except SystemExit as error:
        return f"error: {error}"


def completion(client, path, state, remove, confirmed=False, expect=None):
    change = hook_change(client, path, state, remove)
    status, groups, matches, receipt, marker = (change[key] for key in ("status", "groups", "matches", "receipt", "marker"))
    if expect is not None and status != expect:
        q.fail("the completion hook changed after the summary. Nothing written. Rerun the installer.")
    if status == "absent":
        return "Skipped. No managed entry"
    if status == "present":
        return "Already present. Review host approval"
    entry = matches[0] if remove else change["entry"]
    if remove:
        groups.remove(entry)
    elif status == "update":
        groups[groups.index(matches[0])] = entry
    else:
        groups.append(entry)
    updated = (json.dumps(change["data"], indent=2, allow_nan=False) + "\n").encode()
    verb = {"remove": "Remove", "update": "Update", "add": "Add"}[status]
    if not confirmed:
        handler = entry["hooks"][0]
        screen.frame("Completion hook", 9 if status == "update" else 8)
        print(verb, "one completion hook in", path)
        print(handler["command"], "(120 second timeout)")
        if status == "update":
            print("Adds a PowerShell form for Codex on Windows:", handler["commandWindows"])
        print("Remove" if remove else "Update" if status == "update" else "Record", "ownership at", marker)
        print()
        q.note("Settings will be reformatted. Other entries stay in place.")
        print()
        if screen.ask("Type yes to apply: ", ("Apply", "yes Enter"), ("Cancel", "Enter")) != "yes":
            return "Skipped"
    path.parent.mkdir(parents=True, exist_ok=True)
    for item in (*path.parents, path, state.parent, state, marker):
        if item.exists() or item.is_symlink():
            q.safe(item)
    if (marker.read_bytes() if marker.exists() else None) != receipt:
        q.fail("ownership changed during review.")
    q.write(path, updated, 0o600, change["before"])
    if remove:
        if marker.read_bytes() != receipt:
            q.fail(f"hook removed but receipt changed at {marker}.")
        marker.unlink()
        return "Removed"
    q.write(marker, owned(entry), 0o600, receipt)
    return "Updated. Restart and review host approval" if status == "update" else "Added. Restart and review host approval"


def options(title, labels, notes=()):
    if not screen.frame(title, len(labels) + len(notes) + 4):
        for note in notes:
            print(note)
        return False
    for note in notes:
        screen.note(note)
    if notes:
        screen.blank()
    for number, label in enumerate(labels, 1):
        screen.line(f"{screen.dim}{number}\033[0m  \033[1m{label}")
    screen.blank()
    return True


def select(title, labels, default="skips", notes=()):
    if not options(title, labels, notes):
        print(title)
        for number, label in enumerate(labels, 1):
            print(f"  {number} {label}")
    while True:
        numbers = screen.ask(f"Choose numbers separated by spaces (Enter {default}): ",
                             ("Choose", f"1-{len(labels)}"), ("Several", "Space"), ("Confirm", "Enter")).split()
        if set(numbers) <= set(map(str, range(1, len(labels) + 1))):
            return sorted({int(n) for n in numbers})
        screen.line("Choose only listed numbers.")


def configure_checks():
    when = select("Check timing", ["Before commit", "During development (current edits and optional completion hooks)"],
                  "selects manual staged checks only")
    commit = 1 in when
    dev = 2 in when
    args = ["enable" if commit else "manual"]
    if dev:
        args.append("--dev")
        repairs = ["Repairs edit covered files after checks pass.", "Use forward slashes and relative paths."]
        for choice in select("Optional repairs", ["Trim changed lines in one Python file", "gofmt", "shfmt"],
                             notes=repairs):
            if choice == 1:
                if path := screen.ask("Python source file (Enter skips): ", ("Skip", "Enter")):
                    args.append("--fix-python=" + path)
            else:
                tool = "gofmt" if choice == 2 else "shfmt"
                while folder := screen.ask(f"Source folder for {tool} (. for root, Enter finishes): ", ("Finish", "Enter")):
                    if folder.startswith("-"):
                        q.fail("use a relative directory starting with ./")
                    args.extend(["--format", tool, folder])
        for choice in select("Learn folder checks after two verified fixes", ["Python syntax", "Duplicate JSON keys"]):
            args.append("--learn-python" if choice == 1 else "--learn-json")
    screen.frame("Approve project checks", 40)
    result = q.main(args)
    timing = "Manual for staged files" if result["manual"] else "Before commit"
    if result["manual"] and commit:
        timing += " (existing Git integration kept, commit setup skipped)"
    if dev:
        timing += ", development approved"
    return (f"{timing}. Project commands approved {len(result['checks'])}. "
            f"Repairs {'on' if result['fix'] or result['formatters'] else 'off'}, "
            f"learning {', '.join(result['learn']) or 'off'}")


def hook_targets(clients):
    home = Path.home()
    known = {"claude": ("Claude Code", Path(os.getenv("CLAUDE_CONFIG_DIR") or home / ".claude") / "settings.json"),
             "codex": ("Codex CLI", Path(os.getenv("CODEX_HOME") or home / ".codex") / "hooks.json")}
    return [(client, *known[client]) for client in clients if client in known]


def short(path, room=60):
    return Screen.shorten(str(path), room)


def package(action):
    command = action[2][-1]
    return command[command.index("--id") + 1] if "--id" in command else command[-1]


def scope(action):
    if action[1]:
        return "private, for fuselier only"
    command = action[2][-1]
    sudo = Path(command[0]).stem == "sudo"
    return f"system, with {Path(command[sudo]).stem}" + (" and sudo" if sudo else "")


def kept_options(old, state, checks):
    options, lost = [], []
    if old.get("learn") and q.load_learning(state / "learning.json")[0]:
        lost.append("its learning history")
    options.extend({".py": "--learn-python", ".json": "--learn-json"}[suffix] for suffix in old.get("learn") or [])
    if old.get("fix"):
        options.append("--fix-python=" + old["fix"])
    for directory, entries in (old.get("formatters") or {}).items():
        for tool, binary, digest in entries.values():
            try:
                current = Path(q.executable(tool)).resolve()
            except SystemExit:
                current = None
            if current and str(current) == binary and q.digest(current.read_bytes()) == digest:
                options.extend(["--format", tool, directory])
            else:
                lost.append(f"the {tool} repair")
    for folder, kind, argv in old["checks"]:
        if not any([folder, kind, argv[1:]] == [f, k, a[1:]] for f, k, a in checks):
            lost.append(f"the check {shlex.join(argv)}")
    return options, lost


def default_plan(level, folder, clients):
    if level not in q.LEVELS:
        q.fail("choose Guided, Balanced or Strict.")
    home = Path.home() / ".fuselier"
    saved = [q.preference(home), q.preference(Path.home() / ".qcode")]
    current = q.level(None, live=False)[0]
    save = current != level
    rows = [("Level", f"{level}, saved in {short(home / 'level')}" if save else level)]
    setup = dict(save=save, tools=[], hooks=[], commit=False, dev=False, state=None, checks=[], bins={}, files={},
                 launcher=None, previous=None, options=[], missing=[], partial=[], kept=False, automatic=False,
                 effective=None, approval=None, formatters={})
    notes, trust, bound = [], None, [saved, clients]
    if save:
        effect = ("Their existing hooks become active again." if current == "Guided" else
                  "Their existing hooks stop checking automatically." if level == "Guided" else
                  f"Their existing hooks switch to {level} at once.")
        notes.append(f"{level} applies to every project that follows the global level. {effect}")
    if folder:
        common, state = project(folder)
        root = Path.cwd()
        files = q.index()
        if not files:
            q.fail("no staged or committed files. Stage project manifests and retry.")
        own = q.preference(state)
        effective = own if own in q.LEVELS else level
        automatic = effective != "Guided"
        missing = []
        with contextlib.redirect_stdout(io.StringIO()):
            tools = [action for action in scan(state, files, missing) if not action[0].startswith("Optional")]
            checks, bins = q.review(files, state, quiet=True,
                                    planned=[(dest, binary) for _, dest, _, _, binary in tools if dest])
        partial = [item for item in missing if isinstance(item, tuple)]
        missing = [item for item in missing if not isinstance(item, tuple)]
        if missing or partial:
            missing = [*(action[3] for action in tools if not action[1]), *missing]
        brand = state.parent.name[1:]
        hook, manual = common / "hooks/pre-commit", common / f"{brand}-pre-commit"
        target, old, old_data, *_ = q.verified_install(state / "checks.py", state / "approved.json",
                                                       state / f"{brand}.ts", hook, manual)
        custom = subprocess.run([q.executable("git"), "config", "--get", "core.hooksPath"], capture_output=True).returncode != 1
        commit = not custom and (target == hook or automatic and not (hook.exists() or hook.is_symlink()))
        dev = automatic or bool(old and old.get("dev"))
        hooks = hook_targets(clients) if automatic else []
        launcher = hook if commit else manual
        options, lost = kept_options(old, state, checks) if old else ([], [])
        bound += [str(root), q.digest(old_data) if old_data else None, str(target)]
        rows.append(("Project", short(root)))
        if missing or partial:
            if missing:
                rows.append(("Missing", ", ".join(dict.fromkeys(missing)) + " (needed by this project's checks)"))
            rows.extend(("Partial", f"{name} install that stopped halfway, at {short(dest)}") for name, dest in partial)
            notes.append("Project setup waits until " + " and ".join(
                [*(["these are installed"] if missing else []), *(["each partial install is moved aside"] if partial else [])])
                + ". Nothing is installed or approved for this project.")
            setup.update(missing=list(dict.fromkeys(missing)), partial=partial)
        elif lost:
            notes.append(f"Keeps the existing approval for this project. Replacing it would drop {', '.join(lost)}. "
                         "To change it, rerun the installer and choose Customize.")
            setup["kept"] = True
        else:
            rows.extend(("Install", f"{package(action)} ({scope(action)})") for action in tools)
            rows.extend(("Checks", f"{shlex.join(argv)} in {'./' if path == '.' else path + '/'}")
                        for path, _, argv in checks)
            if not checks:
                rows.append(("Checks", "none detected"))
            rows.append(("Writes", f"{short(state)} ({'runner, approval, Pi hook' if dev else 'runner and approval'})"))
            rows.append(("Writes", (launcher.relative_to(root).as_posix() if launcher.is_relative_to(root)
                                    else short(launcher, len(str(launcher))))
                         + (" (commit hook)" if commit else " (on-demand launcher)")))
            statuses = [hook_status(client, path, state) for client, _, path in hooks]
            rows.extend(("Writes", f"{short(path, len(str(path)))} ({'updated ' if status == 'update' else ''}{name} "
                                   "completion hook)") for (_, name, path), status in zip(hooks, statuses))
            if not checks:
                notes.append("Add a check later: rerun the installer and choose Customize.")
            if old:
                notes.append("Updates the existing approval for this clone"
                             + (" and keeps its repairs and learning." if options else "."))
            if target and target != launcher:
                notes.append(f"Removes {short(target)}. Remove any calls to it from your own hooks.")
            if own in q.LEVELS and own != level:
                notes.append(f"This project keeps its own level, {own}. Change it under Customize.")
            if automatic and not commit:
                notes.append("Existing Git hook kept. Commits are not checked automatically.")
            systems = [action[2][-1] for action in tools if not action[1]]
            if any(Path(command[0]).stem == "sudo" for command in systems):
                notes.append("The package manager may ask for an administrator password.")
            elif WINDOWS and systems:
                notes.append("WinGet may ask for permission to install.")
            if automatic:
                trust = ("fuselier will run this project's checks automatically" if checks else
                         "Checks you add to this project later will run automatically")
                trust += (" with your permissions, in this clone and all its linked worktrees. "
                          "Continue only for a project you trust.")
            else:
                notes.append("Checks run only when you or your agent call them.")
            setup.update(state=state, tools=tools, hooks=list(zip(hooks, statuses)), commit=commit, dev=dev, checks=checks, bins=bins,
                         files=files, launcher=launcher, previous=target if target and target != launcher else None,
                         options=options, automatic=automatic, effective=effective,
                         approval=q.digest(old_data) if old_data else None, formatters=(old.get("formatters") or {}) if old else {})
    for text in [*(text for row in rows for text in row), *notes, trust or ""]:
        if re.search(r"[\x00-\x1f\x7f-\x9f]", text):
            q.fail(f"rename what {text!r} refers to. fuselier does not accept line breaks, tabs or other control "
                   "characters in names.")
    bound.append({key: value for key, value in setup.items() if key != "files"})
    bound.append({str(path): list(entry) for path, entry in setup["files"].items()})
    setup["digest"] = q.digest(json.dumps([level, rows, notes, trust, bound], sort_keys=True, default=str).encode())
    return rows, notes, trust, setup


def show_plan(level, folder, clients):
    rows, notes, trust, setup = default_plan(level, folder, clients)
    for label, text in rows:
        print(f"row\t{label}\t{text}")
    for note in notes:
        print(f"note\t{note}")
    if trust:
        print(f"trust\t{trust}")
    print(f"digest\t{setup['digest']}")


def apply_plan(level, folder, clients, digest):
    with contextlib.redirect_stdout(io.StringIO()):
        _, _, _, setup = default_plan(level, folder, clients)
    if setup["digest"] != digest:
        q.fail("the project changed after the summary. Nothing written. Rerun the installer.")
    if setup["save"]:
        home = Path.home() / ".fuselier"
        q.save_level(home, level, q.preference(home))
        print(f"row\tLevel\t{level} saved", flush=True)
        print(f"done\tLevel {level} for all projects.", flush=True)
    if setup["missing"]:
        print(f"todo\tmissing\t{', '.join(setup['missing'])}", flush=True)
    for name, dest in setup["partial"]:
        print(f"todo\tpartial\t{name}\t{dest}\t{aside(dest)}", flush=True)
    if setup["kept"]:
        print("todo\tkept", flush=True)
    if not setup["state"]:
        return
    failed, blocked = [], []
    for action in setup["tools"]:
        _, dest, commands, name, _ = action
        print(f"row\tInstall\t{name}...", flush=True)
        try:
            install(action, quiet=True)
        except (OSError, SystemExit, subprocess.SubprocessError):
            failed.append(name)
            if dest and (dest.exists() or dest.is_symlink()):
                print(f"todo\tpartial\t{package(action)}\t{dest}\t{aside(dest)}", flush=True)
                continue
            blocked.append(package(action) if dest else name)
            if not dest:
                print(f"todo\ttool\t{name}\t{' && '.join(map(shell_join, commands))}", flush=True)
    if blocked:
        print(f"todo\tblocked\t{', '.join(blocked)}", flush=True)
    if failed:
        return
    expected = dict(files=setup["files"], checks=setup["checks"], bins=setup["bins"], target=setup["launcher"],
                    previous=setup["previous"], reset=False, dev_stops=False, approval=setup["approval"],
                    formatters=setup["formatters"])

    def confirm(_, details):
        if any(details[key] != value for key, value in expected.items()):
            q.fail("the project changed during setup. No approval was written. Rerun the installer.")
        if (now := q.level(setup["state"], live=False)[0]) != setup["effective"]:
            q.fail(f"the project level changed during setup, from {setup['effective']} to {now}. No approval was "
                   "written. Rerun the installer to review it again.")
        return True

    with contextlib.redirect_stdout(io.StringIO()):
        result = q.main(["enable" if setup["commit"] else "manual", *(["--dev"] if setup["dev"] else []),
                         *setup["options"]], confirm=confirm)
    timing = ("on demand" if not setup["automatic"] else "on commit and while you work" if not result["manual"]
              else "while you work" if result["dev"] else "on demand")
    print(f"row\tChecks\t{len(result['checks'])} approved, {timing}", flush=True)
    hooked = []
    for (client, name, path), status in setup["hooks"]:
        try:
            outcome = completion(client, path, setup["state"], False, confirmed=True, expect=status)
        except SystemExit as error:
            outcome = f"Skipped. {str(error).removeprefix('fuselier: ')}"
        print(f"row\tHook\t{name}: {outcome}", flush=True)
        if outcome.startswith(("Added", "Updated", "Already present")):
            hooked.append(name)
        else:
            print(f"todo\tclient\t{name}\t{outcome.removeprefix('Skipped. ')}", flush=True)
    count = len(result["checks"])
    print(f"done\tProject {short(Path.cwd())}: "
          + (f"{count} check{'' if count == 1 else 's'}, {timing}" if count else "no checks yet")
          + (f". Completion hook for {' and '.join(hooked)}." if hooked else "."), flush=True)
    if not result["checks"]:
        print("todo\tchecks", flush=True)
    if setup["dev"] and result["manual"]:
        brand = setup["state"].parent.name[1:]
        launcher = Path(os.fsdecode(q.git("rev-parse", "--git-common-dir").rstrip(b"\n"))).resolve()
        print(f"todo\thook\t{(launcher / f'{brand}-pre-commit').as_posix()}", flush=True)


def aside(dest):
    return next(str(path) for n in range(1, 1000)
                if not (path := dest.with_name(f"{dest.name}.failed-{n}")).exists() and not path.is_symlink())


def shell_join(argv):
    if os.name != "nt":
        return shlex.join(argv)
    return "& " + " ".join(a if re.fullmatch(r"[\w./:\\=@+-]+", a) else
                           "'" + re.sub("(['\u2018\u2019\u201a\u201b])", r"\1\1", a) + "'" for a in argv)


def onboarding():
    results = []
    errors = (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError, subprocess.SubprocessError, SystemExit)

    def step(label, action, *args):
        try:
            result = action(*args)
        except errors as error:
            result = f"Skipped or failed. {error}"
            screen.line(f"{label} {result}")
        results.append(f"{label} - {result}")

    def controls():
        clients = list(q.command_paths())
        selection = select("Choose clients for session controls", [*clients, "Remove selected controls instead of installing"])
        remove = len(clients) + 1 in selection
        names = [clients[i - 1] for i in selection if i <= len(clients)]
        if names:
            screen.frame("Session controls", 12)
        if not names or not q.commands(remove, names):
            return "Skipped"
        if remove:
            return "Removed or already absent for " + ", ".join(names)
        return "Ready for " + ", ".join(names) + ". Choose Launch a session to use them."

    def hooks(common, state):
        notes = ["User hooks can start in any project.",
                 "This runner checks only the approved clone and linked worktrees."]
        if not options("Completion hooks", ["Add for approved development checks", "Remove unchanged wizard entries"],
                       notes):
            print("1 Add for approved development checks")
            print("2 Remove unchanged wizard entries")
        action = screen.ask("Choose one (Enter skips): ", ("Choose", "1-2"), ("Skip", "Enter"))
        if action not in ("1", "2"):
            results.append("Completion hooks - Skipped")
            return
        remove = action == "2"
        if not remove:
            brand = state.parent.name[1:]
            _, approval, *_ = q.verified_install(state / "checks.py", state / "approved.json", state / f"{brand}.ts",
                                                 common / "hooks/pre-commit", common / f"{brand}-pre-commit")
            if (not approval or not approval.get("dev") or approval["runner"] != q.digest(Path(q.__file__).read_bytes())
                    or approval["python"] != Path(sys.executable).as_posix()):
                results.append("Completion hooks - Skipped. Approve development checks with this installer first.")
                return
        clients = {name: (client, path) for client, name, path in hook_targets(["claude", "codex"])}
        labels = list(clients)
        selected = select("Completion hooks", labels)
        if not selected:
            results.append("Completion hooks - Skipped")
        for i in selected:
            label = labels[i - 1]
            client, path = clients[label]
            step(f"{label} hook at {path}", completion, client, path, state, remove)

    def remove_checks(common, state):
        if not (state / "approved.json").exists():
            return "Skipped. No approved checks for this project"

        def runs_runner(path):
            data = json.loads(path.read_bytes().decode("utf-8-sig"))
            hooks = data.get("hooks", {}) if isinstance(data, dict) else {}
            return any(state.name in str(item.get(key, "")).lower()
                       for groups in (hooks.values() if isinstance(hooks, dict) else ()) if isinstance(groups, list)
                       for group in groups if isinstance(group, dict) and isinstance(group.get("hooks"), list)
                       for item in group["hooks"] if isinstance(item, dict) for key in ("command", "commandWindows"))

        def still_used():
            receipts = sorted(state.glob("*.hook"))
            for _, name, path in hook_targets(["claude", "codex"]):
                try:
                    used = path.is_file() and runs_runner(path)
                except (OSError, ValueError) as error:
                    return f"Could not read {path} to check for this project's runner. {error} Review it first"
                if used and receipts:
                    return (f"{name} settings in {path} still run this project's runner. Remove the completion hooks first: "
                            "Completion hooks, Remove unchanged wizard entries")
                if used:
                    return f"{name} settings in {path} still run this project's runner. Remove that entry yourself first"
            if receipts:
                return ("No settings entry runs this project's runner, but completion hook receipts remain: "
                        + ", ".join(map(str, receipts)) + ". If you removed those entries yourself, delete these receipts, then retry")

        if reason := still_used():
            return f"Skipped. {reason}"
        brand = state.parent.name[1:]
        target, old, *_, old_extension = q.verified_install(state / "checks.py", state / "approved.json", state / f"{brand}.ts",
                                                             common / "hooks/pre-commit", common / f"{brand}-pre-commit")
        rows = q.removals(state, target, old, old_extension)
        screen.frame("Remove project checks", len(rows) + 6)
        print("Removes these files for this project:")
        for label, path in rows:
            print(f"  {label}  {path}")
        print()
        q.note("Remove your own calls to the on-demand launcher first." if old["manual"]
               else "Hooks of your own are not touched.")
        print()
        if screen.ask("Type yes to remove: ", ("Remove", "yes Enter"), ("Cancel", "Enter")) != "yes":
            return "Skipped"
        if reason := still_used():
            return f"Skipped. {reason}"
        q.main(["disable"])
        return "Removed"

    def preference(state=None):
        screen.frame("Level for this project" if state else "Global level", 14)
        q.choose_level(state)
        mode, source = q.level(state, live=False)
        return f"{mode} ({source})"

    try:
        actions = select("Optional setup", ["Session controls", "Global level (Balanced by default)",
                                            "Project setup", "Launch a session"])
        if 1 in actions:
            step("Session controls", controls)
        if 2 in actions:
            step("Global level", preference)
        launch = 4 in actions
        if 3 not in actions and not launch:
            return
        screen.frame("Project", 4)
        print("Use a trusted Git clone, all linked worktrees and a trusted PATH.")
        if 3 in actions:
            q.note("Stage manifests and check settings first.")
        print()
        folder = screen.ask("Full path to the Git project root (Enter skips): ", ("Skip", "Enter")).strip('"')
        if not folder:
            results.append("Project and session - Skipped")
            return
        if not Path(folder).is_absolute():
            q.fail("choose an absolute Git project root.")
        common, state = project(folder)
        if 3 not in actions:
            results.append(f"Project {folder} - {q.status(state)}")
            return launch
        choices = select("Project setup", ["Missing tools", "Project level", "Choose checks and timing", "Completion hooks",
                                           "Remove project checks"], notes=[q.status(state)])
        if 1 in choices:
            step("Tools", setup_tools, state, True)
        if 2 in choices:
            step("Project level", preference, state)
        if 3 in choices:
            step("Checks", configure_checks)
        mode, source = q.level(state, live=False)
        results.append(f"Project {folder} - {mode} ({source})" + (". Automatic checks paused" if mode == "Guided" else ""))
        if 4 in choices:
            hooks(common, state)
        if 5 in choices:
            step("Project checks", remove_checks, common, state)
        return launch
    except EOFError:
        results.append("Input ended. Remaining steps skipped.")
    except errors as error:
        results.append(f"Project setup failed. {error}")
    finally:
        if screen.frame("Optional setup summary", 2 * len(results) + 9):
            screen.note("Unselected steps skipped. No project checks run.")
            screen.blank()
            for result in results:
                label, _, outcome = result.partition(" - ")
                if outcome and len(label) + 2 + len(outcome) > screen.width:
                    screen.line(label, "\033[1m")
                    screen.line(f"  {outcome}")
                else:
                    screen.line(f"\033[1m{label}\033[0m" + (f"  {outcome}" if outcome else ""))
        else:
            print("\nOptional setup summary. Unselected steps skipped. No project checks run.")
            print(*results, sep="\n")


if __name__ == "__main__":
    q.utf8_stdio()
    try:
        if os.getenv("FUSELIER_RUNNING") or os.getenv("QCODE_RUNNING"):
            q.fail("run the project tool wizard from the installer outside a check.")
        if len(sys.argv) in (5, 6) and sys.argv[1] in ("plan", "apply"):
            mode, level, folder, names = sys.argv[1:5]
            folder = "" if folder == "-" else folder
            clients = [name for name in names.split(",") if name and name != "-"]
            if mode == "plan" and len(sys.argv) == 5:
                show_plan(level, folder, clients)
            elif mode == "apply" and len(sys.argv) == 6:
                apply_plan(level, folder, clients, "" if sys.argv[5] == "-" else sys.argv[5])
            else:
                q.fail("use plan LEVEL PROJECT CLIENTS or apply LEVEL PROJECT CLIENTS DIGEST.")
        elif len(sys.argv) > 2:
            q.fail("run the project tool wizard from the installer outside a check.")
        elif len(sys.argv) == 1:
            screen.start()
            if onboarding():
                screen.frame("Launch a session", 8)
                q.start(None, False)
        else:
            _, state = project(sys.argv[1])
            setup_tools(state)
    except EOFError:
        print("Input ended. Remaining steps skipped.")
    except KeyboardInterrupt:
        sys.exit("Interrupted. Inspect any partial installs above.")
    except (OSError, ValueError, TypeError, KeyError, AttributeError, subprocess.SubprocessError) as error:
        q.fail(f"{error}. Check Git, staged manifests and permissions.")
    finally:
        screen.stop()
