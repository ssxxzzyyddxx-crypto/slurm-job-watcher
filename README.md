# slurm-job-watcher

[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Dependencies: none](https://img.shields.io/badge/dependencies-none-brightgreen.svg)](#requirements)

A zero-dependency Python tool that watches [Slurm](https://slurm.schedmd.com/) jobs on a remote HPC cluster over SSH and automatically downloads each job's results as a verified `.tar.gz` archive the moment the job finishes.

It was written for a common research workflow: submit long-running jobs (DFT, molecular dynamics, batch simulations) to a shared supercomputer, then stop babysitting the queue. The watcher polls the cluster, and when a job reaches a terminal state it streams the result directory home, checks the archive, and only then marks the job as retrieved.

## Why

- **No more manual polling.** Long queues mean jobs may start and finish while you are away from your desk.
- **No half-downloaded results.** Archives land in a `.partial` file first and are atomically renamed only after integrity (and optionally job-ID) verification, so a dropped connection never leaves a corrupt file that looks complete.
- **Nothing to install.** Python standard library plus the system `ssh` client. No `pip install`, no agent on the cluster, no changes to your job scripts.
- **Read-only on the cluster.** It never submits, cancels, or modifies jobs, and never deletes remote files.

## How it works

```text
your workstation                                HPC cluster
┌────────────────────┐    ssh: squeue/sacct     ┌──────────────────┐
│  watch_scnet.py    │ ───────────────────────▶ │  Slurm scheduler │
│                    │    ssh: tail logs        │  job directories │
│  polls on interval │ ───────────────────────▶ │                  │
│                    │    ssh: tar -czf -       │                  │
│  verify + rename   │ ◀─────────────────────── │  results         │
└────────────────────┘                          └──────────────────┘
        │
        ▼
  <job_id>-results.tar.gz   (only after verification passes)
```

Each poll cycle runs `squeue` and `sacct` for the job IDs in your config, optionally tails recent lines of your job logs, and retrieves any job that has reached a terminal state (`COMPLETED`, `FAILED`, `CANCELLED`, `TIMEOUT`, …). The watcher exits with code `0` once every tracked job has been retrieved and verified.

## Features

- **Zero external dependencies** — Python 3.9+ standard library and the system `ssh` client only.
- **Atomic result retrieval** — streams `tar -czf -` over SSH into a `.partial` file, verifies the archive (and optionally a `submitted.id` marker inside it), then atomically renames to `<job_id>-results.tar.gz`.
- **Scratch exclusion** — excludes heavy temporary directories (e.g. Quantum ESPRESSO `tmp/` wavefunctions) from the archive while leaving remote files untouched.
- **Strict SSH security** — `BatchMode=yes`, `IdentitiesOnly=yes`, and pinned `known_hosts` with `StrictHostKeyChecking=yes`.
- **Optional Windows NIC binding** — on Windows machines running TUN-mode proxies/VPNs, `bind_interface` (e.g. `"WLAN"`) binds SSH to the physical adapter's IPv4 address so cluster traffic bypasses the proxy without disabling it.

## Requirements

- Python 3.9 or newer (no packages to install)
- OpenSSH client (`ssh` on `PATH`)
- A remote cluster running Slurm (`squeue`, `sacct`) with GNU `tar`
- Key-based SSH login to the cluster (the watcher runs unattended, so password prompts are disabled by design)

## Quick start

```bash
git clone https://github.com/ssxxzzyyddxx-crypto/slurm-job-watcher.git
cd slurm-job-watcher
cp config.example.json config.json
```

Pin your cluster's SSH host key, then edit `config.json` with your cluster address, username, remote work directory, and the job IDs to track:

```bash
ssh-keyscan -p 22 login.hpc.example.edu > known_hosts
```

Validate the configuration without connecting:

```bash
python watch_scnet.py --config config.json --dry-run
```

Illustrative output (values come from your own `config.json`):

```text
[DRY-RUN] Config validated successfully.
[DRY-RUN] Output directory : /home/you/slurm-job-watcher/retrieved_results
[DRY-RUN] Tracked jobs     : {'100001': '01_dft_relax', '100002': '02_md_production'}
[DRY-RUN] Remote query     : squeue -u $USER; sacct -nP -j 100001,100002 -o JobIDRaw,State,ExitCode,Elapsed,AllocCPUS; ...
```

Run a single poll, or keep watching until all jobs are home:

```bash
python watch_scnet.py --config config.json --once   # one poll cycle
python watch_scnet.py --config config.json          # poll until done
```

## Configuration

| Section | Key | Description |
| :--- | :--- | :--- |
| `ssh` | `user`, `host`, `port` | Remote login and SSH port. |
| `ssh` | `identity_file` | Path to your SSH private key (absolute or relative to `config.json`). |
| `ssh` | `known_hosts_file` | Pinned host-key file used with `StrictHostKeyChecking`. |
| `ssh` | `bind_interface` | *(Windows optional)* NIC alias (e.g. `"WLAN"`) to bind the source IPv4; `null` elsewhere. |
| `ssh` | `bind_address` | *(Optional)* Explicit local source IPv4 (overrides `bind_interface`). |
| `remote` | `work_dir` | Remote base directory containing your job subdirectories. |
| `remote` | `tail_globs`, `tail_lines` | Optional globs and line count to preview recent log output each poll. |
| `remote` | `exclude_subdirs` | Patterns inside each job directory to exclude from the archive (e.g. `["tmp"]`). |
| `remote` | `extra_files` | Optional shared files in `work_dir` to include (e.g. `["env.sh"]`). |
| `remote` | `verify_job_id_file` | Optional file in each job directory holding the expected Job ID (e.g. `"submitted.id"`); `null` to skip. |
| `local` | `output_dir`, `poll_interval_sec` | Where `<job_id>-results.tar.gz` files land, and the polling period. |
| `jobs` | `{ "<job_id>": "<rel_dir>" }` | Job IDs mapped to their subdirectory names under `work_dir`. |

See [`config.example.json`](config.example.json) for a complete example.

## Running in the background

**Linux / macOS:**

```bash
nohup python3 -B watch_scnet.py --config config.json > watch.log 2> watch.err &
```

**Windows (PowerShell, hidden background window):**

```powershell
Start-Process -FilePath (Get-Command pythonw.exe).Source `
  -ArgumentList '-B watch_scnet.py --config config.json' `
  -WorkingDirectory $PWD.Path `
  -WindowStyle Hidden
```

## Troubleshooting

- **`Host key verification failed`** — your `known_hosts` pin does not match the cluster's current key. Re-run `ssh-keyscan` and confirm the fingerprint with your cluster admin before trusting the new key.
- **`Permission denied (publickey)`** — the watcher uses `BatchMode=yes`, so it cannot answer password prompts. Make sure key-based login works first: `ssh -i <key> user@host` should log in without a password.
- **Jobs never retrieved** — check that the job IDs in `config.json` match `sacct` output and that each job directory really sits under `remote.work_dir`. Run with `--once` to see one raw poll cycle.
- **Windows + proxy/VPN timeouts** — set `bind_interface` to your physical adapter's alias (see `Get-NetAdapter`) so SSH traffic does not enter the TUN tunnel.

## Security & privacy

- **Never commit** `config.json`, `known_hosts`, SSH private keys, or retrieved `.tar.gz` archives — all are covered by `.gitignore`.
- The watcher is read-only on the cluster: it never submits or cancels jobs and never deletes remote files.

## Roadmap

- Unit tests for `sacct` parsing and archive verification
- Optional completion notification (desktop / webhook)
- Support for Slurm job arrays

## Contributing

Bug reports and small, focused pull requests are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md).

## License

MIT License — see [LICENSE](LICENSE).
