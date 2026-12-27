#!/usr/bin/env python3
"""Env Drift Guard: fail a PR when code reads an env var nobody documented.

Coding agents love inventing configuration: a new process.env.FOO here, an
os.environ["BAR"] there, and nothing in .env.example, so the deploy breaks
or silently runs with a default. This check cross-references every env var
read in tracked source files against the documented set (.env.example /
.env.sample / .env.template and friends) and reports drift with file:line.

Rules:
  ERROR  var is read in code but not documented in any example env file
         (only when at least one example env file exists; otherwise the
         check passes with a hint, so it is safe to drop into any repo)
  ERROR  example env file contains a real-looking secret value
  WARN   var is documented but never read in code (stale documentation)

Allowlist: put `# env-drift: allow VAR_NAME` anywhere in a tracked file, or
list names in .chainguard/env-drift-allow.txt (one per line).

Exit 0 = pass, 1 = drift found. No network, stdlib only.
"""
import os
import re
import subprocess
import sys

EXAMPLE_NAMES = {".env.example", ".env.sample", ".env.template",
                 ".env.dist", "env.example", ".env.defaults"}
SKIP_DIRS = {".git", "node_modules", "vendor", "dist", "build", ".venv",
             "__pycache__", ".chainguard", "tests", "test", "fixtures",
             "examples"}
SOURCE_EXTS = {".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".go",
               ".rb", ".php", ".java", ".kt", ".rs", ".sh", ".bash", ".yml",
               ".yaml", ".toml", ".tf"}
# Well-known vars provided by CI / the OS; never require documentation.
BUILTIN = {
    "PATH", "HOME", "USER", "SHELL", "PWD", "CI", "GITHUB_TOKEN",
    "GITHUB_SHA", "GITHUB_REF", "GITHUB_REPOSITORY", "RUNNER_OS",
    "NODE_ENV", "PYTHONPATH", "LANG", "TZ", "HOSTNAME", "PORT",
}
PATTERNS = [
    re.compile(r"process\.env\.([A-Z][A-Z0-9_]*)"),
    re.compile(r"process\.env\[\s*['\"]([A-Z][A-Z0-9_]*)['\"]\s*\]"),
    re.compile(r"import\.meta\.env\.([A-Z][A-Z0-9_]*)"),
    re.compile(r"os\.environ(?:\.get)?[\[(]\s*['\"]([A-Z][A-Z0-9_]*)['\"]"),
    re.compile(r"os\.getenv\(\s*['\"]([A-Z][A-Z0-9_]*)['\"]"),
    re.compile(r"os\.Getenv\(\s*\"([A-Z][A-Z0-9_]*)\""),
    re.compile(r"ENV\[\s*['\"]([A-Z][A-Z0-9_]*)['\"]\s*\]"),
    re.compile(r"System\.getenv\(\s*\"([A-Z][A-Z0-9_]*)\""),
    re.compile(r"std::env::var\(\s*\"([A-Z][A-Z0-9_]*)\""),
    re.compile(r"\$_ENV\[\s*['\"]([A-Z][A-Z0-9_]*)['\"]\s*\]"),
    re.compile(r"\$\{([A-Z][A-Z0-9_]*)(?::[-?][^}]*)?\}"),
]
SECRET_VALUE = re.compile(
    r"(sk-[A-Za-z0-9]{16,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|"
    r"xox[baprs]-[A-Za-z0-9-]{10,}|-----BEGIN [A-Z ]*PRIVATE KEY-----)")
PLACEHOLDER = re.compile(
    r"^(|changeme|change-me|your[-_].*|xxx+|<.*>|\$\{.*\}|example.*|"
    r"placeholder.*|todo.*|dummy.*|test.*|localhost.*|https?://localhost.*)$",
    re.IGNORECASE)


def tracked_files(root):
    try:
        out = subprocess.run(["git", "ls-files"], cwd=root,
                             capture_output=True, text=True, timeout=30)
        if out.returncode == 0 and out.stdout.strip():
            return out.stdout.splitlines()
    except Exception:
        pass
    found = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            found.append(os.path.relpath(os.path.join(dirpath, name), root))
    return found


def read_lines(root, rel):
    try:
        with open(os.path.join(root, rel), encoding="utf-8",
                  errors="ignore") as fh:
            return fh.read().splitlines()
    except OSError:
        return []


def main(root="."):
    files = tracked_files(root)
    documented = {}   # var -> (file, line)
    secret_hits = []  # (file, line, var)
    allow = set()
    for rel in files:
        if os.path.basename(rel) in EXAMPLE_NAMES:
            for i, line in enumerate(read_lines(root, rel), 1):
                m = re.match(r"\s*(?:export\s+)?([A-Z][A-Z0-9_]*)\s*=(.*)",
                             line)
                if m:
                    var, value = m.group(1), m.group(2).strip().strip("'\"")
                    documented.setdefault(var, (rel, i))
                    if value and not PLACEHOLDER.match(value) and \
                            SECRET_VALUE.search(value):
                        secret_hits.append((rel, i, var))
        if rel.endswith("env-drift-allow.txt"):
            for line in read_lines(root, rel):
                name = line.strip()
                if name and not name.startswith("#"):
                    allow.add(name)

    used = {}  # var -> [(file, line)]
    for rel in files:
        if os.path.splitext(rel)[1] not in SOURCE_EXTS:
            continue
        if any(part in SKIP_DIRS for part in rel.split("/")):
            continue
        for i, line in enumerate(read_lines(root, rel), 1):
            m = re.search(r"env-drift:\s*allow\s+([A-Z][A-Z0-9_]*)", line)
            if m:
                allow.add(m.group(1))
            for pat in PATTERNS:
                for var in pat.findall(line):
                    used.setdefault(var, []).append((rel, i))

    errors, warnings = [], []
    for rel, i, var in secret_hits:
        errors.append((rel, i, f"{var} in an example env file looks like a "
                               f"real secret. Replace it with a placeholder "
                               f"and rotate the leaked value."))
    if documented:
        for var in sorted(used):
            if var in documented or var in BUILTIN or var in allow:
                continue
            for rel, i in used[var][:5]:
                errors.append((rel, i, f"{var} is read here but is not "
                                       f"documented in any example env "
                                       f"file. Add it to .env.example with "
                                       f"a placeholder value, or allowlist "
                                       f"it with '# env-drift: allow {var}'."))
        for var in sorted(documented):
            if var not in used and var not in allow:
                rel, i = documented[var]
                warnings.append((rel, i, f"{var} is documented but never "
                                         f"read in code. Remove it or wire "
                                         f"it up."))
    elif used:
        print("Env Drift Guard: no example env file found "
              "(.env.example / .env.sample / .env.template), so there is "
              "nothing to cross-check. Add one to turn this check on.")
        print(f"Vars read in code: {', '.join(sorted(used))}")

    for rel, i, msg in errors[:50]:
        print(f"::error file={rel},line={i},title=Env drift::{msg}")
    for rel, i, msg in warnings[:50]:
        print(f"::warning file={rel},line={i},title=Env drift::{msg}")
    print("::sandbox-summary::")
    if errors:
        print(f"Env Drift Guard FAILED: {len(errors)} error(s), "
              f"{len(warnings)} warning(s).")
        for rel, i, msg in errors:
            print(f"- {rel}:{i} {msg}")
    else:
        print(f"Env Drift Guard passed: {len(used)} var(s) read, "
              f"{len(documented)} documented, {len(warnings)} warning(s).")
    print("::end-sandbox-summary::")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "."))
