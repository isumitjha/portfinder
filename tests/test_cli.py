import argparse
import json

import pytest

from portfinder.cli import Listener, lsof_command, main, parse, render, valid_port

# Field output as printed by `lsof -nP -iTCP -sTCP:LISTEN -FpcLPn`.
SAMPLE = """p812
cpostgres
Lalice
f7
PTCP
n127.0.0.1:5432
f8
PTCP
n[::1]:5432
p4410
cnode
Lalice
f23
PTCP
n*:3000
f24
PTCP
n*:3000
p4411
cnode
Lalice
f19
n*:3000
PTCP
"""


def test_parse_groups_files_under_their_process():
    assert parse(SAMPLE) == [
        Listener("postgres", 812, "alice", "TCP", "127.0.0.1:5432"),
        Listener("postgres", 812, "alice", "TCP", "[::1]:5432"),
        Listener("node", 4410, "alice", "TCP", "*:3000"),
        Listener("node", 4411, "alice", "TCP", "*:3000"),
    ]


def test_parse_handles_empty_and_partial_output():
    assert parse("") == []
    assert parse("p1\ncinit\n") == []


def test_render_aligns_columns():
    lines = render(parse(SAMPLE)).splitlines()
    assert lines[0].split() == ["COMMAND", "PID", "USER", "PROTO", "ADDRESS"]
    assert lines[1].split() == ["postgres", "812", "alice", "TCP", "127.0.0.1:5432"]
    assert len({line.index("TCP") for line in lines[1:]}) == 1


def test_port_validation():
    assert valid_port("443") == "443"
    assert valid_port("3000-3010") == "3000-3010"
    assert valid_port("1-65535") == "1-65535"
    assert valid_port("8080-8080") == "8080-8080"
    for value in ("0", "65536", "abc", "-1", "8080; rm -rf /", "3010-3000", "0-10", "1-65536"):
        with pytest.raises(argparse.ArgumentTypeError):
            valid_port(value)
    for value in ("3000-", "3000-3010-3020", "3000:3010", "3000,3001", "-"):
        with pytest.raises(argparse.ArgumentTypeError):
            valid_port(value)


def test_lsof_command():
    assert lsof_command("lsof", "8080") == ["lsof", "-nP", "-iTCP:8080", "-sTCP:LISTEN", "-FpcLPn"]
    assert lsof_command("lsof", None)[2] == "-iTCP"
    assert lsof_command("lsof", "5353", udp=True) == ["lsof", "-nP", "-iUDP:5353", "-FpcLPn"]
    assert lsof_command("lsof", None, udp=True) == ["lsof", "-nP", "-iUDP", "-FpcLPn"]


@pytest.fixture
def fake_lsof(tmp_path, monkeypatch):
    """Put a stand-in `lsof` on PATH that prints `stdout` and exits with `code`."""

    def install(stdout="", code=0, stderr=""):
        (tmp_path / "out").write_text(stdout)
        (tmp_path / "err").write_text(stderr)
        script = tmp_path / "lsof"
        script.write_text(
            f"#!/bin/sh\necho \"$@\" > '{tmp_path}/args'\n"
            f"/bin/cat '{tmp_path}/out'\n/bin/cat '{tmp_path}/err' >&2\nexit {code}\n"
        )
        script.chmod(0o755)
        monkeypatch.setenv("PATH", str(tmp_path))

    return install


@pytest.fixture
def lsof_args(tmp_path):
    """The arguments the stand-in lsof was last called with."""
    return lambda: (tmp_path / "args").read_text().split()


def test_main_lists_listeners(fake_lsof, lsof_args, capsys):
    fake_lsof(SAMPLE)
    assert main(["5432"]) == 0
    assert "postgres" in capsys.readouterr().out
    assert lsof_args() == ["-nP", "-iTCP:5432", "-sTCP:LISTEN", "-FpcLPn"]


def test_main_reports_nothing_listening(fake_lsof, capsys):
    fake_lsof(code=1)
    assert main(["8080"]) == 1
    assert "Nothing is listening on TCP port 8080" in capsys.readouterr().out


def test_main_passes_lsof_warnings_through(fake_lsof, capsys):
    fake_lsof(SAMPLE, stderr="lsof: WARNING: can't stat() nfs file system")
    assert main([]) == 0
    assert "WARNING" in capsys.readouterr().err


