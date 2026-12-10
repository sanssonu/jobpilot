import json
import logging

from jobpilot.config.logging import JsonFormatter


def _line(**ctx):
    rec = logging.LogRecord("t", logging.INFO, __file__, 1, "hello", None, None)
    rec.ctx = ctx
    return json.loads(JsonFormatter().format(rec))


def test_json_shape():
    out = _line(run_id="r1")
    assert out["msg"] == "hello" and out["level"] == "INFO" and out["run_id"] == "r1"


def test_secrets_are_redacted():
    out = _line(api_key="sk-abc", Authorization="Bearer x", job_id="j1")
    assert out["api_key"] == "[redacted]" and out["Authorization"] == "[redacted]"
    assert out["job_id"] == "j1"


def test_logs_go_to_stderr_not_stdout(capsys):
    from jobpilot.config.logging import configure_logging

    configure_logging("INFO")
    logging.getLogger("x").info("to stderr")
    captured = capsys.readouterr()
    assert captured.out == ""
