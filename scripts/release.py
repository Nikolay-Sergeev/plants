"""Prepare one versioned Conventional Commit or check a range of published commits."""

import argparse
import re
import subprocess
from datetime import date
from pathlib import Path

MAIN = Path("app/main.py")
STATIC = Path("app/static")
CHANGELOG = Path("CHANGELOG.md")
VERSION = re.compile(r'version="(\d+\.\d+\.\d+)"')


def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()


def next_version(previous, message):
    match = re.match(r"([a-z]+)(?:\([^)]+\))?(!)?: \S", message)
    if not match:
        raise ValueError("Use a Conventional Commit subject")
    major, minor, patch = map(int, previous.split("."))
    if match[2] or re.search(r"^BREAKING[ -]CHANGE: ", message, re.M):
        return f"{major + 1}.0.0"
    if match[1] == "feat":
        return f"{major}.{minor + 1}.0"
    return f"{major}.{minor}.{patch + 1}"


def version_at(ref):
    return VERSION.search(git("show", f"{ref}:{MAIN}"))[1]


def stamp_assets(version):
    shell = STATIC / "index.html"
    worker = STATIC / "sw.js"
    for path in [shell, *STATIC.glob("*.js")]:
        source = path.read_text()
        updated = re.sub(r"""((?:/static/|\./)[\w./-]+\.(?:js|css|json|svg|png))(?:\?v=[\w.-]+)?(?=["'])""",
                         rf"\g<1>?v={version}", source)
        updated = re.sub(r'(name="plants-version" content=")[^"]+', rf'\g<1>{version}', updated)
        if updated != source:
            path.write_text(updated)
    pending = re.findall(r'(?:src|href)="(/static/[^"]+)"', shell.read_text())
    seen = set()
    while pending:
        url = pending.pop()
        if url in seen:
            continue
        seen.add(url)
        asset = STATIC / url.removeprefix("/static/").split("?")[0]
        if asset.suffix == ".js":
            imports = re.findall(r"""(?:from|import)\s+["']\./([^"']+)["']""", asset.read_text())
            pending.extend("/static/" + name for name in imports)
    assets = "".join(f'  "{url}",\n' for url in sorted(seen))
    source = re.sub(r'CACHE_PREFIX \+ "[^"]+"', f'CACHE_PREFIX + "v{version}"', worker.read_text())
    worker.write_text(re.sub(r"const ASSETS = \[.*?\];", f"const ASSETS = [\n{assets}];", source, flags=re.S))


def prepare(message):
    version = next_version(version_at("HEAD"), message)
    MAIN.write_text(VERSION.sub(f'version="{version}"', MAIN.read_text(), count=1))
    stamp_assets(version)
    log = CHANGELOG.read_text()
    if not log.startswith(f"# Changelog\n\n## {version} ("):
        heading = f"## {version} ({date.today().isoformat()})"
        CHANGELOG.write_text(log.replace("# Changelog\n", f"# Changelog\n\n{heading}\n\n- {message.splitlines()[0]}\n", 1))
    print(version)


def check(ref):
    message = git("show", "-s", "--format=%B", ref)
    expected = next_version(version_at(ref + "^"), message)
    log = git("show", f"{ref}:{CHANGELOG}")
    heading = re.search(r"^## (\S+) \((\d{4}-\d{2}-\d{2})\)$", log, re.M)
    if version_at(ref) != expected or not heading or heading[1] != expected or "## Unreleased" in log:
        raise ValueError(f"{ref} requires version {expected} and matching dated release notes")
    date.fromisoformat(heading[2])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--prepare", metavar="MESSAGE")
    mode.add_argument("--check", metavar="BASE")
    args = parser.parse_args()
    if args.prepare:
        prepare(args.prepare)
    else:
        for commit in git("rev-list", "--first-parent", f"{args.check}..HEAD").splitlines():
            check(commit)
