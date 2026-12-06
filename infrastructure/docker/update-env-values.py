#!/usr/bin/env python3
"""Atomically update selected KEY=VALUE entries in a protected dotenv file."""

from __future__ import annotations

import os
import pathlib
import re
import stat
import sys
import tempfile


KEY_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def main() -> int:
    if len(sys.argv) < 3:
        raise SystemExit("usage: update-env-values.py ENV_FILE KEY=VALUE [...]")

    path = pathlib.Path(sys.argv[1])
    updates: dict[str, str] = {}
    for item in sys.argv[2:]:
        key, separator, value = item.partition("=")
        if not separator or not KEY_PATTERN.fullmatch(key):
            raise SystemExit("invalid environment key/value argument")
        if "\n" in value or "\r" in value:
            raise SystemExit("environment values must be single-line")
        if key in updates:
            raise SystemExit(f"duplicate update requested for {key}")
        updates[key] = value

    metadata = path.stat(follow_symlinks=False)
    if not stat.S_ISREG(metadata.st_mode):
        raise SystemExit("environment file must be a regular file")

    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    seen: set[str] = set()
    output: list[str] = []

    for line in lines:
        content = line.rstrip("\r\n")
        key, separator, _ = content.partition("=")
        if separator and key in updates:
            if key in seen:
                raise SystemExit(f"duplicate existing environment key: {key}")
            seen.add(key)
            newline = "\r\n" if line.endswith("\r\n") else "\n" if line.endswith("\n") else ""
            output.append(f"{key}={updates[key]}{newline}")
        else:
            output.append(line)

    for key, value in updates.items():
        if key not in seen:
            if output and not output[-1].endswith(("\n", "\r")):
                output[-1] += "\n"
            output.append(f"{key}={value}\n")

    fd, temporary_name = tempfile.mkstemp(prefix=".nova-env-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as destination:
            destination.writelines(output)
            destination.flush()
            os.fsync(destination.fileno())
        os.chown(temporary_name, metadata.st_uid, metadata.st_gid)
        os.chmod(temporary_name, stat.S_IMODE(metadata.st_mode))
        os.replace(temporary_name, path)
        directory_fd = os.open(path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    except BaseException:
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass
        raise

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
