---
name: Bug report
about: Something did not work as expected
title: "[bug] "
labels: bug
---

**What happened**

<!-- What did you run, and what went wrong? Redact hostnames, usernames, and private paths. -->

**What you expected**

**Environment**

- OS:
- Python version (`python --version`):
- Slurm version on the cluster (if known):

**Output**

```text
Paste the error output here (redacted).
```

**Checks**

- [ ] `--dry-run` passes
- [ ] Key-based SSH login works outside the watcher (`ssh -i <key> user@host`)
- [ ] Job IDs and directories in `config.json` match the cluster
