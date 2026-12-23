# watch_scnet — Lightweight Slurm HPC Job Watcher & Atomic Result Retriever

`watch_scnet.py` is a zero-dependency Python daemon for monitoring [Slurm](https://slurm.schedmd.com/) jobs over SSH (tested on SCNet and standard Linux HPC clusters) and automatically retrieving compressed result archives the moment each job reaches a terminal state.

## Features

- **Zero external dependencies**: Uses only the Python 3.9+ standard library and the system `ssh` client.
- **Live Slurm polling**: Queries `squeue` and `sacct` (and optionally tails recent lines of remote `.out`/`.log` files) on a configurable interval.
- **Atomic result retrieval**: Streams `tar -czf -` directly over SSH into a `.partial` file, verifies archive integrity (and optionally checks a `submitted.id` marker inside the archive), then atomically renames to `<job_id>-results.tar.gz`.
- **Scratch exclusion**: Excludes heavy temporary directories (e.g., Quantum ESPRESSO `tmp/` wavefunctions) while keeping remote files untouched.
- **Strict SSH security**: Enforces `BatchMode=yes`, `IdentitiesOnly=yes`, and pinned `known_hosts` (`StrictHostKeyChecking=yes`).
- **Optional Windows NIC binding**: On Windows machines running TUN-mode proxies/VPNs, `bind_interface` (e.g., `"WLAN"` or `"Ethernet"`) binds SSH to the physical adapter's IPv4 address without disabling your proxy.

## Requirements & Installation

- **Python**: 3.9 or newer (no `pip install` required)
- **OpenSSH client**: `ssh` available on `PATH`
- **Remote cluster**: Slurm (`squeue`, `sacct`) and GNU `tar`

Clone or copy this directory to your workstation:

```bash
git clone <your-repo-url>
cd watch-scnet
```

## Configuration

1. Copy the example configuration file:

   ```bash
   cp config.example.json config.json
   ```

2. Pin your cluster's SSH host key into a dedicated `known_hosts` file:

   ```bash
   ssh-keyscan -p 22 login.hpc.example.edu > known_hosts
   ```

3. Edit `config.json` with your cluster details and job IDs:

   | Section | Key | Description |
   | :--- | :--- | :--- |
   | `ssh` | `user`, `host`, `port` | Remote login credentials and SSH port. |
   | `ssh` | `identity_file` | Path to your SSH private key (absolute or relative to `config.json`). |
   | `ssh` | `known_hosts_file` | Pinned host-key file used with `StrictHostKeyChecking`. |
   | `ssh` | `bind_interface` | *(Windows optional)* NIC alias (e.g., `"WLAN"`) to bind source IPv4; set `null` on Linux/macOS or direct networks. |
   | `ssh` | `bind_address` | *(Optional)* Explicit local source IPv4 address (overrides `bind_interface`). |
   | `remote` | `work_dir` | Remote base directory containing your job subdirectories. |
   | `remote` | `tail_globs`, `tail_lines` | Optional shell globs and line count to preview recent log output on each poll. |
   | `remote` | `exclude_subdirs` | Relative patterns inside each job directory to exclude from the tarball (e.g., `["tmp"]`). |
   | `remote` | `extra_files` | Optional shared files in `work_dir` to include alongside each job directory (e.g., `["env.sh"]`). |
   | `remote` | `verify_job_id_file` | Optional filename inside each job directory containing the expected Slurm Job ID (e.g., `"submitted.id"`); set `null` to skip content verification. |
   | `local` | `output_dir`, `poll_interval_sec` | Local destination directory for `<job_id>-results.tar.gz` and polling period in seconds. |
   | `jobs` | `{ "<job_id>": "<rel_dir>" }` | Mapping of Slurm Job IDs to their remote subdirectory names under `work_dir`. |

## Usage

### 1. Validate your configuration (no SSH connection)

```bash
python watch_scnet.py --config config.json --dry-run
```

### 2. Run a single poll check

```bash
python watch_scnet.py --config config.json --once
```

### 3. Run continuously in the background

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

The script exits automatically with code `0` once every job in `jobs` has been retrieved and verified.

## Security & Privacy

- **Never commit** `config.json`, `known_hosts`, SSH private keys, or retrieved `.tar.gz` archives. All of these are ignored in `.gitignore`.
- `watch_scnet.py` never modifies remote job queues, never cancels jobs, and never deletes remote files.

## License

MIT License — see [LICENSE](LICENSE).
