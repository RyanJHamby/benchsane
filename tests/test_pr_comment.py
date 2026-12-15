"""The Action's opt-in sticky PR comment (action/pr_comment.py and the `comment` step), against a fake GitHub API.

The fake serves the three REST calls the script makes (list, create and edit issue comments) on a local port, so
these tests exercise the real HTTP path: headers, pagination, status codes.
"""
import importlib.util
import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from test_action import run_bench_step, step_script

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("pr_comment", ROOT / "action" / "pr_comment.py")
pc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pc)
TOKEN = "fake-token-for-tests"


class FakeGitHub:
    """Issue comments for one repository, in memory. `refuse` makes every write answer that status."""

    def __init__(self):
        self.comments, self.calls, self.refuse, self.next_id = [], [], None, 1
        fake = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, obj):
                data = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _body(self):
                return json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")

            def do_GET(self):
                fake.calls.append(("GET", self.path, self.headers.get("Authorization")))
                _, _, query = self.path.partition("?")
                q = dict(kv.split("=") for kv in query.split("&") if kv)
                page, per = int(q.get("page", 1)), int(q.get("per_page", 30))
                self._send(200, fake.comments[(page - 1) * per: page * per])

            def do_POST(self):
                fake.calls.append(("POST", self.path, self.headers.get("Authorization")))
                if fake.refuse:
                    return self._send(fake.refuse, {"message": "Resource not accessible by integration"})
                c = fake.add(self._body()["body"], "github-actions[bot]")
                self._send(201, c)

            def do_PATCH(self):
                fake.calls.append(("PATCH", self.path, self.headers.get("Authorization")))
                if fake.refuse:
                    return self._send(fake.refuse, {"message": "nope"})
                cid = int(self.path.rsplit("/", 1)[1])
                c = next(c for c in fake.comments if c["id"] == cid)
                c["body"] = self._body()["body"]
                self._send(200, c)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def add(self, body, login):
        c = {"id": self.next_id, "body": body, "user": {"login": login},
             "html_url": f"https://github.com/o/r/pull/7#issuecomment-{self.next_id}"}
        self.next_id += 1
        self.comments.append(c)
        return c


@pytest.fixture
def gh():
    f = FakeGitHub()
    yield f
    f.server.shutdown()


def env_for(tmp_path, gh, event=None):
    ev = tmp_path / "event.json"
    ev.write_text(json.dumps(event if event is not None else {"pull_request": {"number": 7}}))
    out = tmp_path / "gh_out"
    return dict(os.environ, GITHUB_API_URL=gh.url, GITHUB_REPOSITORY="o/r", GITHUB_EVENT_PATH=str(ev), GITHUB_RUN_ID="42",
                GITHUB_SERVER_URL="https://github.com", BENCHSANE_GITHUB_TOKEN=TOKEN, GITHUB_OUTPUT=str(out))


def run_script(tmp_path, gh, report="**benchsane:** 1 slower\n", event=None, *args):
    r = tmp_path / "summary.md"
    r.write_text(report)
    p = subprocess.run([sys.executable, str(ROOT / "action" / "pr_comment.py"), "--report", str(r), *args],
                       env=env_for(tmp_path, gh, event), capture_output=True, text=True, check=False)
    return p


def test_body_carries_marker_report_and_run_link():
    b = pc.body("**benchsane:** ok\n", "linux", "https://github.com/o/r/actions/runs/42")
    assert b.startswith("<!-- benchsane:sticky:linux -->\n**benchsane:** ok")
    assert "[this run](https://github.com/o/r/actions/runs/42)" in b


def test_long_reports_are_cut_on_a_line_to_fit_a_comment():
    report = "".join(f"| `bench_{i}` | 1 ns | 2 ns |\n" for i in range(5000))
    b = pc.body(report, "benchsane", None)
    assert len(b) <= pc.MAX_BODY and b.rstrip().endswith("see the job summary for all of it._")
    assert "\n| `bench_" in b and not b.split("\n\n_The report")[0].endswith("|  ")


def test_find_only_edits_the_tokens_own_comment():
    m = pc.marker("benchsane")
    comments = [{"id": 1, "body": m + "\nold", "user": {"login": "github-actions[bot]"}},
                {"id": 2, "body": m + "\npasted by a person", "user": {"login": "someone"}},
                {"id": 3, "body": "unrelated", "user": {"login": "github-actions[bot]"}}]
    assert pc.find(comments, "benchsane", "github-actions[bot]")["id"] == 1
    assert pc.find(comments, "other-key", "github-actions[bot]") is None


def test_creates_then_updates_one_comment(tmp_path, gh):
    p = run_script(tmp_path, gh, "**benchsane:** 1 slower\n")
    assert p.returncode == 0 and "created the PR comment" in p.stdout, p.stdout + p.stderr
    p = run_script(tmp_path, gh, "**benchsane:** 0 slower\n")
    assert p.returncode == 0 and "updated the PR comment" in p.stdout
    assert len(gh.comments) == 1 and "0 slower" in gh.comments[0]["body"]
    assert all(auth == f"Bearer {TOKEN}" for _, _, auth in gh.calls)
    assert TOKEN not in p.stdout + p.stderr
    assert (tmp_path / "gh_out").read_text().splitlines() == ["comment-url=https://github.com/o/r/pull/7#issuecomment-1"] * 2