def test_main_fails_when_lsof_fails(fake_lsof):
    fake_lsof(code=3, stderr="boom")
    with pytest.raises(SystemExit) as exc:
        main([])
    assert exc.value.code == 2


def test_lsof_is_never_taken_from_a_relative_path_entry(tmp_path, monkeypatch):
    (tmp_path / "lsof").write_text("#!/bin/sh\nexit 0\n")
    (tmp_path / "lsof").chmod(0o755)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", ".")
    with pytest.raises(SystemExit) as exc:
        main([])
    assert exc.value.code == 2


def test_main_fails_without_lsof(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(SystemExit) as exc:
        main([])
    assert exc.value.code == 2


UDP_SAMPLE = """p301
cmDNSResponder
L_mdnsresponder
f6
PUDP
n*:5353
p902
cbrowser
Lalice
f40
PUDP
n10.0.0.5:51234->224.0.0.251:5353
"""


def test_main_udp_lists_bound_sockets_only(fake_lsof, lsof_args, capsys):
    fake_lsof(UDP_SAMPLE)
    assert main(["--udp", "5353"]) == 0
    assert lsof_args() == ["-nP", "-iUDP:5353", "-FpcLPn"]
    lines = capsys.readouterr().out.splitlines()
    assert [line.split() for line in lines[1:]] == [
        ["mDNSResponder", "301", "_mdnsresponder", "UDP", "*:5353"]
    ]


def test_main_udp_reports_nothing_bound(fake_lsof, capsys):
    fake_lsof("p902\ncbrowser\nLalice\nf40\nPUDP\nn10.0.0.5:51234->1.1.1.1:53\n")
    assert main(["--udp", "53"]) == 1
    assert "Nothing is listening on UDP port 53" in capsys.readouterr().out


def test_main_json_lists_every_listener(fake_lsof, lsof_args, capsys):
    fake_lsof(SAMPLE)
    assert main(["--json", "5432"]) == 0
    assert lsof_args() == ["-nP", "-iTCP:5432", "-sTCP:LISTEN", "-FpcLPn"]
    assert json.loads(capsys.readouterr().out) == [
        {
            "command": "postgres",
            "pid": 812,
            "user": "alice",
            "protocol": "TCP",
            "address": "127.0.0.1:5432",
        },
        {
            "command": "postgres",
            "pid": 812,
            "user": "alice",
            "protocol": "TCP",
            "address": "[::1]:5432",
        },
        {"command": "node", "pid": 4410, "user": "alice", "protocol": "TCP", "address": "*:3000"},
        {"command": "node", "pid": 4411, "user": "alice", "protocol": "TCP", "address": "*:3000"},
    ]


def test_main_json_prints_an_empty_list_when_nothing_listens(fake_lsof, capsys):
    fake_lsof(code=1)
    assert main(["--json", "8080"]) == 1
    assert json.loads(capsys.readouterr().out) == []


def test_main_json_leaves_out_udp_client_sockets(fake_lsof, capsys):
    fake_lsof(UDP_SAMPLE)
    assert main(["--json", "--udp", "5353"]) == 0
    assert [item["command"] for item in json.loads(capsys.readouterr().out)] == ["mDNSResponder"]


def test_main_accepts_a_port_range(fake_lsof, lsof_args, capsys):
    fake_lsof(SAMPLE)
    assert main(["3000-3010"]) == 0
    assert lsof_args() == ["-nP", "-iTCP:3000-3010", "-sTCP:LISTEN", "-FpcLPn"]
    assert "node" in capsys.readouterr().out
    fake_lsof(code=1)
    assert main(["--udp", "5350-5360"]) == 1
    assert lsof_args() == ["-nP", "-iUDP:5350-5360", "-FpcLPn"]
    assert "Nothing is listening on UDP ports 5350-5360" in capsys.readouterr().out


def test_main_refuses_a_reversed_range_without_running_lsof(fake_lsof, tmp_path):
    fake_lsof(SAMPLE)
    with pytest.raises(SystemExit) as exc:
        main(["3010-3000"])
    assert exc.value.code == 2
    assert not (tmp_path / "args").exists()
