"""scripts/distribute.sh with stand-ins for glab, openssl, dig, curl and mcp-publisher, and a local stand-in for
gitlab.com that refuses force pushes, as GitLab does."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

import benchsane

pytestmark = pytest.mark.skipif(not shutil.which("bash") or not shutil.which("git"), reason="needs bash and git")

ROOT = Path(__file__).resolve().parent.parent

# As glab does: it creates under your account only when the namespace matches your username exactly, else looks for a group.
# "$STATE/project" stands for the project on gitlab.com and holds its description.
GLAB = """#!/bin/sh
echo "$*" >> "$STATE/calls"
case "$1 $2" in
  "repo create")
    [ "$3" = RyanJHamby/benchsane ] || { echo "could not find group or namespace" >&2; exit 1; }
    while [ $# -gt 0 ]; do [ "$1" = --description ] && printf %s "$2" > "$STATE/project"; shift; done ;;
  "api graphql") ;;
  "api -X") for a; do case "$a" in description=*) printf %s "${a#description=}" > "$STATE/project" ;; esac; done ;;
  "api projects/"*) [ -f "$STATE/project" ] || exit 1; printf '{"id":1,"description":"%s"}' "$(cat "$STATE/project")" ;;
esac
"""


def git(*a):
    return subprocess.run(["git", *a], check=True, capture_output=True, text=True).stdout.strip()


def tool(path, text):
    path.parent.mkdir(exist_ok=True)
    path.write_text(text)
    path.chmod(0o755)


class Setup:
    def __init__(self, tmp_path):
        self.remote = tmp_path / "gl" / "RyanJHamby" / "benchsane.git"
        self.remote.parent.mkdir(parents=True)
        git("init", "-q", "--bare", "-b", "main", str(self.remote))
        git("-C", str(self.remote), "config", "receive.denyNonFastForwards", "true")
        self.src = tmp_path / "src"
        for rel in ("scripts/distribute.sh", "src/benchsane/__init__.py", "server.json", "docs/CI.md", "LICENSE",
                    "ci/gitlab/README.md", "ci/gitlab/templates/benchsane.yml", "ci/gitlab/release.gitlab-ci.yml"):
            (self.src / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / rel, self.src / rel)
        self.bin, self.state = tmp_path / "bin", tmp_path / "state"
        self.state.mkdir()
        self.project = self.state / "project"
        tool(self.bin / "glab", GLAB)
        self.config = tmp_path / "gitconfig"
        self.config.write_text(f'[user]\n name = t\n email = t@example.invalid\n'
                               f'[url "file://{tmp_path}/gl/"]\n insteadOf = https://gitlab.com/\n')
        self.env = dict(os.environ, PATH=f"{self.bin}{os.pathsep}{os.environ['PATH']}", STATE=str(self.state),
                        GIT_CONFIG_GLOBAL=str(self.config), GIT_EDITOR="true", BENCHSANE_KEY_DIR=str(tmp_path / "keys"))
        self.env.pop("GITLAB_NAMESPACE", None)

    def run(self, step):
        return subprocess.run(["bash", "scripts/distribute.sh", step], cwd=self.src, env=self.env,
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False)

    def ok(self, step):
        p = self.run(step)
        assert p.returncode == 0, p.stdout + p.stderr
        return p.stdout

    def sign_tags_with(self, script):
        tool(self.bin / "fake-gpg", script)
        with self.config.open("a") as f:
            f.write(f"[tag]\n gpgSign = true\n[gpg]\n program = {self.bin}/fake-gpg\n")

    def tags(self):
        return git("-C", str(self.remote), "tag").split()


@pytest.fixture
def setup(tmp_path):
    return Setup(tmp_path)


def test_gitlab_step_adds_to_the_published_history(setup):
    def distribute():
        setup.ok("gitlab")
        return git("-C", str(setup.remote), "rev-list", "main").split()

    first = distribute()
    assert len(first) == 1
    assert distribute() == first  # same version again: nothing new to publish
    init, v = setup.src / "src/benchsane/__init__.py", benchsane.__version__
    init.write_text(init.read_text().replace(v, "99.0.0"))
    (setup.src / "ci/gitlab/README.md").write_text("next\n")
    assert distribute()[1:] == first
    assert setup.tags() == sorted([v, "99.0.0"])


def test_gitlab_step_creates_the_project_with_a_description(setup):
    assert "created https://gitlab.com/RyanJHamby/benchsane" in setup.ok("gitlab")
    assert "benchsane CI/CD component" in setup.project.read_text()
    # Without this, glab asks whether to make a local directory, and the script hides the question.
    assert "--skipGitInit" in (setup.state / "calls").read_text()


@pytest.mark.parametrize(("before", "kept"), [("", False), ("my own words", True)])
def test_gitlab_step_fills_in_only_a_missing_description(setup, before, kept):
    setup.project.write_text(before)
    setup.ok("gitlab")
    after = setup.project.read_text()
    assert after == before if kept else "benchsane CI/CD component" in after


def test_gitlab_step_tags_when_git_is_set_to_sign_tags(setup):
    setup.sign_tags_with('#!/bin/sh\ncat >/dev/null\necho "[GNUPG:] SIG_CREATED D" >&2\n'
                         'echo "-----BEGIN PGP SIGNATURE-----"\necho "-----END PGP SIGNATURE-----"\n')
    assert "pushed tag" in setup.ok("gitlab")
    assert setup.tags() == [benchsane.__version__]
    assert "BEGIN PGP SIGNATURE" in git("-C", str(setup.remote), "cat-file", "tag", benchsane.__version__)


def test_gitlab_step_stops_when_the_tag_fails(setup):
    setup.sign_tags_with("#!/bin/sh\nexit 1\n")
    p = setup.run("gitlab")
    assert p.returncode != 0
    assert "pushed tag" not in p.stdout
    assert setup.tags() == []


@pytest.mark.parametrize("per_line", [15, 16])  # openssl versions wrap the key differently, so its line count varies
def test_mcp_registry_step_reads_only_the_private_key(setup, per_line):
    def block(byte):
        lines = [":".join([byte] * min(per_line, 32 - i)) for i in range(0, 32, per_line)]
        return ":\n".join("    " + line for line in lines)

    (setup.state / "text").write_text(f"ED25519 Private-Key:\npriv:\n{block('ab')}\npub:\n{block('cd')}\n")
    tool(setup.bin / "openssl", """#!/bin/sh
case "$*" in
  *-out\\ *) for a; do :; done; echo key > "$a" ;;
  *-pubout*) printf 'pppppppppppppppppppppppppppppppp' ;;
  *-text*) cat "$STATE/text" ;;
esac
""")
    tool(setup.bin / "dig", "#!/bin/sh\necho '\"v=MCPv1; k=ed25519; p=cHBwcHBwcHBwcHBwcHBwcHBwcHBwcHBwcHBwcHBwcHA=\"'\n")
    tool(setup.bin / "curl", "#!/bin/sh\necho '{}'\n")
    tool(setup.bin / "mcp-publisher", '#!/bin/sh\necho "$*" >> "$STATE/publisher"\n')
    setup.ok("mcp-registry")
    assert (setup.state / "publisher").read_text().splitlines() == [
        f"login dns --domain ryanjhamby.dev --private-key {'ab' * 32}", "publish"]

    (setup.state / "text").write_text("some other layout\n")
    p = setup.run("mcp-registry")
    assert p.returncode != 0
    assert "couldn't read the private key" in p.stderr
