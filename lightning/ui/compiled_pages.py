"""The phone keeps its page templates compiled between starts.

Compiling them is a third of a page's first opening, and on a phone it was seconds after every start: Android closes the
app often, so most tabs a person opens are a first opening. The compiled code is the app's own, kept in the app's private
storage beside its extracted Python, and one build never reads another's. No record or figure is in it."""
from __future__ import annotations

import hashlib
import logging
import re
import shutil
import threading
import time
from pathlib import Path

import jinja2
from jinja2 import Environment, FileSystemBytecodeCache

LOG = logging.getLogger("lightning")
MAIN = ("phone/home.html", "phone/birdview/expenses.html", "phone/planning/plan.html", "phone/money.html",
        "phone/investments/index.html")
_NAMED = re.compile(r"""["']([\w/.-]+\.html)["']""")


def keep(env: Environment, root: str | Path, build: str) -> None:
    """Read and write compiled templates in `root`, apart for each build of the app; an older build's are deleted."""
    root = Path(root)
    folder = root / hashlib.sha256(f"{build} {jinja2.__version__}".encode()).hexdigest()[:16]  # not money: a path
    try:
        for old in root.iterdir() if root.is_dir() else ():
            if old != folder:
                shutil.rmtree(old, ignore_errors=True)
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as exc:   # no space: templates are compiled at each start, as before
        LOG.warning("compiled pages are not kept: %s", type(exc).__name__)
        return
    env.bytecode_cache = FileSystemBytecodeCache(str(folder))


def warm(env: Environment, names=MAIN) -> int:
    """Load the main tabs' templates and all they include; returns how many. A name that is not a template is skipped."""
    waiting, seen = list(names), set()
    while waiting:
        name = waiting.pop()
        if name in seen:
            continue
        seen.add(name)
        try:
            source = env.loader.get_source(env, name)[0]
            env.get_template(name)
        except jinja2.TemplateError:
            seen.discard(name)
            continue
        waiting.extend(found for found in _NAMED.findall(source) if found not in seen)
        time.sleep(.002)   # the page someone is waiting for goes first
    return len(seen)


def warm_behind(env: Environment) -> threading.Thread:
    """`warm` in a thread of its own, while the person is still signing in."""
    thread = threading.Thread(target=warm, args=(env,), name="lightning-pages", daemon=True)
    thread.start()
    return thread
