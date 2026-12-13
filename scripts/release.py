#!/usr/bin/env python3
"""Release from dev: version, checks, main, CI, GitHub release, and a check of the built zip.

    scripts/release.py --draft                        # notes skeleton from the commits since the last tag
    scripts/release.py 2.0.17 --notes notes.md --dry-run
    scripts/release.py 2.0.17 --notes notes.md        # the release itself
    scripts/release.py 2.0.17 --notes notes.md --resume   # go on after a stop once main was pushed (CI, release)

The same file serves Frieda and Frieda Postfach (the integration is the one real folder in custom_components). Run
it with the Python that has the test requirements (ruff, pytest), from a clean `dev`. It stops at the first problem
and never releases what CI has not passed:

 1. dev is clean and contains everything of origin/main (merged Dependabot pull requests), the tag is new;
 2. the manifest gets the version (one commit "Version X" on dev, if needed);
 3. before the push, in a few seconds: ruff, bandit and the type check, on the commit to be released next to the
    other repository's origin/main – exactly what CI will see – in environments with the pinned versions of the
    requirement locks (built once in ~/.cache/friedafetch-release, again when a lock changes);
 4. main takes dev by fast-forward and is pushed together with the tag (atomically); the remote is checked;
 5. side by side: CI on GitHub, the release workflow (it builds the zip into a draft release as soon as the tag
    arrives) and here the tests (in parallel, with the IMAP tests where Dovecot is installed) and the browser tests.
    Every CI run of the commit has to succeed, and the tests here; if anything fails, the tag and the draft are
    withdrawn and nothing is released. CodeQL, Scorecard and the dependency graph report findings elsewhere and
    never fail a run, so the release does not wait for them;
 6. the draft is published with the notes (German, then English after a line "---");
 7. the zip is downloaded: its checksum, its version and every file are compared with the tagged source;
 8. back to dev.

GitHub now and then leaves a run "in progress" although every job of it has finished: such a run counts by its jobs
once it has not changed for STUCK seconds.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from collections.abc import Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

CI_TIMEOUT = 45 * 60  # seconds
ASSET_TIMEOUT = 20 * 60
POLL = 5
# workflows that report findings elsewhere (code scanning, the dependency graph) and do not fail a run because of them
NOT_GATING = {"CodeQL", "OpenSSF Scorecard", "Dependency Graph", "Automatic Dependency Submission"}
STUCK = 5 * 60  # a run whose jobs all finished and that has not changed for so long counts by its jobs
OK = {"success", "skipped", "neutral"}
CACHE = Path.home() / ".cache" / "friedafetch-release"
# the other repository (its origin/main is what this one's CI checks out) and how its tests are told where it is
OTHER = {"friedafetch": ("friedafetch-mail", "POSTFACH_DIR"), "friedafetch_mail": ("ha-icloud-mcp", "FRIEDA_DIR")}
DOVECOT = ["/opt/homebrew/opt/dovecot/sbin/dovecot", "/usr/local/opt/dovecot/sbin/dovecot", "/usr/sbin/dovecot"]


class ReleaseError(Exception):
    pass


def run(*args: str | Path, capture: bool = True, cwd: Path | None = None, env: dict[str, str] | None = None) -> str:
    """A command whose failure stops the release (with its output); never part of a pipe."""
    args = tuple(str(a) for a in args)
    print("  $", " ".join(args), flush=True)
    done = subprocess.run(  # noqa: S603
        args, cwd=cwd, capture_output=capture, text=True, check=False, env={**os.environ, **env} if env else None
    )
    if done.returncode != 0:
        detail = (done.stderr or done.stdout or "").strip() if capture else ""
        raise ReleaseError(f"{' '.join(args[:3])} … failed ({done.returncode})" + (f":\n{detail}" if detail else ""))
    return (done.stdout or "").strip() if capture else ""


def _pins(locks: list[Path]) -> list[str]:
    """The pinned requirements of hash-locked files, without the hashes (they are for Linux wheels; CI checks them)."""
    pins: set[str] = set()
    for lock in locks:
        for line in lock.read_text(encoding="utf-8").splitlines():
            line = line.split("#", 1)[0].rstrip(" \\")
            if "==" in line and not line.startswith((" ", "-")):
                pins.add(line.strip())
    return sorted(pins)


def ci_env(name: str, locks: list[Path], *, browsers: bool = False) -> Path:
    """A Python environment with the pinned versions CI installs; rebuilt only when the locks change."""
    pins = _pins([lock for lock in locks if lock.exists()])
    key = hashlib.sha256("\n".join(pins).encode()).hexdigest()
    venv = CACHE / name
    python = venv / "bin" / "python"
    stored = (venv / ".key").read_text(encoding="utf-8") if (venv / ".key").exists() else ""
    if not python.exists() or stored != key:
        print(f"  building the {name} environment (pinned versions of {', '.join(lock.name for lock in locks)})")
        shutil.rmtree(venv, ignore_errors=True)
        CACHE.mkdir(parents=True, exist_ok=True)
        reqs = CACHE / f"{name}.txt"
        reqs.write_text("\n".join(pins) + "\n", encoding="utf-8")
        uv = shutil.which("uv") or os.environ.get("UV")
        if uv:
            run(uv, "venv", "-q", "--python", f"{sys.version_info.major}.{sys.version_info.minor}", venv)
            run(uv, "pip", "install", "-q", "--python", python, "-r", reqs)
        else:
            run(sys.executable, "-m", "venv", venv)
            run(python, "-m", "pip", "install", "-q", "-r", reqs)
        (venv / ".key").write_text(key, encoding="utf-8")
    if browsers:
        run(python, "-m", "playwright", "install", "chromium", "webkit")
    return python


@contextmanager
def worktrees(root: Path, domain: str) -> Iterator[tuple[Path, Path, str]]:
    """HEAD and the other repository's origin/main in throwaway worktrees: exactly what CI checks out."""
    other_name, other_env = OTHER[domain]
    other = Path(os.environ.get(other_env) or root.parent / other_name)
    run("git", "-C", other, "fetch", "-q", "origin")
    tmp = Path(tempfile.mkdtemp(prefix="release-"))
    here, there = tmp / "self", tmp / "other"
    run("git", "worktree", "add", "-q", "--detach", here, "HEAD", cwd=root)
    run("git", "-C", other, "worktree", "add", "-q", "--detach", there, "origin/main")
    if domain == "friedafetch_mail":  # CI links Frieda in the same way
        (here / "custom_components" / "friedafetch").symlink_to(there / "custom_components" / "friedafetch")
    try:
        yield here, there, other_env
    except ReleaseError as err:
        raise ReleaseError(
            f"{err}\n\nChecked next to {other_name} at origin/main, as CI will. If this change needs something of "
            f"{other_name} that is only on its dev branch, release {other_name} first."
        ) from err
    finally:
        run("git", "worktree", "remove", "--force", here, cwd=root)
        run("git", "-C", other, "worktree", "remove", "--force", there)
        shutil.rmtree(tmp, ignore_errors=True)


