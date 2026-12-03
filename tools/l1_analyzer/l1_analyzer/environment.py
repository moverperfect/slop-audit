"""What a stranger's test suite is allowed to see of the machine running the audit.

THE AUDIT EXECUTES THE AUDITED PROJECT'S OWN CODE. L1.19 measures the share of decisions the
project's suite reaches and L1.20 runs that suite five times, in nine languages, by driving
seventeen external programs. Every one of those runs is somebody else's code on our machine.

Until 2026-09-25 the child inherited the auditor's whole environment: both tools built it from
the parent's and added to it. Every API key, token and credential on the machine running the
audit was readable by the code being audited, by opening `os.environ` in a test. Nothing about
that was disclosed, and an auditor with a shell full of client secrets was handing them to the
next client's test suite.

AN ALLOWLIST RATHER THAN A DENYLIST, because a denylist is a guess at the names secrets have
and every new tool invents another one. What passes through is what a toolchain needs to find
itself: where its programs are, where its caches live, and how to reach a proxy or a
certificate store. Nothing here carries a credential.

WHAT THIS DOES NOT DO. It is not a sandbox. The suite still reads and writes the filesystem as
the auditor's user, still opens sockets, and still runs for as long as the timeout allows. The
honest sandbox for nine ecosystems is a container with the checkout mounted and one network
policy chosen deliberately; this closes the widest door while that is built, and it closes it
for all nine languages at once.

The Rust port reads the same two lists, generated from this file. One owner, because two tools
that ran a suite in two different environments would disagree about the suite's result and
neither would be wrong.
"""

from __future__ import annotations

from collections.abc import Mapping

