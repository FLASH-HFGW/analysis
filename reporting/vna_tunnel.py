#!/usr/bin/env python3
"""Run one VNA publication through a validated, on-demand SSH tunnel."""

import argparse
import configparser
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time


class TunnelError(RuntimeError):
    pass


def read_config(path):
    parser = configparser.ConfigParser()
    if not parser.read(path):
        raise TunnelError(f"configuration file not found: {path}")
    for key in ("alias", "remote_mariadb_host", "remote_mariadb_port"):
        if not parser.get("ssh", key, fallback="").strip():
            raise TunnelError(f"missing [ssh] {key}")
    local_host = parser.get("ssh", "local_host", fallback="127.0.0.1").strip()
    local_port = parser.getint("ssh", "local_port", fallback=13306)
    db_host = parser.get("mariadb", "host", fallback="").strip()
    db_port = parser.getint("mariadb", "port", fallback=0)
    if db_host != local_host or db_port != local_port:
        raise TunnelError(
            "[mariadb] host/port must equal the configured local SSH endpoint "
            f"({local_host}:{local_port})")
    identity = Path(parser.get("ssh", "identity_file",
                              fallback="~/.ssh/flash_psge").strip()).expanduser()
    parser.set("ssh", "identity_file", str(identity))
    parser.set("ssh", "local_host", local_host)
    parser.set("ssh", "local_port", str(local_port))
    return parser


def wait_ready(process, control, alias, host, port, timeout=10):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise TunnelError(f"SSH tunnel exited with status {process.returncode}")
        check = subprocess.run(["ssh", "-S", str(control), "-O", "check", alias],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               text=True, check=False)
        if check.returncode == 0:
            try:
                with socket.create_connection((host, port), timeout=1):
                    return
            except OSError:
                pass
        time.sleep(0.25)
    raise TunnelError(f"SSH tunnel endpoint {host}:{port} did not become ready")


def stop_tunnel(process, control, alias):
    if process is None:
        return
    if process.poll() is None:
        subprocess.run(["ssh", "-S", str(control), "-O", "exit", alias],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       check=False)
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
    try:
        control.unlink()
    except FileNotFoundError:
        pass


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--worktree", type=Path, required=True)
    args = parser.parse_args(argv)
    process = None
    control = None
    try:
        config = read_config(args.config.expanduser())
        ssh = config["ssh"]
        alias = ssh.get("alias").strip()
        local_host = ssh.get("local_host")
        local_port = ssh.getint("local_port")
        control_dir = Path(tempfile.mkdtemp(prefix="flash-vna-ssh-", dir="/tmp"))
        control = control_dir / "control"
        def interrupted(signum, _frame):
            raise TunnelError(f"received signal {signum}; stopping publication")
        signal.signal(signal.SIGTERM, interrupted)
        signal.signal(signal.SIGINT, interrupted)
        command = ["ssh", "-M", "-S", str(control), "-N", "-T",
                   "-i", ssh.get("identity_file"),
                   "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
                   "-o", "ExitOnForwardFailure=yes", "-o", "ConnectTimeout=10",
                   "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=2",
                   "-L", f"{local_host}:{local_port}:"
                         f"{ssh.get('remote_mariadb_host')}:{ssh.get('remote_mariadb_port')}",
                   alias]
        process = subprocess.Popen(command, stdout=subprocess.DEVNULL,
                                   stderr=None)
        wait_ready(process, control, alias, local_host, local_port)
        publisher = [sys.executable, str(args.worktree / "reporting/vna_publish.py"),
                     "--config", str(args.config)]
        return subprocess.run(publisher, check=False).returncode
    except (OSError, TunnelError) as exc:
        print(f"VNA publication tunnel failed: {exc}", file=sys.stderr)
        return 1
    finally:
        stop_tunnel(process, control, alias if control else "")
        if control:
            shutil.rmtree(control.parent, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
