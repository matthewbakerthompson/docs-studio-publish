"""Subprocess helpers shared by the publish package and the build scripts.

Every external binary this repo drives (pandoc, the PDF engine, git, node) is a
console application, as is the nested `sys.executable` build invocation. On
Windows each `subprocess.run` of a console application allocates a new console,
so a visible window flashes on screen -- several times per build, because
document conversion runs pandoc once per output format. `CREATE_NO_WINDOW`
suppresses that window.

The flag only affects console allocation: stdin/stdout/stderr redirection,
`capture_output`, and exit codes are unchanged. It is a Windows-only flag and
raises elsewhere, hence the platform guard.

What the flag does *not* do is worth stating, because it decides how much this
module can be relied on.

It suppresses the window, not the console. The child still gets a console, with
a `conhost.exe` behind it and no window attached, and its own children inherit
that console rather than allocating one. So a grandchild console application --
`cmd.exe` from an npm batch shim, the `taskkill.exe` a headless browser uses to
tear itself down -- is windowless too, by inheritance rather than by a flag
anyone set. Measured with `scripts/tools/diagnose_console_windows.py`: a full
`--with-pandoc` build spawns ten `cmd.exe` processes and shows no console
window.

Inheritance is a weaker guarantee than a flag, since it holds only while every
intermediate process leaves console handles alone, and one of them is pandoc.
That is why callers unwrap npm shims to a direct `node` invocation
(`toolchain.resolve_launch_argv`) instead of trusting it: a `cmd.exe` that never
starts cannot inherit the wrong console.

It also says nothing about GUI windows. `CREATE_NO_WINDOW` governs consoles, so
a child that opens a real window opens it regardless. The Chromium the PDF
engine drives runs in headless mode and creates none -- verified, not assumed --
but if it ever stopped doing so, no flag here would hide it.
"""

from __future__ import annotations

import subprocess
import sys
from typing import Any, Dict

if sys.platform == "win32":
    NO_WINDOW_KWARGS: Dict[str, Any] = {"creationflags": subprocess.CREATE_NO_WINDOW}
else:
    NO_WINDOW_KWARGS = {}


def run_hidden(command: Any, **kwargs: Any) -> "subprocess.CompletedProcess[Any]":
    """`subprocess.run` that does not flash a console window on Windows.

    Accepts and forwards every `subprocess.run` keyword unchanged; an explicit
    `creationflags` from the caller wins.
    """
    for key, value in NO_WINDOW_KWARGS.items():
        kwargs.setdefault(key, value)
    return subprocess.run(command, **kwargs)
