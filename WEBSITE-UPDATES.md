# Website Updates

Pending changes to the Open Honest and Slop Audit web pages. Each entry records the decision behind the change, so whoever builds it does not have to rediscover the reasoning.

## Timed comprehension test page

Bead: `slop-audit-acxh`. Agreed 2026-11-21, revised 2026-11-22 to match amendment v3 §5.

A public page that times a participant answering questions about one specimen. A participant is a person we recruit; a reader is whoever reads our documents. The page serves two measures.

**Comprehension time.** The participant sees one specimen and never sees the task specification. The page gives them a Gherkin scenario's inputs and asks what the code returns, five scenarios per specimen. Each task has several fixed sets of five scenario positions, and the page assigns a participant one set at random and uses that set across both specimens in their pair. The sets and the assignment rule live in `question-sets-COMMITTED.md` in the paper directory, which amendment v3 §5 commits to by hash and which stays unpublished until the paper.

Each question offers five answers and the participant picks one. The correct answer is this scenario's expected output. The four wrong answers are expected outputs of other scenarios, drawn from the same task where it holds five distinct outputs and from other tasks where it does not. Nobody writes an answer or a distractor by hand, and scoring is string equality against the option chosen.

The participant is never told what type the code returns, so a task whose output is a boolean still offers five answers. Knowing the return type is part of what reading the code buys, which is the thing being measured. Guessing one question right runs at one in five, and guessing all five at one in 3,125.

**Fault localization.** A mutation operator seeds one defect, kept only when it makes the suite fail. The participant sees the specimen and the name of the failing test, then names the line they believe is wrong. Time to a correct line is the measurement.

For both measures, a fast wrong answer scores as a failure rather than as speed.

**Turnstile gates the page, and the challenge runs before the clock starts.** The page is public, so a script can otherwise fill the dataset. Cloudflare Turnstile is the house standard, because every domain already runs Cloudflare in front of a Render origin. The widget sits on entry, before the first specimen appears, and a challenge that fired mid-task would add its own seconds to the measurement. Verification is server-side through siteverify, and a session with no successful verification is discarded rather than scored.

**The pause button must blank the code panel.** Pressing pause stops the clock and replaces the code with an empty panel; pressing resume restores the code and restarts the clock. A pause that only stops the clock lets a participant keep reading and submit a correct answer in eleven seconds, which destroys the measurement. Pausing then costs the participant nothing and buys them nothing.

The browser's visibility event handles the case where a participant switches tabs without pressing pause. The page stops the clock and records how long they were away.

Scroll position and keypresses log alongside the time, so a correct answer in four seconds with no scrolling reads as a guess rather than as the fastest read.

**Participants come back and compare themselves.** After both specimens in a pair are complete, and not before, the page shows the participant their own time against one overall average across all specimens. It never splits that average by P1 against P5, because a participant who learns which shape is slower carries the hypothesis into their next reading.

A participant who returns gets task pairs they have not seen. Amendment v3 §5 averages all of one participant's differences into one number, so returning raises the study's power without inflating the count of participants.

Participants choose which languages they review in, and a participant may choose more than one. Once the paper is published, the page shows every participant the raw results and a link to it.

**Challenge a friend.** The page offers a participant a link that challenges someone else on the same task.

The link carries no code and no scenario. It points at the page, and the friend is served the task and the two specimens when they arrive, exactly as any participant is.

The friend is assigned a set by the same random draw as anyone else, so the challenger cannot know whether the five answers they gave fit the questions their friend is asked.

The share text is composed by the page and names no setting. A participant writing their own text could say "I read this class hierarchy in 40 seconds", which tells the friend which shape is which before they start.

**The share screen says so plainly.** It tells the participant that questions come from several fixed sets, that the set is assigned at random, and that we cannot tell them whether their friend will get the same set they got. We say it rather than relying on it, because a participant who does not know will try to help their friend. The screen never says how many sets exist, and the page never shows a participant any set but their own.

The leaderboard carries the same notice, so nobody believes that coaching moves a rank.

**The leaderboard is opt-in and the handle comes from GitHub.** A participant who wants a place on the public leaderboard signs in with GitHub, and the page takes the handle from that account. A text box would let anyone type a stranger's handle, and we would publish that stranger's name beside a reading-speed figure they never agreed to. Signing in is the only step that needs an account, and a participant who skips it still reviews and still sees their own comparison.

The ranking is time to a correct answer, so only a session with every question answered correctly is ranked. A wrong answer is already a failure, which is what stops the leaderboard from rewarding a fast guess.

The public board shows the top ten and nothing else. Everyone else sees their own rank privately, because a full ranked list would publish the slowest participants by name. Before the paper is published the board ranks on time across all specimens and never splits by P1 against P5, which is the same rule as the private comparison.

The GitHub handle is a display name and never an identity. Returning still runs on the random browser token, so a participant who signs out or signs in later keeps the same reviewing history. Opting in changes no analysis, and the 34 usable participants per language include everyone who never opted in.

Returning needs a random token in the participant's browser and a record on the server, with no personal data. A cleared browser creates a second identity and a shared device merges two participants, and both are recorded as limits.

The page counts usable sessions per language and stops a language at 34, which is amendment v3 §5's stopping rule. A session is usable when Turnstile verified it, the participant answered all five questions on both specimens, and the participant stayed inside the away-gap limit. A wrong answer is still a usable session.

Two choices still open:

- Which site hosts the page. The Slop Audit site fits the measurement paper, while honestcode.software carries more traffic.
- Whether a session with a long away-gap gets discarded, or keeps its time with the gap subtracted. The rule has to be written down before anyone takes the test.

## The Slop Audit page should say that the audit serves two purposes

Raised 2026-11-21.

Some dimensions exist because an auditor demands them, such as the container check and the pre-commit hook check, which SOC 2 and the other frameworks require whether or not they predict anything about code quality. Other dimensions exist because we propose them as objective measures of finished code, such as L1.18. The page states neither purpose today, and a reader who sees one letter grade cannot tell which kind of dimension produced it.

`spec/04-compliance-frameworks.md` maps the dimensions onto SOC 2, NIST SP 800-53, OSFI B-13, OWASP ASVS and ISO/IEC 25010. `spec/related-work.md` argues the instrument's novelty against ISO/IEC 5055, Sigrid and SonarQube. Neither file opens by naming the split.

The same statement belongs in section 1 of the spec, in the README, and on the card itself.

## Credit for floorplan

Raised 2026-11-20. Issue filed at <https://github.com/haydenschmitty/floorplan/issues/142>.

Any repository map the audit renders from floorplan's `graph.json` carries a visible "maps powered by floorplan" credit, linking to Hayden Smith's repository. floorplan is MIT licensed.
