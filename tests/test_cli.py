import json

from ledger_engine.cli import main


def test_cli_help(capsys):
    assert main(["--help"]) == 0
    assert "usage: python -m ledger_engine.cli" in capsys.readouterr().out


def test_cli_posts_entry_json(tmp_path, capsys):
    path = tmp_path / "entry.json"
    path.write_text(json.dumps({
        "op": "post",
        "entry": {
            "entry_id": "J-2", "timestamp": "2026-01-15T12:00:00Z",
            "idempotency_key": "cli-key", "description": "test",
            "postings": [{"account": "CASH", "debit": "25"},
                          {"account": "EQUITY", "credit": "25"}],
        },
    }), encoding="utf-8")
    assert main([str(path)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["entry"]["entry_id"] == "J-2"
    assert result["trial_balance"]["balanced"] is True


def test_cli_reads_utf8_bom_json(tmp_path, capsys):
    path = tmp_path / "bom.json"
    path.write_text(json.dumps({"op": "trial_balance"}), encoding="utf-8-sig")
    assert main([str(path)]) == 0
    assert json.loads(capsys.readouterr().out)["trial_balance"]["balanced"] is True


def test_cli_float_and_malformed_json_exit_nonzero(tmp_path, capsys):
    path = tmp_path / "bad.json"
    path.write_text('{"amount": 1.5}', encoding="utf-8")
    assert main([str(path)]) == 2
    assert json.loads(capsys.readouterr().out)["error_code"] == "INVALID_INPUT"
    path.write_text("{broken", encoding="utf-8")
    assert main([str(path)]) == 2
    assert json.loads(capsys.readouterr().out)["error_code"] == "INVALID_JSON"


def test_cli_pretty_output_and_unbalanced_exit_code(tmp_path, capsys):
    path = tmp_path / "entry.json"
    path.write_text(json.dumps({
        "op": "post", "entry": {
            "entry_id": "J-3", "timestamp": "2026-01-15T12:00:00Z",
            "idempotency_key": "pretty-key", "description": "test",
            "postings": [{"account": "CASH", "debit": "10"},
                          {"account": "EQUITY", "credit": "10"}],
        }}), encoding="utf-8")
    assert main(["--pretty", str(path)]) == 0
    assert "LEDGER ENTRY" in capsys.readouterr().out
    path.write_text(json.dumps({"op": "post", "entry": {
        "entry_id": "J-4", "timestamp": "2026-01-15T12:00:00Z",
        "idempotency_key": "bad-key", "description": "bad",
        "postings": [{"account": "CASH", "debit": "10"},
                      {"account": "EQUITY", "credit": "9"}],
    }}), encoding="utf-8")
    assert main([str(path)]) == 1
    assert json.loads(capsys.readouterr().out)["error_code"] == "UNBALANCED_ENTRY"


def test_cli_p3_handoff_approved_and_rejected(tmp_path, capsys):
    path = tmp_path / "handoff.json"
    decision = {"approved": True, "order_id": "P3-CLI-1", "symbol": "MOCK-USD",
                "quantity": "1", "notional": "100", "reason_codes": []}
    path.write_text(json.dumps({"op": "p3_handoff", "decision": decision}), encoding="utf-8")
    assert main([str(path)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["handoff_mode"] == "SIMULATED_RESERVATION"
    assert result["entry"]["postings"][0]["account"] == "ESCROW:ORDER_RESERVE"

    decision["approved"] = False
    decision["reason_codes"] = ["MAX_LEVERAGE_EXCEEDED"]
    path.write_text(json.dumps({"op": "p3_handoff", "decision": decision}), encoding="utf-8")
    assert main([str(path)]) == 1
    assert json.loads(capsys.readouterr().out)["error_code"] == "HANDOFF_NOT_APPROVED"


def test_cli_flat_p3_handoff_file_replay_and_conflict(tmp_path, capsys):
    path = tmp_path / "flat-handoff.json"
    decision = {"approved": True, "order_id": "SIM-1002", "symbol": "MOCK-USD",
                "quantity": "2", "notional": "200", "reason_codes": []}
    path.write_text(json.dumps({"op": "p3_handoff", **decision}), encoding="utf-8")
    assert main([str(path)]) == 0
    approved = json.loads(capsys.readouterr().out)
    assert approved["entry"]["description"].endswith("SIM-1002")

    rejected = {**decision, "approved": False, "reason_codes": ["MAX_LEVERAGE_EXCEEDED"]}
    path.write_text(json.dumps({"op": "p3_handoff", **rejected}), encoding="utf-8")
    assert main([str(path)]) == 1
    assert json.loads(capsys.readouterr().out)["error_code"] == "HANDOFF_NOT_APPROVED"

    path.write_text(json.dumps({"op": "p3_handoff", "decisions": [decision, decision]}), encoding="utf-8")
    assert main([str(path)]) == 0
    replay = json.loads(capsys.readouterr().out)
    assert replay["entries"][0]["entry_id"] == replay["entries"][1]["entry_id"]
    assert replay["trial_balance"]["total_debits"] == "200"

    changed = {**decision, "quantity": "3", "notional": "300"}
    path.write_text(json.dumps({"op": "p3_handoff", "decisions": [decision, changed]}), encoding="utf-8")
    assert main([str(path)]) == 1
    assert json.loads(capsys.readouterr().out)["error_code"] == "IDEMPOTENCY_CONFLICT"
