"""Running the daily cycle by itself on a Mac.

Uses launchd, which is built in and, unlike cron, runs a missed job when the Mac
next wakes up. Installing it is always something the person asks for.
"""

from __future__ import annotations

import os
import plistlib
import re
import subprocess
import sys
from pathlib import Path

LABEL = "com.jobseeker.daily"


def plist_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def parse_time(text: str) -> tuple[int, int]:
    match = re.fullmatch(r"(\d{1,2}):(\d{2})", text.strip())
    if not match or int(match[1]) > 23 or int(match[2]) > 59:
        raise ValueError("the time must look like 09:00")
    return int(match[1]), int(match[2])


def build(at: str, folder: Path, *, weekends: bool = False) -> dict[str, object]:
    hour, minute = parse_time(at)
    days: list[dict[str, int]] = (
        [{"Hour": hour, "Minute": minute}]
        if weekends
        else [{"Weekday": d, "Hour": hour, "Minute": minute} for d in range(1, 6)]
    )
    log_file = str(folder / "generated" / "daily.log")
    return {
        "Label": LABEL,
        "ProgramArguments": [sys.executable, "-m", "jobseeker", "daily", "--live"],
        "WorkingDirectory": str(folder),
        "StartCalendarInterval": days,
        "StandardOutPath": log_file,
        "StandardErrorPath": log_file,
        "ProcessType": "Background",
    }


def status() -> dict[str, object]:
    path = plist_path()
    if not path.is_file():
        return {"installed": False, "supported": sys.platform == "darwin"}
    try:
        data = plistlib.loads(path.read_bytes())
        first = data["StartCalendarInterval"][0]
        return {
            "installed": True,
            "supported": True,
            "at": f"{first['Hour']:02d}:{first['Minute']:02d}",
            "weekends": "Weekday" not in first,
            "folder": data["WorkingDirectory"],
        }
    except (KeyError, IndexError, ValueError, plistlib.InvalidFileException):
        return {"installed": True, "supported": True, "at": "", "weekends": False, "folder": ""}


def _launchctl(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["/bin/launchctl", *args], capture_output=True, text=True, timeout=20, check=False
    )


def install(at: str, folder: Path, *, weekends: bool = False) -> Path:
    if sys.platform != "darwin":
        raise RuntimeError("the built in schedule only works on a Mac, use cron elsewhere")
    path = plist_path()
    contents = plistlib.dumps(build(at, folder, weekends=weekends))
    (folder / "generated").mkdir(parents=True, exist_ok=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    domain = f"gui/{os.getuid()}"
    _launchctl("bootout", f"{domain}/{LABEL}")      # replaces an earlier schedule
    path.write_bytes(contents)
    done = _launchctl("bootstrap", domain, str(path))
    if done.returncode:
        path.unlink(missing_ok=True)
        raise RuntimeError(f"macOS refused the schedule: {done.stderr.strip()}")
    return path


def remove() -> bool:
    path = plist_path()
    if not path.is_file():
        return False
    _launchctl("bootout", f"gui/{os.getuid()}/{LABEL}")
    path.unlink()
    return True
