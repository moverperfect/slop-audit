# Contributing to this fork

Work against [moverperfect/slop-audit](https://github.com/moverperfect/slop-audit) `main`.
The required pull-request checks are Ubuntu pytest, cargo, in-tree parity, and gitleaks.
The workflow files under `.github/workflows/` are the source of truth; the commands below
are those jobs, written so they can be run on a laptop.

Clone with history. The git indicators (and therefore parity) read the log, so a shallow
clone compares two tools on one commit.

## pytest

Job names: **L1 analyzer tests (ubuntu-latest, toolchains)**, **(ubuntu-latest,
self-audit)** and **(ubuntu-latest, rest)**. Together the three jobs run the whole suite.
Python 3.13, pinned by `tools/l1_analyzer/.python-version`.

```bash
cd tools/l1_analyzer
uv sync --extra dev
uv run pytest -q
```

**Windows.** Set `PYTHONUTF8=1` in the environment before pytest. GitHub's Windows runner
uses a locale code page. Collection reads package source as that page unless Python is in
UTF-8 mode, and one module then raises before any test runs. In PowerShell:

```powershell
$env:PYTHONUTF8 = "1"
cd tools\l1_analyzer
uv sync --extra dev
uv run pytest -q
```

The same variable is set in CI on every OS. It is a no-op on Linux, where UTF-8 is already
the default. `uv run --extra dev pytest` from this directory is equivalent after a sync;
CI uses the two-step form above.

CI also gives each job every core, with
`uv run --with pytest-xdist==3.8.0 pytest -q -n auto`. That works on a laptop too. A test
that passes in a serial run and fails there usually depends on something another test
shares.

Windows pytest and cargo also run in CI and are required. They are the same commands.

## cargo

Job name: **cargo test (ubuntu-latest)**. `--locked` fails if `Cargo.lock` would change.

```bash
cd tools/slop-audit-rs
cargo test --locked
```

That builds the debug binary. Parity reads the release binary, so a green `cargo test` is
not a substitute for the build step below.

## parity

Job name: **Rust port equals the Python reference**. It diffs the two tools on three
in-tree paths. The pinned-corpus job is a main-only push check; it is not required on a
pull request.

Parity refuses a stale release binary, so build it first:

```bash
cd tools/l1_analyzer
uv sync --extra dev
cd ../slop-audit-rs
cargo build --release --locked
uv run validate.py "$(git rev-parse --show-toplevel)"
uv run validate.py "$(git rev-parse --show-toplevel)/tools/l1_analyzer"
uv run validate.py "$(git rev-parse --show-toplevel)/tools/slop-audit-rs"
```

`validate.py` lives in `tools/slop-audit-rs/` and must be run from there, as CI does.
Do not pass `--exec`: the pull-request job does not, so both tools skip the target's
suite. A non-zero exit is a DIFF, or a missing or stale release binary. Zero means
every compared indicator agreed on that tree.

## gitleaks

Job name: **gitleaks detect**. From the repository root, with Docker:

```bash
docker run --rm -v "$PWD:/repo" ghcr.io/gitleaks/gitleaks:latest \
  detect --source /repo --config /repo/.gitleaks.toml --redact --verbose
```

On Windows PowerShell the mount is `-v "${PWD}:/repo"`. The allowlist in `.gitleaks.toml`
is the invented credentials the methodology and L1.14 tests have to contain; a real key
pasted into the same file still fails the scan.