def _together(*commands: tuple) -> None:
    """Commands side by side (each a tuple of run's arguments and keywords); the first failure stops the release."""
    with ThreadPoolExecutor(max_workers=len(commands)) as pool:
        futures = [pool.submit(run, *args, **kwargs) for args, kwargs in commands]
        errors = [f.exception() for f in futures if f.exception()]
    if errors:
        raise errors[0]  # type: ignore[misc]


def _ci_python(here: Path) -> Path:
    reqs = here / "requirements"
    domain = integration(here)[0]
    return ci_env(f"{domain}-ci", [reqs / "test.txt", reqs / "types.txt", reqs / "lint.txt", reqs / "bandit.txt"])


def lint_checks(here: Path) -> None:
    """ruff, bandit and the type check side by side: a few seconds, before anything is pushed."""
    reqs = here / "requirements"
    python = _ci_python(here)
    started = time.monotonic()
    commands: list[tuple] = [
        ((python, "-m", "ruff", "check", "."), {"cwd": here}),
        ((python, "-m", "ruff", "format", "--check", "."), {"cwd": here}),
    ]
    if (reqs / "bandit.txt").exists():
        commands.append(
            ((python, "-m", "bandit", "-q", "-r", "custom_components", "-c", "pyproject.toml"), {"cwd": here})
        )
    if (reqs / "types.txt").exists():
        commands.append(((python.parent / "basedpyright", "--pythonpath", python), {"cwd": here}))
    _together(*commands)
    print(f"  ruff, bandit and the type check passed ({time.monotonic() - started:.0f} s)", flush=True)


