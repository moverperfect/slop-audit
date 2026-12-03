"""Install behaviour this lane has fixed on its own side, until run_panel.py takes the diff.

run_panel.py is frozen with one writer, so a defect found in it is written up as a change
request and worked around here. One file rather than one copy per runner: runone.py and
runfast.py would each have carried their own, and runfast.py is regenerated from runone.py,
which is how the last pair of hand-made copies came to differ by seven flush calls.

Every override announces itself in the run's log, because a row produced under one is a row
whose install does not match the instrument digest: write_manifest hashes the analyzer modules
and the driver, not this lane's runners. The kept JSON records the attempt that succeeded
verbatim, so the row also carries the evidence.
"""


def apply(rp, say) -> None:
    """Set the overrides on the driver module, and say what each one is for."""
    # OUR PNPM FLAG OVERRODE A POLICY THE PROJECT HAD ALREADY DECLARED, and pnpm refuses the
    # pair rather than choosing between them:
    #
    #   ERR_PNPM_CONFIG_CONFLICT_BUILT_DEPENDENCIES
    #   Cannot have both neverBuiltDependencies and onlyBuiltDependencies
    #
    # chatboxai/chatbox sets dangerouslyAllowAllBuilds: false in pnpm-workspace.yaml and then
    # names eleven packages one by one; marktext/marktext names five. Both pin pnpm in
    # packageManager, so yarn refuses them, npm ci has no lockfile, and npm cannot read the
    # workspace: protocol: pnpm is the only install either project has, and our flag is what
    # stopped it. Both rows read installed: False, so both read L1.19 None and L1.20 None.
    #
    # The flag is still first, because a project that declares nothing needs it: pnpm stops
    # with ERR_PNPM_IGNORED_BUILDS and ant-design's row recorded that as a build failure of
    # the repository. The plain install is second, for the project that has already decided.
    plain = ("pnpm", "install", "--no-frozen-lockfile")
    attempts = tuple(rp.NODE_INSTALL["pnpm"])
    if plain not in attempts:
        rp.NODE_INSTALL["pnpm"] = attempts + (plain,)
        say("OVERRIDE: pnpm gets a second attempt, " + " ".join(plain)
            + ", for a project that declares its own build policy and so refuses"
            + " --config.dangerouslyAllowAllBuilds. See change request 7.")
