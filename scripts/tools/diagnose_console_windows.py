"""Observe a build's process tree and report any window that becomes visible.

`CREATE_NO_WINDOW` is only a claim about the processes this repository launches
directly. A console that flashes during a build may belong to a grandchild --
pandoc spawning a PDF engine, an npm `.cmd` shim spawning `cmd.exe`, a headless
browser that is not actually headless -- and none of those are visible in the
code that sets the flag. This tool answers the question by measurement instead:
run the build, poll the OS, and name every process that appeared and every
top-level window that became visible while it ran.

Two facts are collected, because they are different questions:

  * The process tree. `cmd.exe` in the tree is a defect even when its window is
    suppressed, since suppression depends on flags inherited through a process
    we do not control. A fix that removes it is stronger than one that hides it.
  * Newly visible top-level windows. A console window is not owned by the
    console application; it belongs to `conhost.exe` or to the terminal host,
    which is why this reports any new window rather than only windows belonging
    to descendants.

Windows-only, and deliberately not imported by the build: it is a diagnostic.

Usage:
    python scripts/tools/diagnose_console_windows.py -- <command> [args...]
    python scripts/tools/diagnose_console_windows.py --build --with-pandoc
"""

from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes as wt
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Dict, List, Set, Tuple

REPO_ROOT = Path(__file__).resolve().parents[2]

TH32CS_SNAPPROCESS = 0x00000002
MAX_PATH = 260

GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
WS_EX_LAYERED = 0x00080000
DWMWA_CLOAKED = 14

SM_XVIRTUALSCREEN, SM_YVIRTUALSCREEN = 76, 77
SM_CXVIRTUALSCREEN, SM_CYVIRTUALSCREEN = 78, 79

# Window classes that host a console. A console application that allocates a
# console does not own the window itself, so these are the names to watch for.
CONSOLE_WINDOW_CLASSES = {
    "ConsoleWindowClass",
    "PseudoConsoleWindow",
    "CASCADIA_HOSTING_WINDOW_CLASS",
    "CASCADIA_ISLAND_WINDOW_CLASS",
}


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wt.DWORD),
        ("cntUsage", wt.DWORD),
        ("th32ProcessID", wt.DWORD),
        ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
        ("th32ModuleID", wt.DWORD),
        ("cntThreads", wt.DWORD),
        ("th32ParentProcessID", wt.DWORD),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", wt.DWORD),
        ("szExeFile", wt.WCHAR * MAX_PATH),
    ]


def _api():
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    return kernel32, user32


def process_snapshot() -> Dict[int, Tuple[str, int]]:
    """Map every running pid to (image name, parent pid)."""
    kernel32, _ = _api()
    handle = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if handle == -1:
        raise ctypes.WinError(ctypes.get_last_error())
    processes: Dict[int, Tuple[str, int]] = {}
    entry = PROCESSENTRY32W()
    entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
    try:
        if not kernel32.Process32FirstW(handle, ctypes.byref(entry)):
            return processes
        while True:
            processes[int(entry.th32ProcessID)] = (
                entry.szExeFile,
                int(entry.th32ParentProcessID),
            )
            if not kernel32.Process32NextW(handle, ctypes.byref(entry)):
                break
    finally:
        kernel32.CloseHandle(handle)
    return processes


def _screen_bounds() -> Tuple[int, int, int, int]:
    _, user32 = _api()
    left = user32.GetSystemMetrics(SM_XVIRTUALSCREEN)
    top = user32.GetSystemMetrics(SM_YVIRTUALSCREEN)
    return left, top, left + user32.GetSystemMetrics(SM_CXVIRTUALSCREEN), top + user32.GetSystemMetrics(
        SM_CYVIRTUALSCREEN
    )


def image_path(pid: int) -> str:
    """The full executable path behind a pid, or "" when it cannot be read.

    The image name alone cannot settle who owns a window: the headless Chromium
    the PDF engine drives and the Chrome a developer has open are both
    `chrome.exe`, and only the path distinguishes them.
    """
    kernel32, _ = _api()
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        size = wt.DWORD(1024)
        buffer = ctypes.create_unicode_buffer(size.value)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return buffer.value
        return ""
    finally:
        kernel32.CloseHandle(handle)