def test_keys_keep_separate_comments(tmp_path, gh):
    run_script(tmp_path, gh, "linux\n", None, "--key", "linux")
    run_script(tmp_path, gh, "macos\n", None, "--key", "macos")
    run_script(tmp_path, gh, "linux again\n", None, "--key", "linux")
    assert [c["body"].splitlines()[1] for c in gh.comments] == ["linux again", "macos"]


def test_finds_its_comment_past_the_first_page(tmp_path, gh):
    for i in range(130):
        gh.add(f"chatter {i}", "someone")
    run_script(tmp_path, gh)                       # comment 131, on page 2
    for i in range(80):
        gh.add(f"more {i}", "someone")
    run_script(tmp_path, gh, "second run\n")
    ours = [c for c in gh.comments if c["body"].startswith(pc.marker("benchsane"))]
    assert len(ours) == 1 and "second run" in ours[0]["body"]
    assert any("page=3" in path for _, path, _ in gh.calls)


def test_never_edits_a_persons_comment_with_the_marker(tmp_path, gh):
    gh.add(pc.marker("benchsane") + "\nI pasted this", "someone")
    run_script(tmp_path, gh)
    assert gh.comments[0]["body"].endswith("I pasted this") and len(gh.comments) == 2


@pytest.mark.parametrize("code", [403, 404])
def test_a_refused_write_warns_and_does_not_fail_the_job(tmp_path, gh, code):
    gh.refuse = code
    p = run_script(tmp_path, gh)
    assert p.returncode == 0 and f"HTTP {code}" in p.stdout and "pull-requests: write" in p.stdout
    assert p.stdout.startswith("::warning") and TOKEN not in p.stdout


def test_server_errors_and_unreachable_api_do_not_fail_the_job(tmp_path, gh):
    gh.refuse = 500
    p = run_script(tmp_path, gh)
    assert p.returncode == 0 and "HTTP 500" in p.stdout
    gh.server.shutdown()
    gh.server.server_close()
    p = run_script(tmp_path, gh)
    assert p.returncode == 0 and "couldn't reach the GitHub API" in p.stdout


def test_skips_outside_pull_requests_and_without_a_report(tmp_path, gh):
    p = run_script(tmp_path, gh, "x\n", {"ref": "refs/heads/main"})
    assert p.returncode == 0 and "only comments on pull_request events" in p.stdout
    p = run_script(tmp_path, gh, "")
    assert p.returncode == 0 and "no report was written" in p.stdout
    assert not gh.calls


def test_package_stays_offline():
    """The network code is the Action's, not the package's: nothing under src/ imports this script."""
    assert not (ROOT / "src" / "benchsane" / "pr_comment.py").exists()
    assert "pr_comment" not in "".join(p.read_text() for p in (ROOT / "src" / "benchsane").glob("*.py"))


def test_action_comment_step_posts_the_bench_report(tmp_path, gh):
    """End to end: the Action's bench step finds the planted regression (exit 3) in one job; comment mode posts its
    report from a second job, which gets the file as an artifact and never runs the PR's code."""
    p, outputs, _ = run_bench_step(tmp_path, FAIL="true")
    assert p.returncode == 3
    artifact = tmp_path / "artifact" / "summary.md"  # what upload-artifact / download-artifact hand across
    artifact.parent.mkdir()
    artifact.write_text(Path(outputs["report"]).read_text())
    env = env_for(tmp_path, gh)
    env.update(GITHUB_ACTION_PATH=str(ROOT), REPORT=str(artifact), KEY="benchsane", AUTHOR="github-actions[bot]")
    c = subprocess.run(["bash", "-e", "-c", step_script("comment")], env=env, capture_output=True, text=True, check=False)
    assert c.returncode == 0, c.stdout + c.stderr
    assert len(gh.comments) == 1 and "**benchsane:** 1 slower" in gh.comments[0]["body"]
    assert "| `BenchmarkA` |" in gh.comments[0]["body"] and gh.comments[0]["body"].startswith(pc.marker("benchsane"))
    env["REPORT"] = ""
    c = subprocess.run(["bash", "-e", "-c", step_script("comment")], env=env, capture_output=True, text=True, check=False)
    assert c.returncode == 2 and "needs report-file" in c.stdout


def test_action_wires_comment_mode_without_a_write_token_in_the_bench_job():
    text = (ROOT / "action.yml").read_text()
    for name in ("report-file:", "comment-key:", "comment-author:", "github-token:", "comment-url:"):
        assert name in text
    step = text[text.index("      id: comment"):]
    assert "if: inputs.mode == 'comment'" in text[text.index("      id: comment") - 60:]
    assert "BENCHSANE_GITHUB_TOKEN: ${{ inputs.github-token }}" in step and "${{" not in step_script("comment")
    for sid in ("bench", "claim"):  # the steps that run PR code never see it
        start = text.index(f"      id: {sid}")
        block = text[start:text.index("\n    - ", start)]
        assert "github-token" not in block and "BENCHSANE_GITHUB_TOKEN" not in block, sid