def test_checks(here: Path) -> None:
    """The tests in parallel (pytest-xdist), with the IMAP tests against Dovecot where it is installed."""
    python = _ci_python(here)
    dovecot = shutil.which("dovecot") or next((d for d in DOVECOT if Path(d).exists()), None)
    if (here / "tests_imap").exists() and not dovecot:
        print("  ! no Dovecot here: the IMAP tests are skipped locally (CI runs them)", flush=True)
    env = {"IMAP_TESTS_REQUIRED": "1"} if dovecot and (here / "tests_imap").exists() else None
    started = time.monotonic()
    run(python, "-m", "pytest", "-q", "-n", "auto", "-p", "no:cacheprovider", cwd=here, env=env)
    print(f"  tests passed ({time.monotonic() - started:.0f} s)", flush=True)


def local_tests(here: Path, there: Path, other_env: str) -> list[Future]:
    """The tests and the browser tests side by side, in the background; the caller collects them."""
    pool = ThreadPoolExecutor(max_workers=2)
    futures = [pool.submit(test_checks, here), pool.submit(browser_checks, here, there, other_env)]
    pool.shutdown(wait=False)
    return futures


def collect(futures: list[Future]) -> None:
    """Waits for local_tests; the first failure stops the release."""
    for future in futures:
        if err := future.exception():
            raise ReleaseError(f"{err}\n\nThe tests here failed") from err


def browser_checks(here: Path, there: Path, other_env: str) -> None:
    """The panel tests in both engines (Playwright), next to the other repository as CI has it."""
    preview = here / "tools" / "preview"
    if not (preview / "tests").exists():
        return
    reqs = here / "requirements"
    ui_lock = reqs / "ui.txt" if (reqs / "ui.txt").exists() else there / "requirements" / "ui.txt"
    ui = ci_env("ui", [ui_lock], browsers=True)
    started = time.monotonic()
    # the tests mostly wait for the panel, not for the processor: more workers than cores
    workers = str(min(12, 2 * (os.cpu_count() or 4)))
    browsers = ["--browser", "chromium", "--browser", "webkit"]
    run(ui, "-m", "pytest", "-q", "-n", workers, *browsers, cwd=preview, env={other_env: str(there)})
    print(f"  browser tests passed ({time.monotonic() - started:.0f} s)", flush=True)


def gh() -> str:
    path = shutil.which("gh") or "/opt/homebrew/bin/gh"
    if not Path(path).exists():
        raise ReleaseError("GitHub CLI (gh) not found")
    return path


def integration(root: Path) -> tuple[str, dict]:
    """The integration of this repository: the one real (not linked) folder in custom_components."""
    folders = [p for p in (root / "custom_components").iterdir() if p.is_dir() and not p.is_symlink()]
    if len(folders) != 1:
        raise ReleaseError(f"expected one integration in custom_components, found {[p.name for p in folders]}")
    manifest = json.loads((folders[0] / "manifest.json").read_text(encoding="utf-8"))
    return folders[0].name, manifest


def title(manifest: dict, version: str) -> str:
    """The release title: Frieda (iCloud & more) becomes "Frieda 2.0.17", Frieda Postfach "Frieda Postfach 1.0.24"."""
    return f"{re.sub(r'\s*\(.*\)$', '', manifest['name'])} {version}"


def last_tag() -> str | None:
    tags = run("git", "tag", "--list", "v*", "--sort=-v:refname").splitlines()
    return tags[0] if tags else None


def draft() -> None:
    """A skeleton for the notes: the commits since the last tag, to be rewritten for people."""
    run("git", "fetch", "-q", "origin", "--tags")
    since = last_tag()
    log = run("git", "log", "--no-merges", "--format=- **%s**%n%n%b", f"{since}..dev" if since else "dev")
    print("## Neu / New\n")
    print(re.sub(r"\n{3,}", "\n\n", log).strip())
    print("\n---\n\n- (English summary)")


def check_notes(path: Path) -> None:
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        raise ReleaseError(f"{path} is empty")
    if "\n---\n" not in text:
        print("  ! the notes have no line '---' between the German and the English part", flush=True)


