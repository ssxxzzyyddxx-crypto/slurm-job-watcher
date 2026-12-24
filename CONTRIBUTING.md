# Contributing

Thanks for your interest in `slurm-job-watcher`. This is a small, single-file tool, and contributions that keep it that way are the most welcome.

## Ground rules

- **Zero dependencies is a feature.** The watcher must keep running on a stock Python 3.9+ install plus the system `ssh` client. Pull requests that add third-party packages will not be merged.
- **Read-only on the cluster.** Nothing in this project may submit, cancel, or modify jobs, or delete remote files.
- **No real credentials in issues, tests, or examples.** Use `example.edu` hosts, placeholder usernames, and fake job IDs.

## Reporting bugs

Please include:

- Your OS and Python version (`python --version`)
- The exact command you ran
- The full error output, with hostnames, usernames, and paths redacted
- Whether `--dry-run` and `--once` behave differently

## Suggesting features

Open an issue describing the workflow problem first and the proposed change second. Features that help unattended, long-queue research workflows are the priority.

## Pull requests

1. Fork the repository and create a branch from `main`.
2. Keep changes small and focused; one concern per pull request.
3. If you change polling, parsing, or archive verification, describe how you tested it (a fake `sacct` output sample is ideal).
4. Update the README configuration table if you add or rename a config key.

## Code style

- Standard library only, type hints where they help readability
- No new config keys without a sensible default, so existing `config.json` files keep working
