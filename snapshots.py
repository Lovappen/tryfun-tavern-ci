#!/usr/bin/env python3
"""Issue short-lived pre-signed source snapshots locally and verify them in CI."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

CI_REPO = "Lovappen/tryfun-tavern-ci"
SOURCE_REPO = "Lovappen/tryfun-tavern-source"
SHA_SECRET_SUFFIX = "TAVERN_SOURCE_SHA"
URL_SECRET_SUFFIX = "TAVERN_SOURCE_SNAPSHOT_URL"

WORKFLOW_PREFIXES = {
    "verify.yml": "VUE_",
    "java-verify.yml": "JAVA_",
}

SHA_PATTERN = re.compile(r"[0-9a-f]{40}")
PINS_FILENAME_PATTERN = re.compile(r"source-pins(-[a-z0-9]+)?\.json")
SECRET_PREFIX_PATTERN = re.compile(r"[A-Z0-9_]*")
ENV_NAME_PATTERN = re.compile(r"[A-Za-z0-9_-]+")


class SnapshotError(ValueError):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def validate_sha(value: str) -> str:
    if not isinstance(value, str) or not SHA_PATTERN.fullmatch(value.strip()):
        raise SnapshotError("Source commit must be a 40-character lowercase hex SHA.")
    return value.strip()


def validate_secret_prefix(secret_prefix: str) -> str:
    if not isinstance(secret_prefix, str) or not SECRET_PREFIX_PATTERN.fullmatch(secret_prefix):
        raise SnapshotError("Secret prefix is invalid.")
    return secret_prefix


def validate_pins_filename(pins_file: str) -> str:
    if not isinstance(pins_file, str) or not PINS_FILENAME_PATTERN.fullmatch(pins_file):
        raise SnapshotError("Source pins filename is invalid.")
    return pins_file


def validate_url(url: str, repository: str, pin: str) -> None:
    if not url or any(ord(ch) < 33 or ord(ch) == 127 for ch in url):
        raise SnapshotError("Source snapshot URL is missing or malformed.")
    parsed = urlsplit(url)
    accepted_paths = {
        f"/{repository}/{mode}/{pin}".lower() for mode in ("legacy.tar.gz", "tar.gz")
    }
    if (
        parsed.scheme != "https"
        or parsed.netloc != "codeload.github.com"
        or parsed.path.lower() not in accepted_paths
        or parsed.fragment
    ):
        raise SnapshotError("Source snapshot URL does not match the pinned repository and SHA.")


def request_presigned_url(repository: str, pin: str, token: str) -> str:
    request = Request(
        f"https://api.github.com/repos/{repository}/tarball/{pin}",
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "tavern-public-ci-dispatcher/1.0",
        },
    )
    try:
        with build_opener(NoRedirect).open(request, timeout=20):
            raise SnapshotError("Snapshot API did not return a redirect.")
    except HTTPError as error:
        if error.code not in (301, 302, 303, 307, 308):
            raise SnapshotError(f"Snapshot API rejected the request (HTTP {error.code}).") from None
        location = error.headers.get("Location", "").strip()
    validate_url(location, repository, pin)
    return location


def gh(*args: str, data: str | None = None) -> str:
    result = subprocess.run(
        ["gh", *args],
        input=data,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if result.returncode != 0:
        lines = [ln.strip() for ln in (result.stderr or "").splitlines() if ln.strip()]
        hint = f": {lines[-1]}" if lines else "."
        raise SnapshotError(f"GitHub CLI operation failed (exit {result.returncode}){hint}")
    return result.stdout


def resolve_read_token() -> str:
    scoped = os.environ.pop("TAVERN_SNAPSHOT_READ_TOKEN", "").strip()
    if scoped:
        return scoped
    for key in ("DISPATCH_GITHUB_TOKEN", "GH_TOKEN", "GITHUB_TOKEN"):
        token = os.environ.get(key, "").strip()
        if token:
            return token
    token = gh("auth", "token", "--hostname", "github.com").strip()
    if not token:
        raise SnapshotError("GitHub CLI login is required to request snapshots.")
    return token


def resolve_commit_sha(
    sha: str = "",
    source_dir: Path | None = None,
    ref: str = "HEAD",
    pins_file: str = "",
) -> str:
    if sha:
        return validate_sha(sha)
    if pins_file:
        pins_file = validate_pins_filename(pins_file)
        local_pins = Path(__file__).with_name(pins_file)
        if local_pins.is_file():
            pins_data = json.loads(local_pins.read_text(encoding="utf-8"))
        else:
            raw = gh(
                "api",
                "-H",
                "Accept: application/vnd.github.raw+json",
                f"repos/{CI_REPO}/contents/{pins_file}?ref=main",
            )
            pins_data = json.loads(raw)
        candidate = pins_data.get("tavern") or pins_data.get("source_sha") or ""
        return validate_sha(candidate)
    if source_dir is not None:
        resolved_dir = source_dir.resolve()
        result = subprocess.run(
            ["git", "-C", str(resolved_dir), "rev-parse", ref],
            env={**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null"},
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            raise SnapshotError("Unable to resolve commit SHA from local source directory.")
        return validate_sha(result.stdout.strip().lower())
    resolved = gh("api", f"repos/{SOURCE_REPO}/commits/{ref}", "--jq", ".sha").strip().lower()
    return validate_sha(resolved)


def set_secret(name: str, value: str, secret_env: str = "") -> None:
    cmd = ["secret", "set", name, "--repo", CI_REPO]
    if secret_env:
        if not ENV_NAME_PATTERN.fullmatch(secret_env):
            raise SnapshotError("Environment name is invalid.")
        cmd.extend(["--env", secret_env])
    gh(*cmd, data=value)


def dispatch(
    workflow: str = "verify.yml",
    sha: str = "",
    source_dir: Path | None = None,
    ref: str = "HEAD",
    pins_file: str = "",
    secret_prefix: str | None = None,
    secret_env: str = "",
    suite: str = "java",
    components: str = "both",
    worldbook_mysql: bool = False,
    dry_run: bool = False,
) -> None:
    if workflow not in WORKFLOW_PREFIXES:
        raise SnapshotError("Unsupported workflow selection.")
    effective_prefix = (
        WORKFLOW_PREFIXES[workflow]
        if secret_prefix is None
        else validate_secret_prefix(secret_prefix)
    )
    pin = resolve_commit_sha(sha=sha, source_dir=source_dir, ref=ref, pins_file=pins_file)
    sha_secret = f"{effective_prefix}{SHA_SECRET_SUFFIX}"
    url_secret = f"{effective_prefix}{URL_SECRET_SUFFIX}"

    run_args = ["workflow", "run", workflow, "--repo", CI_REPO, "--ref", "main"]
    if workflow == "java-verify.yml":
        run_args.extend(
            [
                "-f",
                f"suite={suite}",
                "-f",
                f"components={components}",
                "-f",
                f"worldbook_mysql={'true' if worldbook_mysql else 'false'}",
            ]
        )

    if dry_run:
        summary = {
            "dry_run": True,
            "ci_repo": CI_REPO,
            "workflow": workflow,
            "pinned_sha": pin,
            "ephemeral_secrets": [sha_secret, url_secret],
            "secret_scope": f"environment:{secret_env}" if secret_env else "repository",
            "dispatch_args": run_args,
        }
        print(json.dumps(summary, indent=2))
        return

    token = resolve_read_token()
    presigned_url = request_presigned_url(SOURCE_REPO, pin, token)
    del token

    set_secret(sha_secret, pin, secret_env=secret_env)
    set_secret(url_secret, presigned_url, secret_env=secret_env)
    gh(*run_args)
    print(f"Issued 5-minute temporary snapshot and dispatched {workflow} on {CI_REPO}@main.")


def extract(
    dest: Path,
    secret_prefix: str = "",
    pins_file: str = "",
) -> None:
    secret_prefix = validate_secret_prefix(secret_prefix)
    raw_pin = os.environ.pop(f"{secret_prefix}{SHA_SECRET_SUFFIX}", "").strip().lower()
    url = os.environ.pop(f"{secret_prefix}{URL_SECRET_SUFFIX}", "").strip()

    if not raw_pin and pins_file:
        pins_file = validate_pins_filename(pins_file)
        pins_data = json.loads(Path(__file__).with_name(pins_file).read_text(encoding="utf-8"))
        raw_pin = str(pins_data.get("tavern") or pins_data.get("source_sha") or "").strip().lower()

    pin = validate_sha(raw_pin)
    validate_url(url, SOURCE_REPO, pin)

    names = SOURCE_REPO.replace("/", "-").lower()
    root_pattern = re.compile(rf"{re.escape(names)}-([a-f0-9]{{7,40}})")
    dest.mkdir(parents=True, exist_ok=False)

    with tempfile.TemporaryFile() as archive:
        with build_opener(NoRedirect).open(url, timeout=90) as response:
            if response.status != 200:
                raise SnapshotError("Source snapshot did not return HTTP 200.")
            shutil.copyfileobj(response, archive)
        archive.seek(0)
        with tarfile.open(fileobj=archive, mode="r:gz") as tar:
            members = tar.getmembers()
            if not members:
                raise SnapshotError("Source snapshot archive is empty.")
            root = PurePosixPath(members[0].name).parts[0]
            match = root_pattern.fullmatch(root.lower())
            if not match or not pin.startswith(match.group(1)):
                raise SnapshotError("Source snapshot root does not match the pinned commit.")
            for member in members:
                path = PurePosixPath(member.name)
                if not path.parts or path.parts[0] != root or ".." in path.parts:
                    raise SnapshotError("Source snapshot contains an invalid entry path.")
                if member.islnk():
                    raise SnapshotError("Source snapshot contains an unsupported hard link.")
                if len(path.parts) == 1:
                    if not member.isdir():
                        raise SnapshotError("Source snapshot root is not a directory.")
                    continue
                rel_parts = path.parts[1:]
                if rel_parts[0] == ".git":
                    continue
                member.name = str(PurePosixPath(*rel_parts))
                tar.extract(member, dest, filter="data")

    shutil.rmtree(dest / ".git", ignore_errors=True)
    git_marker = dest / ".git"
    if git_marker.exists() or git_marker.is_symlink():
        git_marker.unlink()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Dispatch or extract short-lived pre-signed Tavern source snapshots."
    )
    commands = parser.add_subparsers(dest="command", required=True)

    dispatcher = commands.add_parser("dispatch", help="Issue 5-minute snapshot URL and run workflow")
    dispatcher.add_argument(
        "--workflow",
        default="verify.yml",
        choices=sorted(WORKFLOW_PREFIXES),
    )
    dispatcher.add_argument("--sha", default="", help="40-character commit SHA to verify")
    dispatcher.add_argument("--source-dir", type=Path, default=None, help="Local source checkout")
    dispatcher.add_argument("--ref", default="HEAD", help="Git ref to resolve when --sha is omitted")
    dispatcher.add_argument("--pins", default="", help="Optional source-pins JSON filename")
    dispatcher.add_argument(
        "--secret-prefix",
        default=None,
        help="Override secret prefix (defaults to VUE_ for verify.yml, JAVA_ for java-verify.yml)",
    )
    dispatcher.add_argument(
        "--secret-env",
        default="",
        help="Optional GitHub Environment name when storing ephemeral snapshot secrets",
    )
    dispatcher.add_argument(
        "--suite",
        default="java",
        choices=["java", "ordinary-qa-mysql", "ordinary-character-card", "all"],
    )
    dispatcher.add_argument(
        "--components",
        default="both",
        choices=["both", "chatbot", "admin-java"],
    )
    dispatcher.add_argument("--worldbook-mysql", action="store_true")
    dispatcher.add_argument("--dry-run", action="store_true")

    extraction = commands.add_parser("extract", help="Validate and extract snapshot inside CI")
    extraction.add_argument("--secret-prefix", default="")
    extraction.add_argument("--pins", default="")
    extraction.add_argument("dest", type=Path)
    return parser


def main(argv: list[str] | None = None) -> None:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    if raw_argv and raw_argv[0].startswith("-") and raw_argv[0] not in ("-h", "--help"):
        raw_argv = ["dispatch", *raw_argv]
    parser = build_parser()
    args = parser.parse_args(raw_argv)
    try:
        if args.command == "dispatch":
            dispatch(
                workflow=args.workflow,
                sha=args.sha,
                source_dir=args.source_dir,
                ref=args.ref,
                pins_file=args.pins,
                secret_prefix=args.secret_prefix,
                secret_env=args.secret_env,
                suite=args.suite,
                components=args.components,
                worldbook_mysql=args.worldbook_mysql,
                dry_run=args.dry_run,
            )
        else:
            extract(
                dest=args.dest,
                secret_prefix=args.secret_prefix,
                pins_file=args.pins,
            )
    except HTTPError as error:
        parser.exit(1, f"Source snapshot request failed (HTTP {error.code}).\n")
    except SnapshotError as error:
        parser.exit(1, f"{error}\n")
    except ValueError:
        parser.exit(1, "Source snapshot input is invalid.\n")
    except (OSError, URLError, tarfile.TarError):
        parser.exit(1, "Source snapshot could not be downloaded, written, or extracted.\n")


if __name__ == "__main__":
    main()
