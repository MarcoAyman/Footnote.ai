"""Spine: every command parses; unbuilt targets say so and exit 1."""

import pytest

from footnote import cli


def test_every_command_parses():
    parser = cli.build_parser()
    samples = {
        ("ask",): ["ask", "Was regelt § 573c BGB?"],
        ("eval", "run"): ["eval", "run", "--split", "dev"],
        ("eval", "rescore"): ["eval", "rescore", "--run", "x"],
        ("eval", "repro"): ["eval", "repro", "--level", "ingest"],
        ("ingest", "doc"): ["ingest", "doc", "A01"],
    }
    for cmd in cli.COMMANDS:
        argv = samples.get(cmd.words, list(cmd.words))
        args = parser.parse_args(argv)
        assert args._cmd is cmd


def test_unbuilt_target_says_not_built(capsys, monkeypatch):
    cmd = cli.Command(("x",), "footnote.does_not_exist", "cli_x", "P9", "x")
    assert cli.dispatch(cmd, None) == 1
    assert "not built yet (phase P9)" in capsys.readouterr().err
    cmd = cli.Command(("y",), "footnote.types", "cli_missing", "P9", "y")
    assert cli.dispatch(cmd, None) == 1


def test_built_target_runs(monkeypatch):
    import footnote.types as t

    monkeypatch.setattr(t, "cli_fake", lambda args: 0, raising=False)
    assert cli.dispatch(cli.Command(("z",), "footnote.types", "cli_fake", "P0", "z"), None) == 0


def test_targets_are_unique():
    keys = [c.words for c in cli.COMMANDS]
    assert len(keys) == len(set(keys))


def test_version(capsys):
    with pytest.raises(SystemExit):
        cli.main(["--version"])
    assert "footnote" in capsys.readouterr().out