def _finished_by_jobs(run_id: int, updated: str) -> str | None:
    """A run GitHub did not close: its result from its jobs, once it has not changed for a while (else None)."""
    try:
        age = (datetime.now(UTC) - datetime.fromisoformat(updated.replace("Z", "+00:00"))).total_seconds()
    except ValueError:
        return None
    if age < STUCK:
        return None
    jobs = json.loads(run(gh(), "run", "view", str(run_id), "--json", "jobs"))["jobs"]
    if not jobs or any(j["status"] != "completed" for j in jobs):
        return None
    return "success" if all(j["conclusion"] in OK for j in jobs) else "failure"


def wait_for_ci(sha: str) -> None:
    """Every workflow run of the pushed commit must finish successfully.

    Workflows show up one after the other after a push: all done counts only when the number of runs stayed the same
    over one more look.
    """
    deadline = time.monotonic() + CI_TIMEOUT
    settled = -1
    while True:
        listed = json.loads(
            run(
                gh(),
                "run",
                "list",
                "--commit",
                sha,
                "--json",
                "databaseId,workflowName,status,conclusion,event,updatedAt",
                "-L",
                "50",
            )
        )
        # GitHub's own Dependabot jobs (event "dynamic") look at the dependencies, not at this commit
        runs = [r for r in listed if r.get("event") != "dynamic" and r["workflowName"] not in NOT_GATING]
        for r in runs:
            if r["status"] != "completed" and (result := _finished_by_jobs(r["databaseId"], r.get("updatedAt") or "")):
                print(f"  CI: {r['workflowName']} – all jobs done, GitHub did not close the run", flush=True)
                r.update(status="completed", conclusion=result)
        # a later run of the same workflow (started by hand after a stuck one) decides for it
        newest: dict[str, dict] = {}
        for r in sorted(runs, key=lambda r: r["databaseId"]):
            newest[r["workflowName"]] = r
        runs = list(newest.values())
        pending = [r for r in runs if r["status"] != "completed"]
        failed = [r for r in runs if r["status"] == "completed" and r["conclusion"] not in OK]
        if failed:
            names = ", ".join(f"{r['workflowName']} ({r['conclusion']})" for r in failed)
            raise ReleaseError(f"CI failed for {sha[:7]}: {names} – nothing was released")
        if runs and not pending:
            if len(runs) == settled:
                print(f"  CI: {len(runs)} runs passed", flush=True)
                return
            settled = len(runs)
        else:
            settled = -1
        if time.monotonic() > deadline:
            raise ReleaseError(
                f"CI did not finish within {CI_TIMEOUT // 60} minutes – nothing was released; "
                "once it has, run this again with --resume"
            )
        print(f"  CI: {len(runs) - len(pending)} of {len(runs)} runs done, waiting …", flush=True)
        time.sleep(POLL)


