#!/usr/bin/env python3
"""Lightweight Slurm HPC job watcher and atomic result retriever over SSH.

Polls `squeue` and `sacct` on a remote Slurm cluster, optionally tails job logs,
and atomically streams compressed result archives back to the local machine once
each tracked job reaches a terminal Slurm state.

Zero third-party dependencies (Python 3.9+ standard library only).
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import shlex
import subprocess as sp
import sys
import tarfile
import time
from pathlib import Path
from typing import Any

NO_WINDOW = getattr(sp, "CREATE_NO_WINDOW", 0)

TERMINAL_STATES = {
    "COMPLETED",
    "FAILED",
    "CANCELLED",
    "TIMEOUT",
    "OUT_OF_MEMORY",
    "NODE_FAIL",
    "PREEMPTED",
    "BOOT_FAIL",
    "DEADLINE",
}


def load_config(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as fh:
        cfg = json.load(fh)
    for section in ("ssh", "remote", "jobs"):
        if section not in cfg:
            raise ValueError(f"Missing required config section: '{section}'")
    if not isinstance(cfg["jobs"], dict) or not cfg["jobs"]:
        raise ValueError("'jobs' must be a non-empty mapping of {job_id: relative_dir}")
    return cfg


def resolve_local_path(base_dir: Path, raw_path: str) -> Path:
    p = Path(raw_path).expanduser()
    return p if p.is_absolute() else (base_dir / p).resolve()


def get_windows_interface_ipv4(interface_alias: str) -> str:
    """Resolve the preferred IPv4 address of a Windows NIC (useful under TUN/VPN)."""
    ps_cmd = (
        f"(Get-NetIPAddress -InterfaceAlias '{interface_alias}' "
        "-AddressFamily IPv4 -AddressState Preferred "
        "| Select-Object -First 1).IPAddress"
    )
    ip = sp.check_output(
        ["powershell.exe", "-NoProfile", "-Command", ps_cmd],
        text=True,
        creationflags=NO_WINDOW,
    ).strip()
    if not ip:
        raise RuntimeError(f"No preferred IPv4 address found on interface '{interface_alias}'")
    return ip


def build_ssh_command(cfg: dict[str, Any], base_dir: Path) -> list[str]:
    ssh_cfg = cfg["ssh"]
    cmd = ["ssh"]

    if ssh_cfg.get("force_ipv4", True):
        cmd.append("-4")

    bind_address = ssh_cfg.get("bind_address")
    bind_interface = ssh_cfg.get("bind_interface")
    if bind_address:
        cmd.extend(["-b", str(bind_address)])
    elif bind_interface and sys.platform == "win32":
        cmd.extend(["-b", get_windows_interface_ipv4(str(bind_interface))])

    port = int(ssh_cfg.get("port", 22))
    cmd.extend(["-p", str(port)])

    key_path = resolve_local_path(base_dir, str(ssh_cfg["identity_file"]))
    if not key_path.is_file():
        raise FileNotFoundError(f"SSH identity file not found: {key_path}")
    cmd.extend(["-i", str(key_path)])

    known_hosts = ssh_cfg.get("known_hosts_file")
    strict_check = ssh_cfg.get("strict_host_key_checking", "yes")
    cmd.extend([
        "-o", "IdentitiesOnly=yes",
        "-o", "BatchMode=yes",
        "-o", f"StrictHostKeyChecking={strict_check}",
        "-o", f"ConnectTimeout={int(ssh_cfg.get('connect_timeout_sec', 10))}",
        "-o", f"ServerAliveInterval={int(ssh_cfg.get('server_alive_interval_sec', 30))}",
    ])
    if known_hosts:
        kh_path = resolve_local_path(base_dir, str(known_hosts))
        cmd.extend(["-o", f"UserKnownHostsFile={kh_path.as_posix()}"])

    target = f"{ssh_cfg['user']}@{ssh_cfg['host']}"
    cmd.append(target)
    return cmd


def is_terminal_job(sacct_output: str, job_id: str) -> bool:
    prefix = f"{job_id}|"
    for line in sacct_output.splitlines():
        if line.startswith(prefix):
            parts = line.split("|")
            if len(parts) >= 2 and parts[1].split()[0] in TERMINAL_STATES:
                return True
    return False


def retrieve_job_archive(
    ssh_cmd: list[str],
    remote_work_dir: str,
    job_id: str,
    rel_dir: str,
    output_dir: Path,
    exclude_patterns: list[str],
    extra_files: list[str],
    verify_job_id_file: str | None,
    download_timeout_sec: int,
) -> Path:
    target = output_dir / f"{job_id}-results.tar.gz"
    partial = output_dir / f"{job_id}-results.tar.gz.partial"

    excludes = " ".join(
        f"--exclude={shlex.quote(f'{rel_dir}/{pat}')}" for pat in exclude_patterns
    )
    items = " ".join(shlex.quote(x) for x in [*extra_files, rel_dir])
    remote_tar = f"cd {shlex.quote(remote_work_dir)} && tar {excludes} -czf - {items}"

    with partial.open("wb") as out_fh:
        sp.run(
            ssh_cmd + [remote_tar],
            stdout=out_fh,
            check=True,
            timeout=download_timeout_sec,
            creationflags=NO_WINDOW,
        )

    with tarfile.open(partial, mode="r:gz") as tf:
        if verify_job_id_file:
            member_path = f"{rel_dir}/{verify_job_id_file}"
            member = tf.extractfile(member_path)
            if member is None:
                raise ValueError(f"Expected verification file '{member_path}' missing in archive")
            recorded = member.read().decode("utf-8", errors="replace").strip()
            if recorded != job_id:
                raise ValueError(
                    f"Job ID mismatch in '{member_path}': expected '{job_id}', got '{recorded}'"
                )
        else:
            # Verify archive can be enumerated cleanly
            if not tf.getnames():
                raise ValueError("Downloaded archive is empty")

    partial.replace(target)
    return target


def poll_once(cfg: dict[str, Any], base_dir: Path, dry_run: bool = False) -> bool:
    jobs: dict[str, str] = {str(k): str(v) for k, v in cfg["jobs"].items()}
    remote_cfg = cfg["remote"]
    local_cfg = cfg.get("local", {})

    remote_work_dir = str(remote_cfg["work_dir"])
    tail_globs: list[str] = list(remote_cfg.get("tail_globs", []))
    tail_lines = int(remote_cfg.get("tail_lines", 3))
    exclude_patterns: list[str] = list(remote_cfg.get("exclude_subdirs", ["tmp"]))
    extra_files: list[str] = list(remote_cfg.get("extra_files", []))
    verify_job_id_file = remote_cfg.get("verify_job_id_file")

    output_dir = resolve_local_path(base_dir, str(local_cfg.get("output_dir", ".")))
    output_dir.mkdir(parents=True, exist_ok=True)
    poll_timeout = int(local_cfg.get("poll_timeout_sec", 60))
    download_timeout = int(local_cfg.get("download_timeout_sec", 3600))

    ids_csv = ",".join(jobs.keys())
    tail_snippet = ""
    if tail_globs:
        glob_str = " ".join(tail_globs)
        tail_snippet = (
            f"; cd {shlex.quote(remote_work_dir)} "
            f"&& tail -n {tail_lines} {glob_str} 2>/dev/null || true"
        )
    remote_query = (
        f"squeue -u $USER; "
        f"sacct -nP -j {ids_csv} -o JobIDRaw,State,ExitCode,Elapsed,AllocCPUS"
        f"{tail_snippet}"
    )

    if dry_run:
        print("[DRY-RUN] Config validated successfully.")
        print(f"[DRY-RUN] Output directory : {output_dir}")
        print(f"[DRY-RUN] Tracked jobs     : {jobs}")
        print(f"[DRY-RUN] Remote query     : {remote_query}")
        return True

    ssh_cmd = build_ssh_command(cfg, base_dir)
    data = sp.check_output(
        ssh_cmd + [remote_query],
        timeout=poll_timeout,
        text=True,
        errors="replace",
        creationflags=NO_WINDOW,
    )
    print(f"[{datetime.datetime.now().isoformat(timespec='seconds')}]\n{data}", flush=True)

    for job_id, rel_dir in jobs.items():
        target = output_dir / f"{job_id}-results.tar.gz"
        if target.exists():
            continue
        if not is_terminal_job(data, job_id):
            continue
        archived = retrieve_job_archive(
            ssh_cmd=ssh_cmd,
            remote_work_dir=remote_work_dir,
            job_id=job_id,
            rel_dir=rel_dir,
            output_dir=output_dir,
            exclude_patterns=exclude_patterns,
            extra_files=extra_files,
            verify_job_id_file=verify_job_id_file,
            download_timeout_sec=download_timeout,
        )
        print(f"[{datetime.datetime.now().isoformat(timespec='seconds')}] Retrieved {archived}", flush=True)

    return all((output_dir / f"{j}-results.tar.gz").exists() for j in jobs)


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Monitor Slurm HPC jobs over SSH and atomically retrieve results on completion."
    )
    parser.add_argument(
        "-c", "--config",
        default="config.json",
        help="Path to JSON configuration file (default: config.json).",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Run a single poll cycle and exit.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate configuration and print the remote query without connecting over SSH.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    cfg_path = Path(args.config).expanduser().resolve()
    cfg = load_config(cfg_path)
    base_dir = cfg_path.parent
    interval = int(cfg.get("local", {}).get("poll_interval_sec", 300))

    if args.dry_run:
        poll_once(cfg, base_dir, dry_run=True)
        return 0

    while True:
        try:
            if poll_once(cfg, base_dir, dry_run=False):
                print("All tracked jobs have been archived locally. Exiting.", flush=True)
                return 0
        except Exception as exc:
            print(f"[{datetime.datetime.now().isoformat(timespec='seconds')}] ERROR: {exc!r}", flush=True)
        if args.once:
            return 0
        time.sleep(interval)


if __name__ == "__main__":
    raise SystemExit(main())
