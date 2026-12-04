# portfinder

[![CI](https://github.com/isumitjha/portfinder/actions/workflows/ci.yml/badge.svg)](https://github.com/isumitjha/portfinder/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

`Error: listen EADDRINUSE: address already in use :::3000`. Now what's on port 3000? `portfinder` answers in one readable table instead of a page of `lsof` flags. It only looks: it never stops or signals a process.

## Install

Requires Python 3.13+ and `lsof` (preinstalled on macOS; `apt install lsof` on Debian/Ubuntu).

```sh
uv tool install git+https://github.com/isumitjha/portfinder
```

## Usage

```console
$ portfinder 5432
COMMAND   PID  USER   PROTO  ADDRESS
postgres  812  alice  TCP    127.0.0.1:5432
postgres  812  alice  TCP    [::1]:5432

$ portfinder          # every TCP listener
$ portfinder 3000-3010   # every listener on ports 3000 to 3010
$ portfinder --udp 5353   # processes bound to a UDP port, e.g. mDNS
$ portfinder 3000 > /dev/null && echo "3000 is taken"
```

| Exit code | Meaning |
| --------- | ------- |
| 0 | At least one listener found |
| 1 | Nothing is listening |
| 2 | Invalid port or range, or `lsof` is missing or failed |

Without `sudo`, the operating system only shows your own processes. If a port is busy but `portfinder` finds nothing, run `sudo portfinder <port>`.

### JSON output

For scripts, `--json` prints the listeners as a JSON array with the keys `command`, `pid`, `user`, `protocol` and `address`. When nothing is listening it prints `[]`. Exit codes are the same as for the table.

```console
$ portfinder --json 5432
[
  {
    "command": "postgres",
    "pid": 812,
    "user": "alice",
    "protocol": "TCP",
    "address": "127.0.0.1:5432"
  },
  {
    "command": "postgres",
    "pid": 812,
    "user": "alice",
    "protocol": "TCP",
    "address": "[::1]:5432"
  }
]
$ portfinder --json 3000 | jq -r '.[] | "\(.pid) \(.command)"'
```

## How it works

`portfinder` runs `lsof -nP -iTCP[:port or range] -sTCP:LISTEN -FpcLPn` with a fixed argument list (no shell) and parses lsof's field output rather than its column layout, which varies between versions. Because it is often run with `sudo`, it only uses an `lsof` from an absolute `PATH` directory. With `--udp` it asks for `-iUDP[:port]` instead; UDP has no listen state, and lsof also matches sockets that merely talk *to* that port, so connected sockets (`local->remote`) are dropped and only bound ones are shown. `-n` and `-P` skip DNS and service-name lookups, so it stays fast and makes no network requests. Ports are validated as integers from 1 to 65535, and a range must run from low to high, before anything runs.

## Development

```sh
uv sync
uv run ruff check . && uv run ruff format --check . && uv run ty check
uv run pytest
```

Tests use a stand-in `lsof`, so they run anywhere. See [CONTRIBUTING.md](CONTRIBUTING.md) and [CHANGELOG.md](CHANGELOG.md).

## License

[MIT](LICENSE)