def verify_assets(tag: str, domain: str, version: str) -> None:
    """The zip of the release: checksum, version, and every file equal to the tagged source."""
    deadline = time.monotonic() + ASSET_TIMEOUT
    wanted = {f"{domain}.zip", f"{domain}.zip.sha256"}
    while True:
        assets = {a["name"] for a in json.loads(run(gh(), "release", "view", tag, "--json", "assets"))["assets"]}
        if wanted <= assets:
            break
        if time.monotonic() > deadline:
            raise ReleaseError(f"the release workflow attached no {domain}.zip within {ASSET_TIMEOUT // 60} minutes")
        print("  waiting for the release assets …", flush=True)
        time.sleep(POLL)
    with tempfile.TemporaryDirectory() as tmp:
        run(gh(), "release", "download", tag, "-p", f"{domain}.zip", "-p", f"{domain}.zip.sha256", "-D", tmp)
        data = (Path(tmp) / f"{domain}.zip").read_bytes()
        expected = (Path(tmp) / f"{domain}.zip.sha256").read_text(encoding="utf-8").split()[0]
    if hashlib.sha256(data).hexdigest() != expected:
        raise ReleaseError(f"{domain}.zip does not match its .sha256")
    tracked = set(run("git", "ls-tree", "-r", "--name-only", tag, f"custom_components/{domain}/").splitlines())
    prefix = f"custom_components/{domain}/"
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        names = {n.removeprefix("./") for n in zf.namelist() if not n.endswith("/")}
        if json.loads(zf.read("manifest.json"))["version"] != version:
            raise ReleaseError(f"the zip's manifest.json is not version {version}")
        source = {p.removeprefix(prefix) for p in tracked}
        if names != source | {"integrity.json"}:
            raise ReleaseError(f"zip and tag differ in files: {sorted(names ^ (source | {'integrity.json'}))[:10]}")
        # the list the integration checks itself against on start: every file, with its SHA-256 and the version
        listing = json.loads(zf.read("integrity.json"))
        if listing.get("version") != version or set(listing.get("files") or {}) != source:
            raise ReleaseError("the zip's integrity.json does not list the release's files")
        for name, digest in listing["files"].items():
            if hashlib.sha256(zf.read(name)).hexdigest() != digest:
                raise ReleaseError(f"integrity.json has a wrong checksum for {name}")
        names.discard("integrity.json")
        for name in sorted(names):
            blob = subprocess.run(  # noqa: S603 - git with fixed arguments
                ["git", "show", f"{tag}:{prefix}{name}"],  # noqa: S607
                capture_output=True,
                check=True,
            ).stdout
            if zf.read(name) != blob:
                raise ReleaseError(f"{name} in the zip differs from the tagged source")
    print(f"  {domain}.zip: checksum, version {version} and all {len(names)} files match the tag", flush=True)


def publish(tag: str, title_: str, notes: Path) -> None:
    """The draft the release workflow built becomes the release, with the notes."""
    state = json.loads(run(gh(), "release", "view", tag, "--json", "isDraft,assets"))
    if not state["isDraft"]:
        raise ReleaseError(f"{tag} is published already")
    run(gh(), "release", "edit", tag, "--draft=false", "--latest", "--title", title_, "--notes-file", str(notes))


def withdraw(tag: str, *, pushed: bool) -> None:
    """After a failure: the tag (here and on GitHub) and its draft go, so the version can be released again."""
    print(f"  withdrawing {tag} and its draft – nothing was released", flush=True)
    if pushed:
        drafts = json.loads(run(gh(), "release", "list", "--json", "tagName,isDraft", "-L", "20"))
        if any(r["tagName"] == tag and r["isDraft"] for r in drafts):
            run(gh(), "release", "delete", tag, "--yes")
        try:
            run("git", "push", "-q", "origin", f":refs/tags/{tag}")
        except ReleaseError as err:
            print(f"  ! the tag stays on GitHub: {err}", flush=True)
    run("git", "tag", "-d", tag)


def resume(version: str, notes: Path) -> None:
    """After a stop once main and the tag were pushed (CI too slow, a run GitHub did not close): wait, publish."""
    root = Path(run("git", "rev-parse", "--show-toplevel"))
    domain, manifest = integration(root)
    tag = f"v{version}"
    check_notes(notes)
    run("git", "fetch", "origin", "--tags")
    if manifest["version"] != version:
        raise ReleaseError(f"the manifest says {manifest['version']}, not {version}: nothing to resume")
    if not run("git", "tag", "--list", tag):
        raise ReleaseError(f"the tag {tag} was not pushed: run the release without --resume")
    sha = run("git", "rev-list", "-n", "1", tag)
    print("5. CI and the zip", flush=True)
    wait_for_ci(sha)
    print(f"6. release {tag}", flush=True)
    publish(tag, title(manifest, version), notes)
    print("7. release assets", flush=True)
    verify_assets(tag, domain, version)
    print(f"Released {title(manifest, version)}: {run(gh(), 'release', 'view', tag, '--json', 'url', '-q', '.url')}")