def _is_cloaked(hwnd: int) -> bool:
    """Whether DWM is compositing the window away -- visible flag, no pixels.

    `IsWindowVisible` is a style bit, not a statement about the screen. A
    headless browser sets it on a window that DWM never composites, so without
    this check a window that no one can see reads as a flash.
    """
    try:
        dwmapi = ctypes.WinDLL("dwmapi")
    except OSError:  # pragma: no cover - dwmapi is present on every supported build
        return False
    cloaked = wt.DWORD()
    result = dwmapi.DwmGetWindowAttribute(
        wt.HWND(hwnd), wt.DWORD(DWMWA_CLOAKED), ctypes.byref(cloaked), ctypes.sizeof(cloaked)
    )
    return result == 0 and bool(cloaked.value)


def visible_windows() -> List[Dict[str, object]]:
    """Every top-level window carrying the visible style, with what it looks like."""
    _, user32 = _api()
    bounds = _screen_bounds()
    found: List[Dict[str, object]] = []
    callback_type = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

    def callback(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        cls = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, cls, 256)
        title = ctypes.create_unicode_buffer(512)
        user32.GetWindowTextW(hwnd, title, 512)
        pid = wt.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        rect = wt.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        ex_style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        width, height = rect.right - rect.left, rect.bottom - rect.top
        on_screen = (
            width > 0
            and height > 0
            and rect.right > bounds[0]
            and rect.bottom > bounds[1]
            and rect.left < bounds[2]
            and rect.top < bounds[3]
        )
        found.append(
            {
                "hwnd": int(hwnd),
                "pid": int(pid.value),
                "class": cls.value,
                "title": title.value,
                "rect": [rect.left, rect.top, rect.right, rect.bottom],
                "size": [width, height],
                "cloaked": _is_cloaked(int(hwnd)),
                "within_screen_bounds": bool(on_screen),
                "tool_window": bool(ex_style & WS_EX_TOOLWINDOW),
                "no_activate": bool(ex_style & WS_EX_NOACTIVATE),
                "layered": bool(ex_style & WS_EX_LAYERED),
            }
        )
        return True

    user32.EnumWindows(callback_type(callback), 0)
    return found


def descendants(tree: Dict[int, Tuple[str, int]], root: int) -> Set[int]:
    """Pids whose parent chain reaches `root`."""
    children: Dict[int, List[int]] = {}
    for pid, (_name, ppid) in tree.items():
        children.setdefault(ppid, []).append(pid)
    seen: Set[int] = set()
    stack = [root]
    while stack:
        current = stack.pop()
        for child in children.get(current, ()):
            if child not in seen:
                seen.add(child)
                stack.append(child)
    return seen


def monitor(command: List[str], *, interval: float, log_path: Path) -> Dict[str, object]:
    baseline_windows = {window["hwnd"] for window in visible_windows()}
    names: Dict[int, str] = {pid: name for pid, (name, _ppid) in process_snapshot().items()}
    # Windows reuses pids quickly, so a parent map read from one snapshot can
    # attribute an unrelated long-running process to this tree if it happens to
    # point at a recycled pid. Anything already running is therefore never a
    # descendant, whatever its parent id says.
    preexisting = set(names)

    # Launched with no creation flags at all, so the child inherits this
    # process's console exactly as it does when a developer runs it from a
    # terminal. Suppressing the window here would measure the tool, not the
    # build.
    with log_path.open("w", encoding="utf-8", errors="replace") as log:
        started = time.time()
        proc = subprocess.Popen(command, cwd=str(REPO_ROOT), stdout=log, stderr=subprocess.STDOUT)

        tree_processes: Dict[int, str] = {}
        parents: Dict[str, Set[str]] = {}
        new_windows: Dict[int, Dict[str, object]] = {}

        while proc.poll() is None:
            now = round(time.time() - started, 2)
            snapshot = process_snapshot()
            for pid, (name, _ppid) in snapshot.items():
                names.setdefault(pid, name)
            for pid in descendants(snapshot, proc.pid) - preexisting:
                name, ppid = snapshot[pid]
                if pid not in tree_processes:
                    tree_processes[pid] = name
                    parents.setdefault(name, set()).add(names.get(ppid, f"pid {ppid}"))
            for window in visible_windows():
                hwnd = window["hwnd"]
                if hwnd in baseline_windows:
                    continue
                if hwnd in new_windows:
                    new_windows[hwnd]["last_seen"] = now
                    continue
                window["process"] = names.get(window["pid"], "unknown")
                window["image"] = image_path(window["pid"])
                window["in_this_tree"] = window["pid"] in tree_processes
                window["console_class"] = window["class"] in CONSOLE_WINDOW_CLASSES
                # Pixels on a monitor that DWM is compositing. A tool window is
                # deliberately not excluded: it is absent from the taskbar and
                # from alt-tab, which does not stop it being drawn, and treating
                # it as invisible would hide the one thing worth finding.
                window["on_screen"] = bool(
                    window["within_screen_bounds"] and not window["cloaked"]
                )
                window["first_seen"] = now
                window["last_seen"] = now
                new_windows[hwnd] = window
            time.sleep(interval)

        elapsed = time.time() - started

    counts: Dict[str, int] = {}
    for name in tree_processes.values():
        counts[name] = counts.get(name, 0) + 1

    return {
        "command": command,
        "returncode": proc.returncode,
        "elapsed_seconds": round(elapsed, 1),
        "poll_interval_seconds": interval,
        "process_counts": dict(sorted(counts.items())),
        "process_parents": {name: sorted(seen) for name, seen in sorted(parents.items())},
        "new_visible_windows": sorted(new_windows.values(), key=lambda w: w["first_seen"]),
        "log": str(log_path),
    }


