import re
from pathlib import Path

STATIC = Path(__file__).parents[1] / "app" / "static"


def test_shell_and_transitive_imports_are_precached():
    shell = (STATIC / "index.html").read_text()
    worker = (STATIC / "sw.js").read_text()
    cached = set(re.findall(r'"(/static/[^"]+)"', worker.split("];", 1)[0]))
    pending = re.findall(r'(?:src|href)="(/static/[^"]+)"', shell)
    seen = set()
    while pending:
        url = pending.pop()
        if url in seen:
            continue
        seen.add(url)
        asset = STATIC / url.removeprefix("/static/").split("?")[0]
        assert asset.is_file(), url
        if asset.suffix == ".js":
            imports = re.findall(r"""(?:from|import)\s+["']\./([^"']+)["']""", asset.read_text())
            pending.extend("/static/" + name for name in imports)
    assert seen == cached


def test_release_versions_match():
    from app.main import app

    version = app.version
    shell = (STATIC / "index.html").read_text()
    worker = (STATIC / "sw.js").read_text()
    assert f'name="plants-version" content="{version}"' in shell
    assert f'CACHE_PREFIX + "v{version}"' in worker
    assert all(url.endswith(f"?v={version}") for url in re.findall(r'"(/static/[^"]+)"', worker))
    assert (STATIC.parents[1] / "CHANGELOG.md").read_text().startswith(f"# Changelog\n\n## {version} (")
