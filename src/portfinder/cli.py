"""Show which processes are listening on local TCP ports. Read-only: nothing is stopped."""

import argparse
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from importlib.metadata import version


@dataclass(frozen=True)
class Listener:
    command: str
    pid: int
    user: str
    protocol: str
    address: str


def valid_port(value: str) -> int:
    try:
        port = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("port must be an integer") from exc
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("port must be between 1 and 65535")
    return port


def find_lsof() -> str | None:
    """lsof from an absolute PATH entry only: people run this with sudo."""
    entries = os.environ.get("PATH", "").split(os.pathsep)
    return shutil.which("lsof", path=os.pathsep.join(e for e in entries if os.path.isabs(e)))


def lsof_command(lsof: str, port: int | None) -> list[str]:
    # -n/-P skip DNS and service-name lookups; -F prints one field per line for parsing.
    return [lsof, "-nP", f"-iTCP:{port}" if port else "-iTCP", "-sTCP:LISTEN", "-FpcLPn"]


def parse(output: str) -> list[Listener]:
    """Parse `lsof -F` output: a `p` line starts a process, an `f` line starts one of its files."""
    listeners: dict[Listener, None] = {}  # ordered set: a socket can appear under several fds
    process: dict[str, str] = {}
    file: dict[str, str] = {}

    def flush() -> None:
        if "p" in process and "n" in file:
            listener = Listener(
                command=process.get("c", "?"),
                pid=int(process["p"]),
                user=process.get("L", "?"),
                protocol=file.get("P", "?"),
                address=file["n"],
            )
            listeners[listener] = None

    for line in output.splitlines():
        field, value = line[:1], line[1:]
        if field in ("p", "f"):
            flush()
            file = {}
            if field == "p":
                process = {"p": value}
        elif field in ("c", "L"):
            process[field] = value
        elif field:
            file[field] = value
    flush()
    return list(listeners)


def render(listeners: list[Listener]) -> str:
    rows = [("COMMAND", "PID", "USER", "PROTO", "ADDRESS")] + [
        (item.command, str(item.pid), item.user, item.protocol, item.address) for item in listeners
    ]
    widths = [max(len(row[column]) for row in rows) for column in range(4)]
    return "\n".join(
        "  ".join(cell.ljust(width) for cell, width in zip(row[:4], widths, strict=True))
        + "  "
        + row[4]
        for row in rows
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="portfinder",
        description="Show processes listening on local TCP ports. Nothing is stopped or changed.",
        epilog="Exit status: 0 if a listener was found, 1 if none, 2 on errors.",
    )
    parser.add_argument("port", nargs="?", type=valid_port, help="only show this port")
    parser.add_argument("--version", action="version", version=version("isumitjha-portfinder"))
    args = parser.parse_args(argv)
    if not (lsof := find_lsof()):
        parser.exit(2, "portfinder: lsof is required and was not found on PATH\n")
    try:
        result = subprocess.run(
            lsof_command(lsof, args.port),
            capture_output=True,
            text=True,
            errors="replace",  # process names can be any bytes
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        parser.exit(2, f"portfinder: could not run lsof: {exc}\n")
    # lsof exits 1 when nothing matches; anything else is a real failure.
    if result.returncode not in (0, 1):
        parser.exit(2, f"portfinder: lsof failed: {result.stderr.strip()}\n")
    if result.stderr:
        print(result.stderr.rstrip(), file=sys.stderr)
    listeners = parse(result.stdout)
    if not listeners:
        where = f"TCP port {args.port}" if args.port else "any TCP port"
        print(f"Nothing is listening on {where} (processes of other users need sudo to show).")
        return 1
    print(render(listeners))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
