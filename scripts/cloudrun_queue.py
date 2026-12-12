#!/usr/bin/env python3
"""
GCP Cloud Run (asia-east1 Taiwan) Nightly Queue Runner.
1. Checks GAS_QUEUE_URL for pending / waiting_archive items (exits immediately if none).
2. Shallow-clones HsinteHuang/LexCite using GH_PUSH_TOKEN (never printed to logs).
3. Runs process_gdrive_queue.main() inside the cloned repo (supports both Google Drive .rar
   and 00:00-06:00 CST Judicial Yuan /JDoc + JFULLPDF screenshots).
4. Commits & pushes any generated src/data/cases and public/screenshots back to main.
"""
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import urllib.request


def has_pending_items(gas_url: str) -> bool:
    req = urllib.request.Request(gas_url, headers={"User-Agent": "LexCite-CloudRun/1.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    items = [
        x
        for x in (data.get("pendingItems") or [])
        if x.get("status") in ("pending", "waiting_archive")
    ]
    print(f"GAS queue pending/waiting items: {len(items)}")
    return len(items) > 0


def main():
    gas_url = (os.environ.get("GAS_QUEUE_URL") or os.environ.get("NEXT_PUBLIC_GAS_QUEUE_URL") or "").strip()
    gh_token = os.environ.get("GH_PUSH_TOKEN", "").strip()
    repo_slug = os.environ.get("GITHUB_REPOSITORY", "HsinteHuang/LexCite").strip()

    if not gas_url:
        raise RuntimeError("Missing GAS_QUEUE_URL or NEXT_PUBLIC_GAS_QUEUE_URL.")
    if not gh_token:
        raise RuntimeError("Missing GH_PUSH_TOKEN.")

    if not has_pending_items(gas_url):
        print("Nothing to process. Exiting cleanly.")
        return

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = pathlib.Path(tmpdir)
        repo_dir = tmp_path / "repo"
        askpass_path = tmp_path / "git-askpass.sh"
        askpass_path.write_text(
            '#!/bin/sh\ncase "$1" in\n  *Username*) printf "%s\\n" "x-access-token" ;;\n  *) printf "%s\\n" "$GH_PUSH_TOKEN" ;;\nesac\n',
            encoding="utf-8",
        )
        os.chmod(askpass_path, 0o700)

        git_env = {
            **os.environ,
            "GIT_ASKPASS": str(askpass_path),
            "GIT_TERMINAL_PROMPT": "0",
        }
        remote_url = f"https://github.com/{repo_slug}.git"

        def run_git(cmd: list[str], op_name: str):
            res = subprocess.run(
                cmd,
                env=git_env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                text=True,
                check=False,
            )
            if res.returncode != 0:
                safe_err = (res.stderr or "").replace(gh_token, "***").strip()
                raise RuntimeError(f"git {op_name} failed (exit={res.returncode}): {safe_err}")

        run_git(
            ["git", "clone", "--depth", "1", "--branch", "main", remote_url, str(repo_dir)],
            "clone",
        )

        os.chdir(repo_dir)
        sys.path.insert(0, "/app")
        import process_gdrive_queue

        process_gdrive_queue.main()

        subprocess.run(["git", "add", "src/data/cases", "public/screenshots"], check=True)
        diff = subprocess.run(["git", "diff", "--cached", "--quiet"])
        if diff.returncode == 0:
            print("No new case files to commit.")
            return

        subprocess.run(["git", "config", "user.name", "LexCite CloudRun Bot"], check=True)
        subprocess.run(["git", "config", "user.email", "lexcite-bot@users.noreply.github.com"], check=True)
        subprocess.run(
            ["git", "commit", "-m", "chore(queue): auto-parse queued judgments from GCP asia-east1"],
            check=True,
        )
        run_git(["git", "push", "origin", "main"], "push")
        print("Pushed new case files to GitHub main.")


if __name__ == "__main__":
    main()
