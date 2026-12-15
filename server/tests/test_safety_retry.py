import subprocess

from hfpipe import config


def test_safety_stop_retries_once_on_the_fallback_model(monkeypatch):
    calls = []

    def fake_run(cmd, **kw):
        calls.append(cmd)
        blocked = cmd[cmd.index("--model") + 1] == "opus"
        out = '{"is_error":true,"result":"API Error: Opus 5.5\'s safeguards flagged this message"}' if blocked else '{"ok":1}'
        return subprocess.CompletedProcess(cmd, 1 if blocked else 0, out, "")

    monkeypatch.setattr(config.subprocess, "run", fake_run)
    monkeypatch.setattr(config, "FALLBACK_MODEL", "sonnet")
    proc = config.run_claude_cli(["claude", "-p", "x", "--model", "opus", "--effort", "high", "--fallback-model", "sonnet"])
    assert proc.returncode == 0 and len(calls) == 2
    assert calls[1] == ["claude", "-p", "x", "--model", "sonnet", "--effort", "high"]


def test_other_failures_are_not_retried(monkeypatch):
    calls = []
    monkeypatch.setattr(config.subprocess, "run",
                        lambda cmd, **kw: calls.append(cmd) or subprocess.CompletedProcess(cmd, 1, "", "rate limited"))
    assert config.run_claude_cli(["claude", "--model", "opus"]).returncode == 1 and len(calls) == 1
