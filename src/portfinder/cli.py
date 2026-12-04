"""Show which processes are listening on local ports. Read-only: nothing is stopped."""

import argparse
import json
import os
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass
from importlib.metadata import version


@dataclass(frozen=True)
class Listener:
    command: str
    pid: int
    user: str
    protocol: str
    address: str


def valid_port(value: str) -> str:
    """A port, or a range such as 3000-3010, in the form lsof expects."""
    first, dash, last = value.partition("-")
    try:
        low, high = int(first), int(last if dash else first)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            "port must be an integer or a range such as 3000-3010"
        ) from exc
    # lsof rejects a reversed range with the same exit status as "nothing found".
    if not 1 <= low <= high <= 65535:
        raise argparse.ArgumentTypeError("ports must be between 1 and 65535, lowest first")
    return f"{low}-{high}" if dash else str(low)


def find_lsof() -> str | None:
    """lsof from an absolute PATH entry only: people run this with sudo."""
    entries = os.environ.get("PATH", "").split(os.pathsep)
    return shutil.which("lsof", path=os.pathsep.join(e for e in entries if os.path.isabs(e)))


def lsof_command(lsof: str, port: str | None, udp: bool = False) -> list[str]:
    # -n/-P skip DNS and service-name lookups; -F prints one field per line for parsing.
    protocol = "UDP" if udp else "TCP"
    selector = f"-i{protocol}:{port}" if port else f"-i{protocol}"
    # UDP has no LISTEN state, so every UDP socket is listed and filtered afterwards.
    state = [] if udp else ["-sTCP:LISTEN"]
    return [lsof, "-nP", selector, *state, "-FpcLPn"]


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
        description="Show processes listening on local ports. Nothing is stopped or changed.",
        epilog="Exit status: 0 if a listener was found, 1 if none, 2 on errors.",
    )
    parser.add_argument(
        "port", nargs="?", type=valid_port, help="only show this port or range, such as 3000-3010"
    )
    parser.add_argument(
        "--udp", action="store_true", help="show bound UDP sockets instead of TCP listeners"
    )
    parser.add_argument("--json", action="store_true", help="print the listeners as JSON")
    parser.add_argument("--version", action="version", version=version("isumitjha-portfinder"))
    args = parser.parse_args(argv)
    if not (lsof := find_lsof()):
        parser.exit(2, "portfinder: lsof is required and was not found on PATH\n")
    try:
        result = subprocess.run(
            lsof_command(lsof, args.port, args.udp),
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
    if args.udp:
        # -iUDP:N also matches sockets talking *to* port N (e.g. every DNS client for 53).
        listeners = [item for item in listeners if "->" not in item.address]
    if args.json:
        print(json.dumps([asdict(item) for item in listeners], indent=2))
        return 0 if listeners else 1
    if not listeners:
        protocol = "UDP" if args.udp else "TCP"
        if args.port:
            where = f"{protocol} {'ports' if '-' in args.port else 'port'} {args.port}"
        else:
            where = f"any {protocol} port"
        print(f"Nothing is listening on {where} (processes of other users need sudo to show).")
        return 1
    print(render(listeners))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
