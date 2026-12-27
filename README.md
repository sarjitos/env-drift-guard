# Env Drift Guard

A Chainguard Check that fails a pull request when code reads an environment
variable that nobody documented — the classic coding-agent mistake: a new
`process.env.FEATURE_FLAG` or `os.environ["API_URL"]` appears in a PR, nothing
lands in `.env.example`, and the deploy breaks (or silently runs on a default)
because nobody knew the variable existed.

On a PR it shows up as `presubmit / env-drift / env-drift-guard`.

## What it catches

- **Error** — a variable is read in tracked source files (Python, JS/TS, Go,
  Ruby, PHP, Java, Rust, shell, YAML/TOML/Terraform `${VAR}`) but is missing
  from `.env.example` / `.env.sample` / `.env.template` / `.env.dist`.
  The failure names the file and line and tells you (or your agent) exactly
  how to fix it.
- **Error** — an example env file contains a real-looking secret
  (`sk-…`, `ghp_…`, `AKIA…`, Slack tokens, private keys) instead of a
  placeholder.
- **Warning** — a variable is documented but never read in code (stale docs).

It passes when there is nothing to look at: with no example env file it
prints a hint and exits 0, so it is safe to drop into any repository.
Well-known CI/OS variables (`PATH`, `CI`, `GITHUB_TOKEN`, …) never need
documentation. No network access is requested.

## Use it in your repo

Copy the `.chainguard/` folder into your repository root:

```bash
cp -r env-drift-guard/.chainguard /path/to/your/repo/
```

That is all. The check runs `python3 .chainguard/env_drift_guard.py .` in its
own microVM with only `bash`, `busybox`, `git` and `python-3.13` installed.

### Allowlisting

Some variables are intentionally undocumented (local-only, injected by your
platform). Allowlist them either inline:

```python
# env-drift: allow LOCAL_ONLY_FLAG
```

or in `.chainguard/env-drift-allow.txt`, one name per line.

## Best save (planted on purpose)

`examples/demo-app/` is a tiny app whose code and `.env.example` agree, so the
check passes. The demo PR adds one line reading `os.environ["STRIPE_WEBHOOK_SECRET"]`
without documenting it: the check fails, pointing at the exact line. Adding
`STRIPE_WEBHOOK_SECRET=changeme` to `.env.example` makes it pass again.
The problem was planted deliberately to demonstrate the save.

## Run it locally

```bash
python3 .chainguard/env_drift_guard.py .        # check this repo
python3 -m unittest discover -s tests -v        # 7 tests
chainctl checks validate .                      # validate the config
```

## Track

Checkmate Track 02 — Keep Your Agent in Check. Built with a coding agent,
as the rules allow; head start taken under rule 04, with the final best-save
PR and demo recorded during the January 28–31, 2027 window.

## License

MIT
