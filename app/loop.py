"""The agent loop: look, decide, act, start again.

It is only used in two cases, because each turn costs a model call:
  - the request has a condition ("if Atlas is not running, start it");
  - a file was not found where it was expected.

The initial plan is the authorization. At each turn the model picks a read, a step of that plan or the
end, and the response format leaves it nothing else: what it reads along the way cannot make it do an
action the request did not contain.
"""
import re

import brain
import reflex
import tools

ROUNDS = 6
IF = re.compile(r"\b(?:si(?! (?:tu peux|tu veux|possible|ca te va))|s ils? (?!te plait|vous plait)|sinon|sauf si|selon|au cas ou|a moins que|"
                r"if(?! (?:you can|you want|you like|you d like|you don t mind|possible|that s ok|that s okay|it s ok|it s okay))|"
                r"unless|otherwise|or else|in case|depending on)\b")
FIND = ("open_file", "move", "rename")  # what can fail for not knowing where the file is


def reads(step):
    return tools.TOOLS[step["action"]].reads


def conditional(said, steps):
    """A condition, and at least one action that depends on it. "Tell me if…" is only a question."""
    return bool(IF.search(reflex.flat(said))) and not all(reads(s) for s in steps)


def lost(step, text):
    return step["action"] in FIND and not step.get("file") and "No file found" in text


def key(step):
    return tuple(sorted((k, str(v)) for k, v in step.items() if v not in ("", False, None) and k not in ("file", "paths")))


def planned(step, allowed, retry=False):
    """The plan step the model picked, with all its fields (the day of a file included)."""
    free = ("source", "query") if retry else ()
    for original in allowed:
        if all(original.get(k, "") == v for k, v in step.items() if k not in free and v not in ("", None)):
            return {**original, **{k: step[k] for k in free if k in step}}
    return None


def pursue(said, allowed, run, context="", trace=(), decide=None, retry=False):
    """Returns (succeeded, replies, steps done, step to confirm).

    allowed: the plan steps still possible. run(step) -> (succeeded, text).
    retry: the step failed for lack of a file; it may run again with another folder.
    """
    decide = decide or brain.decide
    trace, done, replies, seen, ok = list(trace), [], [], set(), True
    allowed = [dict(s) for s in allowed]
    for turn in range(ROUNDS):
        # Before the first result, it may only look.
        choices = allowed if trace else []
        step = decide(said, trace, choices, context, retry)
        if step is None:
            break
        if not reads(step):
            step = planned(step, choices, retry)
            if step is None:  # not in the plan: not done
                break
        if key(step) in seen:  # going round in circles
            break
        seen.add(key(step))
        question = tools.TOOLS[step["action"]].confirm
        question = question(step) if question else None
        if question:
            return True, replies + [question], done, step
        ok, text = run(step)
        trace.append((step, ok, text))
        done.append(step)
        if not reads(step):
            replies.append(text)
            if ok:
                allowed = [s for s in allowed if s["action"] != step["action"] or s.get("target") != step.get("target")]
                if retry or not allowed:
                    break
            elif not lost(step, text):
                break  # a real failure: stop and say so
    else:
        ok = bool(replies) and ok
    if not replies and trace:  # nothing to do: say what was seen
        replies = [trace[-1][2]]
    return ok, replies, done, None
