# Paper I Pre-Registration: pointer, not a copy

**The registration lives in the paper repository, at `openhonest-paper-i-rust-finite-testability/PREREGISTRATION.md`.** Read it there. This file holds no registration text and is never the place to edit one.

**Why a pointer.** Paper A's registration exists here and in its paper repository as two byte-identical files, with nothing comparing them. Its amendment of 2026-11-03 records what that costs: every change has to be applied twice by hand, and the two copies drift the moment either is edited. Paper I does not repeat the arrangement.

**What Paper I asks.** Rust is the one mainstream language that makes mutation permission part of a function's signature, so it is the strongest available test of Paper A's claim that untestability follows from the dominant paradigm rather than from any team's skill. The registration measures the mutable-state ratio exactly as Paper A defines it, measures the share of functions permitted to write the state they reach, and predicts that Rust narrows permission without reducing reach.

**Status, as of 2026-11-03.** Written, not registered. Three instrument defects have to be corrected before any measurement runs, and Section 2.5 of the registration names all three with the numbers that found them. Tracked as `slop-audit-4yr`.
