This release carries the portable `slop-audit-rs` `v0.3.0` binaries. Each one is a single self-contained executable: no Python, no Rust toolchain, no install step, and no network required.

Three platforms ship: `x86_64` Linux (built against musl and statically linked with no libc dependency), `x86_64` Windows, and `arm64` macOS. The `tree-sitter` grammars for nine languages (C, C#, Go, Java, JavaScript, Python, Ruby, Rust, and TypeScript) are statically linked into the binary.

### What's included in `v0.3.0` (supersedes the 16-row static `v0.2.0` release)

- **All 26 canonical Layer 1 rows:** `L1.1`–`L1.20`, `L1.18b` (finite-testability state-bounds classifier), `L1.18p` (promiscuous state mutation), and four additive checks (`abs-paths`, `path_cover`, `thread_surface`, `interleaving_robustness`). Optional `L1.21` (Honest Code conformity) is intentionally excluded.
- **Native parse-tree `L1.12` (dead code), `L1.13` (duplication), and `L1.14` (secret scan)** with zero external scanner dependencies (`vulture`, `jscpd`, `gitleaks` are not required).
- **Live test execution enabled by default** for `L1.19` (exercised coverage) and `L1.20` (5× repeat determinism), with static checks guaranteed to finish before any test suite runs. Pass `--no-exec` for static + git metrics only.
- **Per-indicator progress timing on `stderr`** (`[slop-audit] <code> started` / `took <N.N>s`), keeping `stdout` clean for piping or `--tsv`.
- **Cross-platform agreement check:** During CI, the Linux and macOS binaries audit this repository (`--no-exec --tsv`), and the release fails if their panels differ by even one byte.

Verify your download against `SHA256SUMS` before running it.

Usage: `./slop-audit-rs <repo> [--lang KEY] [--tsv] [--no-exec] [--version]`

See `tools/slop-audit-rs/SLOP-AUDIT-RUST-GUIDE.md` for the full Phase 0 audit walkthrough and `spec/05b-live-execution-playbook.md` for per-language runtime recipes.
