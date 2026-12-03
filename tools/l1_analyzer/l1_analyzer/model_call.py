"""The package's one construction of the generation model client.

Two callers carried the same preamble: read the key, import the SDK, construct a client,
swallow every failure so an unusable reply never becomes a false proof. Two copies of a
refusal is two places for it to drift, and they had already drifted on the token limit.
What differs between the callers is the tail alone, so the call is one function and the
parsing belongs to whoever asked.

THE REFUSAL NAMES ITSELF, and the first version did not. It returned None for all four
ways of not answering, so the sweep folded them into one bucket and printed "the model
returned nothing usable". That sentence was false on 2026-08-19: `anthropic` is an
optional extra and was not installed, so no request was ever made, and the first live
sweep reports a model declining twice when no model was asked once.

The four are not interchangeable to a reader. No key is a thing you fix in a file. No SDK
is one command. A raised request is the network or the account. Only the fourth is a fact
about the model.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Iterable
from typing import Protocol, TypedDict, cast

MODEL = "claude-sonnet-5"

NO_KEY = "no-key"
NO_SDK = "no-sdk"
CALL_FAILED = "call-failed"
DECLINED = "declined"
ANSWERED = ""

# One sentence per reason, each naming the next move. A code with no sentence reaches a
# report as a bare token, which is how a reader ends up guessing at a refusal.
WHY = {
    NO_KEY: "no ANTHROPIC_API_KEY was set, so no request was made",
    NO_SDK: "the anthropic SDK is not installed, so no request was made: it is an optional "
            "extra, installed with `uv sync --extra prove`",
    CALL_FAILED: "the request to the model failed, so no reply was received",
    DECLINED: "the model replied with nothing usable",
    ANSWERED: "the model replied",
}


# How much of a failure's own words to keep. Enough to name a context-window overflow or a
# rate limit; short enough that a sweep's record stays readable.
CAUSE_LIMIT = 300


class ModelReply(TypedDict):
    """A reply, or the named reason there is none.

    `text` is None whenever `reason` is set, and `reason` is empty when text arrived.
    `cause` carries the exception's type and message, and ONLY for a failed request: no key
    and no SDK are decisions about this machine rather than failures of a request, and a
    cause on either would invent an interaction that never happened.

    Swallowing the exception is right, because an unusable reply must never become a false
    proof. Not recording it was not. The first real live run reported a failed request five
    times with no way to tell whether it was the key, a rate limit, a payload over the
    context window, a dropped connection or a wrong model name."""
    text: str | None
    reason: str
    cause: str


# What makes a client. Asked for rather than reached for: `_prove_one` learned this first
# and says so at its own site, `prove_hazard` learned it second, and this module reaching
# for a module-level import was the third appearance. Eight tests had to overwrite that
# name to exercise a missing SDK, a raised request or a thinking-block reply, which is a
# test asserting against its own fixture.
class Block(Protocol):
    """One content block, as this module needs it: something that may carry text.

    A thinking-capable model puts a block with no text first, so `text` is read through
    getattr and this says only that a block may or may not have one."""


class Messages(Protocol):
    """The one call this module makes on a client.

    The SDK refuses a non-streaming request whose allowance suggests it may run longer
    than ten minutes, so every request is streamed and `create` is never reached for."""

    def stream(self, **arguments: object) -> Streamed: ...


class Streamed(Protocol):
    """What `stream` hands back: a context manager over a reply still arriving."""

    def __enter__(self) -> Assembling: ...
    def __exit__(self, *details: object) -> None: ...


class Assembling(Protocol):
    """The reply while it arrives, read once at the end.

    Nothing here consumes the stream event by event. The whole message is assembled before
    anything reads it, so every caller sees one reply and knows nothing about how it
    arrived."""

    def get_final_message(self) -> Reply: ...


class Reply(Protocol):
    """The one field this module reads off a reply."""

    content: list[Block]


class Client(Protocol):
    """The one attribute this module reaches for on a constructed client."""

    messages: Messages


class Constructor(Protocol):
    """What a maker hands back: something that builds a client from a key.

    Written out because the SDK is an optional third-party import and carries no types this
    module can see. Saying what is REQUIRED of it is the whole of what can be checked here,
    and it is more than `object`, which is what stood in for it: three attribute reads and
    one call, none of them described."""

    def __call__(self, *, api_key: str) -> Client: ...


SdkMaker = Callable[[], Constructor | None]


def anthropic_sdk() -> Constructor | None:
    """The Anthropic constructor, or nothing when the optional extra is not installed.

    The production maker, named at each of the two callers that mean to spend money, the
    way cli.py names the real generator and the real stress runner. The absence is a value
    this module can report rather than an exception it has to catch beside every other
    failure."""
    try:
        from anthropic import Anthropic
    except ImportError:
        return None
    # Cast, and it is the honest word for what is happening. The Protocol above says what
    # this module requires of a client and the checker cannot prove the SDK meets it: the
    # SDK's `stream` is a stack of typed overloads rather than a method taking arbitrary
    # keywords, so nothing structural can match it without describing every overload here.
    # What is asserted is exactly the four lines above, and the three test doubles satisfy
    # them without a cast, which is where the requirement is actually checked.
    return cast(Constructor, Anthropic)


def model_available(sdk: SdkMaker) -> bool:
    """Whether a generation model can be called: a key is present AND the SDK is installed.

    Both halves, because either one missing means no request goes out. The key alone was
    the old test, which is why a sweep with a key and no SDK reported a live run."""
    return unavailable_reason(sdk) == ANSWERED


def unavailable_reason(sdk: SdkMaker) -> str:
    """Why no model can be called, or the empty string when one can.

    NO_KEY and NO_SDK are different repairs and must not share a sentence. A sweep that
    said "needs ANTHROPIC_API_KEY" to a machine that had one and lacked the optional extra
    sent its reader to the wrong file."""
    if not os.getenv("ANTHROPIC_API_KEY"):
        return NO_KEY
    if sdk() is None:
        return NO_SDK
    return ANSWERED




def _first_text(blocks: Iterable[Block] | None) -> str | None:
    """The first content block that carries text, or nothing.

    `content[0].text` assumed the first block IS text. It is not: a thinking-capable model
    puts a ThinkingBlock first, so every call raised AttributeError and was swallowed as a
    failed request. A short probe against the same key and model succeeded, because it
    asked a question that produced no thinking block, which is why the failure read as a
    configuration problem and was not."""
    for block in blocks or ():
        text = getattr(block, "text", None)
        if text is not None:
            return str(text)
    return None


def call(system: str, user: str, max_tokens: int, sdk: SdkMaker) -> ModelReply:
    """One model call: the reply text, or the named reason there is none.

    The key stays environment and is read here, because its absence is a fact about the
    machine and there is nothing to inject. It is read FIRST, so no key means the maker is
    never even asked."""
    if not os.getenv("ANTHROPIC_API_KEY"):
        return {"text": None, "reason": NO_KEY, "cause": ""}
    client = sdk()
    if client is None:
        return {"text": None, "reason": NO_SDK, "cause": ""}
    try:
        # Streamed, always. The SDK refuses a non-streaming request whose expected duration
        # crosses ten minutes and decides that from `max_tokens` rather than from what
        # actually happens, so a request that would have returned in seconds is refused
        # before it is sent: "Streaming is required for operations that may take longer than
        # 10 minutes." Met on 2026-09-06, three hours after the ask was batched: a pack asks
        # for room for one answer per gap and that allowance alone trips the guard.
        #
        # One way of asking rather than two. A second path taken only above a threshold is a
        # second thing to keep working, and the threshold is the SDK's to move rather than
        # ours to track.
        #
        # The whole message is assembled before anything reads it, so every caller sees one
        # string and knows nothing about how it arrived.
        with client(api_key=os.environ["ANTHROPIC_API_KEY"]).messages.stream(
            model=MODEL, max_tokens=max_tokens,
            system=system, messages=[{"role": "user", "content": user}],
        ) as stream:
            response = stream.get_final_message()
        text = _first_text(response.content)
        if text is None:
            # It arrived and held nothing sayable. That is the model declining, not a
            # failed request: calling it a failure sends a reader to the network for a
            # thing the model did.
            return {"text": None, "reason": DECLINED, "cause": ""}
        return {"text": text, "reason": ANSWERED, "cause": ""}
    except Exception as failure:  # noqa: BLE001 - any failure yields no proof, never a false claim
        return {"text": None, "reason": CALL_FAILED,
                "cause": f"{type(failure).__name__}: {failure}"[:CAUSE_LIMIT]}