def main(argv: List[str] | None = None) -> int:
    if sys.platform != "win32":
        print("This diagnostic measures Windows console allocation; nothing to do here.")
        return 0

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--build",
        action="store_true",
        help="Monitor the single-source build; remaining arguments go to it",
    )
    parser.add_argument("--interval", type=float, default=0.04, help="Poll interval in seconds")
    parser.add_argument("--log", type=Path, default=REPO_ROOT / "artifacts/console_diagnostic.log")
    parser.add_argument("--json", type=Path, default=None, help="Write the record here as JSON")
    # Unknown arguments are the monitored command's, not this tool's, so they are
    # collected rather than rejected: `--with-pandoc` belongs to the build.
    args, rest = parser.parse_known_args(argv)

    rest = [a for a in rest if a != "--"]
    if args.build:
        command = [sys.executable, str(REPO_ROOT / "scripts/build_single_source_doc_system.py"), *rest]
    elif rest:
        command = rest
    else:
        parser.error("give --build or a command to run")

    args.log.parent.mkdir(parents=True, exist_ok=True)
    record = monitor(command, interval=args.interval, log_path=args.log)

    print(f"command      : {' '.join(record['command'])}")
    print(f"returncode   : {record['returncode']}  ({record['elapsed_seconds']}s)")
    print("process tree :")
    for name, count in record["process_counts"].items():
        spawned_by = ", ".join(record["process_parents"].get(name, ["?"]))
        print(f"    {count:3d} x {name:28s} spawned by {spawned_by}")
    windows = record["new_visible_windows"]
    if not windows:
        print("windows      : nothing became visible while the command ran")
    else:
        on_screen = [w for w in windows if w["on_screen"]]
        consoles = [w for w in windows if w["console_class"]]
        print(
            f"windows      : {len(windows)} gained the visible style; "
            f"{len(on_screen)} had pixels on screen; {len(consoles)} were consoles"
        )
        for window in windows:
            kind = "CONSOLE" if window["console_class"] else "window"
            state = "ON SCREEN" if window["on_screen"] else "not drawn"
            reason = []
            if window["cloaked"]:
                reason.append("cloaked by DWM")
            if not window["within_screen_bounds"]:
                reason.append(f"off-screen rect {window['rect']}")
            if window["tool_window"]:
                reason.append("tool window")
            owner = "this build" if window["in_this_tree"] else "NOT this build"
            print(
                f"    [{kind:7s}] {state:9s} t+{window['first_seen']:.2f}..{window['last_seen']:.2f}s "
                f"{window['process']:14s} ({owner}) class={window['class']!r} "
                f"rect={window['rect']} size={window['size']} title={window['title']!r}"
                + (f"  <- {'; '.join(reason)}" if reason else "")
            )
            if window["image"]:
                print(f"              image: {window['image']}")
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(record, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
