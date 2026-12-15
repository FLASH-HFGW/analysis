#!/usr/bin/env python3
"""Build a reproducible worker source bundle from an exact, clean Git commit."""
import argparse
import hashlib
from pathlib import Path
import subprocess
import tempfile


def run(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(8 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def build(repo, output):
    repo = Path(repo).resolve()
    output = Path(output).resolve()
    status = run(repo, "status", "--porcelain", "--untracked-files=all")
    if status:
        raise RuntimeError(
            "refusing to bundle a dirty worktree; commit or explicitly resolve:\n" + status
        )
    commit = run(repo, "rev-parse", "--verify", "HEAD")
    if len(commit) != 40:
        raise RuntimeError("HEAD is not a full Git commit identifier")
    output.mkdir(parents=True, exist_ok=True)
    target = output / "source.tar.gz"
    with tempfile.NamedTemporaryFile(dir=output, prefix=".source-", delete=False) as temp:
        temporary = Path(temp.name)
    try:
        with temporary.open("wb") as stream:
            archive = subprocess.Popen(
                ["git", "-C", str(repo), "archive", "--format=tar",
                 "--prefix=source/", commit],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            compressor = subprocess.run(
                ["gzip", "-n"], stdin=archive.stdout, stdout=stream,
                stderr=subprocess.PIPE, check=False)
            archive.stdout.close()
            archive_stderr = archive.stderr.read().decode("utf-8", "replace")
            archive_code = archive.wait()
            if compressor.returncode or archive_code:
                raise RuntimeError(
                    f"archive failed: git={archive_code}, gzip={compressor.returncode}; "
                    f"{archive_stderr}"
                )
        temporary.replace(target)
    finally:
        if temporary.exists():
            temporary.unlink()
    (output / "commit").write_text(commit + "\n", encoding="utf-8")
    (output / "source.sha256").write_text(
        f"{sha256(target)}  {target.name}\n", encoding="utf-8")
    return commit, sha256(target)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[2])
    args = parser.parse_args()
    commit, digest = build(args.repo, args.output)
    print(f"commit={commit}")
    print(f"source_bundle_sha256={digest}")


if __name__ == "__main__":
    main()