def release(version: str, notes: Path, *, dry_run: bool, skip_tests: bool) -> None:
    root = Path(run("git", "rev-parse", "--show-toplevel"))
    domain, manifest = integration(root)
    tag = f"v{version}"
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ReleaseError(f"'{version}' is not a version like 1.2.3")
    check_notes(notes)
    started = time.monotonic()

    print("1. dev and origin/main", flush=True)
    if run("git", "branch", "--show-current") != "dev":
        raise ReleaseError("release from the branch dev")
    if run("git", "status", "--porcelain"):
        raise ReleaseError("dev has uncommitted changes")
    run("git", "fetch", "origin", "--tags")
    missing = int(run("git", "rev-list", "--count", "dev..origin/main"))
    if missing:
        raise ReleaseError(
            f"origin/main has {missing} commit(s) dev lacks (a merged pull request?): "
            "git rebase origin/main on dev first, then run this again"
        )
    if run("git", "tag", "--list", tag):
        raise ReleaseError(f"the tag {tag} exists already (a release that stopped while waiting: --resume)")

    print(f"2. version {version}", flush=True)
    path = root / "custom_components" / domain / "manifest.json"
    if manifest["version"] != version:
        text = path.read_text(encoding="utf-8")
        new = re.sub(r'("version":\s*")[^"]*(")', rf"\g<1>{version}\g<2>", text, count=1)
        if dry_run:
            print(f"  (dry run: manifest {manifest['version']} -> {version}, not written)", flush=True)
        else:
            path.write_text(new, encoding="utf-8")
            run("git", "add", str(path))
            run("git", "commit", "-q", "-m", f"Version {version}")

    print("3. ruff, bandit and the type check", flush=True)
    with worktrees(root, domain) as (here, there, other_env):
        if skip_tests:
            print("  (skipped)", flush=True)
        else:
            lint_checks(here)
        if dry_run:
            if not skip_tests:
                collect(local_tests(here, there, other_env))
            print(
                f"Dry run done: {title(manifest, version)} would be released from {run('git', 'rev-parse', 'HEAD')[:7]}."
            )
            return

        print("4. main and the tag", flush=True)
        run("git", "switch", "-q", "main")
        try:
            run("git", "merge", "-q", "--ff-only", "origin/main")
            run("git", "merge", "-q", "--ff-only", "dev")
            sha = run("git", "rev-parse", "HEAD")
            run("git", "tag", tag, sha)
            pushed = False
            try:
                run("git", "push", "-q", "--atomic", "origin", "main", f"refs/tags/{tag}")
                pushed = True
                remote: dict[str, str] = {}
                for line in run("git", "ls-remote", "origin", "refs/heads/main", f"refs/tags/{tag}").splitlines():
                    commit, ref = line.split("\t")
                    remote[ref] = commit
                if remote.get("refs/heads/main") != sha or remote.get(f"refs/tags/{tag}") != sha:
                    raise ReleaseError(f"origin has not exactly {sha[:7]} as main and {tag}: {remote}")

                print("5. CI and the zip on GitHub, the tests here meanwhile", flush=True)
                local = [] if skip_tests else local_tests(here, there, other_env)
                try:
                    wait_for_ci(sha)
                finally:
                    collect(local)

                print(f"6. release {tag}", flush=True)
                publish(tag, title(manifest, version), notes)
            except BaseException:
                withdraw(tag, pushed=pushed)
                raise

            print("7. release assets", flush=True)
            verify_assets(tag, domain, version)
        finally:
            print("8. back to dev", flush=True)
            run("git", "switch", "-q", "dev")
    url = run(gh(), "release", "view", tag, "--json", "url", "-q", ".url")
    print(f"Released {title(manifest, version)} in {time.monotonic() - started:.0f} s: {url}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("version", nargs="?", help="the new version, e.g. 2.0.17")
    parser.add_argument("--notes", type=Path, help="release notes (Markdown: German, '---', English)")
    parser.add_argument("--draft", action="store_true", help="print a notes skeleton from the commits and stop")
    parser.add_argument("--dry-run", action="store_true", help="check and test only: no commit, push or release")
    parser.add_argument("--skip-tests", action="store_true", help="leave out the local CI checks (CI still runs)")
    parser.add_argument("--resume", action="store_true", help="main is pushed already: wait for CI, then release")
    args = parser.parse_args()
    try:
        if args.draft:
            draft()
            return 0
        if not args.version or not args.notes:
            parser.error("version and --notes are needed (or --draft)")
        if args.resume:
            resume(args.version, args.notes)
        else:
            release(args.version, args.notes, dry_run=args.dry_run, skip_tests=args.skip_tests)
    except ReleaseError as err:
        print(f"\nStopped: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
