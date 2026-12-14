"""The docs site: llms.txt is served from it too, every page gets a title, and the Pages build never runs Liquid over
a page holding GitHub Actions expressions."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_docs_site_serves_the_same_llms_txt():
    assert (ROOT / "docs/llms.txt").read_text() == (ROOT / "llms.txt").read_text()


def test_pages_excludes_liquid_breaking_markdown():
    config = (ROOT / "docs/_config.yml").read_text()
    excluded = set(re.findall(r"^  - \"?([^\"\n]+)\"?$", config.split("\nexclude:\n", 1)[1], re.M))
    for md in (ROOT / "docs").rglob("*.md"):
        rel = md.relative_to(ROOT / "docs").as_posix()
        if rel.split("/")[0] in excluded or rel in excluded:
            continue
        assert not re.search(r"\{\{|\{%", md.read_text()), f"docs/{rel} has Liquid syntax: exclude it in docs/_config.yml"


def test_site_pages_do_not_link_to_excluded_pages_relatively():
    for md in [ROOT / "docs/index.md", ROOT / "docs/FAQ.md", *(ROOT / "docs/recipes").glob("*.md")]:
        assert not re.search(r"\]\((?:\.\./)?(?:MIGRATING|CHECK)\.md", md.read_text()), md.name


def test_site_pages_open_with_their_title():
    # jekyll-titles-from-headings only uses an H1 on the first line; anything before it leaves the page untitled.
    for md in [ROOT / "docs/index.md", ROOT / "docs/FAQ.md", *(ROOT / "docs/recipes").glob("*.md")]:
        assert md.read_text().startswith("# "), md.name