# Names that pass through, exactly as spelled.
#
# Grouped by what needs them, because the next person to add one has to say which toolchain
# broke without it. Anything not named here does not reach the audited code.
PASSED_THROUGH: tuple[str, ...] = (
    # Every program on earth. Without PATH nothing runs at all.
    "PATH",
    # Where a toolchain keeps its caches and its downloaded packages: cargo, maven, npm,
    # bundler, nuget and rustup all resolve theirs under the home directory.
    "HOME", "USERPROFILE",
    # Scratch space. A test suite that cannot open a temporary file fails for a reason that
    # has nothing to do with the code under audit.
    "TMPDIR", "TMP", "TEMP",
    # Text encoding. A suite whose output is read back as text needs to agree with us about
    # what its bytes mean, and a missing locale turns accented output into a decode error.
    "LANG", "LC_ALL", "LC_CTYPE",
    # Who the process is. Some runners name the user in their output and some refuse without
    # one; neither is a credential.
    "USER", "LOGNAME",
    # Terminal shape. Absent, several runners pick a default width and their output wraps
    # differently between machines, which this instrument has already been bitten by once.
    "TERM", "COLUMNS",
    # Reaching the network at all, on a machine behind a proxy or with its own certificate
    # store. A proxy address is not a secret; a proxy PASSWORD would be, and is not here.
    "SSL_CERT_FILE", "SSL_CERT_DIR", "CURL_CA_BUNDLE", "REQUESTS_CA_BUNDLE",
    "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY",
    "http_proxy", "https_proxy", "no_proxy",
    # Where each toolchain lives, for the ones that cannot find themselves from PATH alone.
    # DOTNET_HOST_PATH and the CLI flags are the muxer's own layout: without them `dotnet
    # test` under the allowlist can find the binary and still not run a suite.
    "JAVA_HOME", "M2_HOME", "MAVEN_OPTS",
    # Where each OTHER JDK lives, by the convention a Java project uses when its build needs
    # more than one. pinpoint-apm/pinpoint's root pom runs the Maven enforcer with four
    # `requireEnvironmentVariable` rules and `<fail>true</fail>`, so every build command this
    # harness tried died at "Requires JAVA_8_HOME to be set" before compiling a line;
    # `<jdk.home>${env.JAVA_8_HOME}</jdk.home>` is then what it compiles with. Measured
    # 2026-11-12. Each name is a path to a toolchain, exactly like JAVA_HOME above, and
    # carries no credential. Spelled out rather than matched as a pattern, because this file
    # has no prefix list and the paragraph below says why.
    "JAVA_8_HOME", "JAVA_11_HOME", "JAVA_17_HOME", "JAVA_21_HOME",
    "JAVA_25_HOME", "JAVA_26_HOME",
    # Where Gradle keeps what it downloads. Absent from this list until 2026-11-11, so every
    # Gradle build the analyzer started ignored it and wrote to $HOME/.gradle: 17 GB on a root
    # filesystem that reached 92 per cent during one session while the data volume had 155 GB
    # free. It is a path to a cache, like GOCACHE and NUGET_PACKAGES below, and carries no
    # credential.
    "GRADLE_USER_HOME",
    # Where every other toolchain keeps what it downloads. HOME passes through two entries
    # above, so a tool whose own name is missing from this list does not fail: it falls back to
    # $HOME and writes there. On 2026-11-11 that fallback had put 154 GB of package caches on
    # bigvps's 394 GB root filesystem (pnpm 52 GB under .local/share, uv 18 GB, yarn 15 GB,
    # Gradle 17 GB, NuGet's HTTP cache 15 GB) while the 492 GB data volume held the checkouts.
    # Naming one more tool each time a volume fills is the shape that produced that, so the
    # fallback itself is redirected: XDG_CACHE_HOME moves yarn, pnpm's cache, pip, Cypress,
    # Electron, Playwright, Puppeteer and node's download cache in one name, and the four
    # tools below keep their caches outside it. Each is a path to a cache and carries no
    # credential.
    "XDG_CACHE_HOME",
    "UV_CACHE_DIR", "PIP_CACHE_DIR",
    "NUGET_HTTP_CACHE_PATH", "DOTNET_CLI_HOME",
    "PLAYWRIGHT_BROWSERS_PATH", "PUPPETEER_CACHE_DIR",
    "CYPRESS_CACHE_FOLDER", "ELECTRON_CACHE", "YARN_CACHE_FOLDER",
    # bun's install cache, which follows neither XDG_CACHE_HOME nor HOME: it wrote 100 MB to
    # ~/.bun/install/cache the first time this harness ran `bun install` (2026-11-12). It is
    # a path to a cache and carries no credential.
    "BUN_INSTALL_CACHE_DIR",
    # The two npm config names this needs, spelled exactly. The paragraph below refuses the
    # `NPM_CONFIG_*` namespace because a registry token hides inside it; an exact name is not
    # the namespace, and these two are the only way to tell npm and pnpm where to put a cache
    # and a store that would otherwise land under $HOME.
    "npm_config_cache", "npm_config_store_dir", "COREPACK_HOME",
    # The system temp folder, by the four names that ignore TMPDIR. The JVM reads
    # java.io.tmpdir, which arrives inside MAVEN_OPTS and GRADLE_OPTS above and below; Nx,
    # Node's compile cache and torch's inductor each read their own. Without these the suite
    # the analyzer starts writes to /tmp whatever TMPDIR says, which is how 8 GB landed on
    # bigvps's root volume by 2026-11-11.
    "GRADLE_OPTS", "NODE_COMPILE_CACHE", "NX_CACHE_DIRECTORY", "TORCHINDUCTOR_CACHE_DIR",
    # Whether MSBuild may leave its worker nodes running for the next build to reuse. The
    # driver sets it to 1, csharp_trace sets it on every command of its own, and it has to
    # survive this list or a suite the analyzer starts inherits the default and leaks nodes.
    # Counted on bigvps on 2026-11-11: 181 dotnet processes alive, 48 of them orphaned to
    # init, while 11 builds were in flight. It is a flag, not a path, and carries no
    # credential.
    "MSBUILDDISABLENODEREUSE",
    # The two names that stop `dotnet` printing its first-run welcome. Six lines of
    # documentation links go to stdout the first time a dotnet CLI home is used, and
    # `disclosure.tail` keeps the END of a tool's output: louthy/language-ext's refusal on
    # 2026-11-12 read "Use 'dotnet --help' to see available commands", which is the banner and
    # not the reason, and the reason had been pushed out of the tail by it. Neither carries a
    # credential; the second only declines to send usage data.
    "DOTNET_NOLOGO", "DOTNET_CLI_TELEMETRY_OPTOUT",
    # How many runs a repair pass asks L1.20 to make, when it is not the five the registered
    # definition asks for. Unset means five, so the authoritative panel is untouched; a repair
    # pass sets it to 1, because its only question is whether the suite executes and five runs
    # of it answer that no better than one. It has to survive this list, since the indicator
    # that reads it runs inside the analyzer. A small integer, and no credential.
    "PANEL_SEEDS",
    # Where the three services a suite may declare are listening, and the throwaway account
    # that reaches them. A database a project's own tests ask for is in the same class as a JDK
    # or a Node version: supplying it is this harness's side of the line, and withholding it
    # measures how much of a suite can run on an incomplete machine. khoj-ai/khoj published 0.5
    # per cent of its branches on 2026-11-12 because 176 of its tests wanted Postgres, every
    # module imported cleanly, and nothing was listening.
    #
    # A password is on this list, which nothing else here is, so it is worth saying what it is.
    # These three services hold nothing, listen on 127.0.0.1 only, and their accounts are
    # `postgres`/`postgres` and `root`/`mysql`, written down in the panel's own environment
    # disclosure. They are the credential the suite needs and the only one it can read: this
    # list is what keeps the auditor's own secrets away from the code being audited, and these
    # names were added to it deliberately rather than by opening a namespace.
    "POSTGRES_HOST", "POSTGRES_PORT", "POSTGRES_USER", "POSTGRES_PASSWORD",
    "PGHOST", "PGPORT", "PGUSER", "PGPASSWORD",
    "REDIS_HOST", "REDIS_PORT", "REDIS_URL",
    "MYSQL_HOST", "MYSQL_PORT", "MYSQL_USER", "MYSQL_PASSWORD",
    "GOROOT", "GOPATH", "GOCACHE", "GOMODCACHE",
    "CARGO_HOME", "RUSTUP_HOME", "RUSTUP_TOOLCHAIN",
    "DOTNET_ROOT", "DOTNET_HOST_PATH", "DOTNET_SKIP_FIRST_TIME_EXPERIENCE",
    "DOTNET_NOLOGO", "DOTNET_CLI_TELEMETRY_OPTOUT", "DOTNET_MULTILEVEL_LOOKUP",
    "NUGET_PACKAGES",
    "GEM_HOME", "GEM_PATH",
    "VIRTUAL_ENV",
    # The Android SDK, which a Gradle build locates by this name and by nothing else. Three
    # Java repositories and two C# ones in the Paper A panel refuse with "SDK location not
    # found. Define a valid SDK location with an ANDROID_HOME environment variable", and the
    # suite then never runs. Neither name carries a credential: each is a path to a toolchain,
    # exactly like JAVA_HOME above. ANDROID_SDK_ROOT is the newer spelling and both are still
    # read by current Gradle plugins, so a machine setting either one is honoured.
    "ANDROID_HOME", "ANDROID_SDK_ROOT",
    # The LLVM coverage tools, which Rust coverage needs by name on a machine whose rustup
    # component is not installed. Both are paths to programs.
    "LLVM_COV", "LLVM_PROFDATA",
    # Where Visual Studio keeps the C++ build targets, which MSBuild finds by this name and
    # by nothing else. files-community/Files ships a C++ project beside its C# ones, and the
    # dotnet CLI's MSBuild refuses it with MSB4278, naming Microsoft.Cpp.Default.props as
    # part of a Visual Studio component; the whole solution then builds nothing and the
    # coverage driver has no test project to instrument. A path to a toolchain, like
    # JAVA_HOME above, and no credential.
    "VCTargetsPath",
    # The version managers, which resolve which runtime a repository asked for. The whole
    # directory-insensitivity claim rests on these being reachable.
    "PYENV_ROOT", "RBENV_ROOT", "JENV_ROOT", "ASDF_DIR", "ASDF_DATA_DIR", "MISE_DATA_DIR",
    # Windows cannot start a process without these. A cross-built binary that stripped them
    # would run nothing at all and report it as the project's fault.
    "SYSTEMROOT", "SystemRoot", "COMSPEC", "ComSpec", "PATHEXT",
    "APPDATA", "LOCALAPPDATA", "ProgramData", "ProgramFiles", "ProgramFiles(x86)",
    "WINDIR", "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE",
)

