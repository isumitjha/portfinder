# Changelog

Notable changes to this project. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.2.0]

### Added

- `--udp` shows processes bound to UDP ports; sockets that only talk to that port are left out.
- `--json` prints the listeners as a JSON array for scripts.
- A port range such as `3000-3010` shows every listener in it.

## [0.1.0]

### Added

- Show the processes listening on a TCP port, or on every port, as a table parsed from `lsof` field output.
- Read-only: processes are never stopped or signalled; no DNS lookups.
- Exit codes for scripts: 0 when something is listening, 1 when nothing is, 2 on errors.