# There is no prefix list, and its absence is the decision rather than an omission.
#
# `NPM_CONFIG_*` and `BUNDLE_*` look like infrastructure and are the two places a private
# registry's token is spelled: `NPM_CONFIG__AUTH` and `BUNDLE_GEMS__EXAMPLE__COM` are both
# credentials wearing a toolchain's prefix. Allowing the namespace would have let exactly the
# secrets this exists to stop through the one door that looked safe. The harnesses do not
# install dependencies during an audit, so they do not need either.


def child_environment(parent: Mapping[str, str], extra: Mapping[str, str]) -> dict[str, str]:
    """The environment one untrusted run gets: the allowed names, then the caller's own.

    `extra` wins, and it is the caller's deliberate word: the coverage harnesses set
    COVERAGE_FILE and the Java one pins a JDK. A caller naming something the list withholds is
    choosing to hand it over for this one run, which is a different act from every secret on
    the machine leaking by default.

    Both arguments are required. A default parent would read the process environment from
    inside a function whose whole purpose is to decide what escapes it, and a default extra
    would let a caller that forgot to pass its own settings look like one that had none."""
    allowed = {name: parent[name] for name in PASSED_THROUGH if name in parent}
    return {**allowed, **extra}


def withheld(parent: Mapping[str, str]) -> list[str]:
    """The names this machine carries that an audited suite will not see.

    Read by nothing that decides anything. It exists so a run can say how much it withheld
    without printing what it withheld, and so a person can check the list against their own
    shell rather than against this file."""
    return sorted(name for name in parent if name not in PASSED_THROUGH)
