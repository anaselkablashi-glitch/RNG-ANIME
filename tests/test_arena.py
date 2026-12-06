"""The shared contract with Skill Forge Studio: hard guardrails and the ledger."""
import json
from datetime import timedelta

import pytest

from signalbot import guardrails
from signalbot.config import Config, load_config
from signalbot.ledger import append_trade
from test_engine import BUY, Rig


def lines(path):
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]


# ---------------------------------------------------------------- guardrails
def test_risk_per_signal_is_capped_at_one_percent_of_balance():
    cfg = Config()
    cfg.risk.risk_per_signal = 5000  # a careless setting
    cfg.rules.daily_stop = cfg.rules.max_loss_stop = 99999
    r = Rig(cfg)
    r.signal()
    assert sum(p.lots for p in r.open) == pytest.approx(0.06)  # $60 / $9.20 stop
    r.price(3829.9)
    assert 6000 - r.broker.balance <= 60


def test_daily_kill_switch_fires_at_three_percent_whatever_the_config_says():
    cfg = Config()
    cfg.rules.daily_stop = cfg.rules.max_loss_stop = 99999
    cfg.risk.risk_per_signal = 5000
    r = Rig(cfg)
    r.signal()
    r.broker.open = {t: p.__class__(**{**p.__dict__, "sl": 3700.0}) for t, p in r.broker.open.items()}
    r.price(3810.0)  # 0.06 lots * $29.20 = -$175: still under 3% ($180)
    assert r.open
    r.price(3809.0)  # -$181
    assert not r.open and r.noted("Daily loss stop")
    r.price(3839.0)
    r.signal(msg_id=2)
    assert not r.open


def test_demo_only_cannot_be_switched_off(tmp_path):
    cfg = tmp_path / "config.toml"
    cfg.write_text("[account]\nrequire_demo = false\n")
    with pytest.raises(ValueError, match="demo-only"):
        load_config(cfg)


def test_keys_can_come_from_a_local_env_file(tmp_path, monkeypatch):
    monkeypatch.delenv("TELEGRAM_API_ID", raising=False)
    monkeypatch.delenv("TELEGRAM_API_HASH", raising=False)
    (tmp_path / "config.toml").write_text('[telegram]\nchat = "Signals"\n')
    (tmp_path / ".env").write_text('# keys\nTELEGRAM_API_ID=12345\nTELEGRAM_API_HASH="abc"\n')
    cfg = load_config(tmp_path / "config.toml")
    assert (cfg.telegram.api_id, cfg.telegram.api_hash, cfg.telegram.chat) == (12345, "abc", "Signals")


def test_bot_refuses_to_run_from_a_synced_folder(tmp_path):
    guardrails.assert_local_folder(tmp_path)
    drive = tmp_path / "GoogleDrive-someone" / "My Drive" / "skill-forge-studio"
    drive.mkdir(parents=True)
    with pytest.raises(SystemExit, match="cloud-synced"):
        guardrails.assert_local_folder(drive)


# ---------------------------------------------------------------- ledger
def arena(tmp_path, inbox=None):
    cfg = Config()
    cfg.report.inbox_path = str(inbox or tmp_path / "bot_trades_inbox.jsonl")
    return Rig(cfg)


def test_closed_signal_is_logged_once_in_the_hud_schema(tmp_path):
    inbox = tmp_path / "bot_trades_inbox.jsonl"
    r = arena(tmp_path)
    r.signal(msg_id=41)
    r.price(3840.0, 31)
    r.price(3843.5)  # TP1
    r.price(3843.5)  # stop to entry
    assert not inbox.exists()  # nothing is logged while positions are open
    r.price(3839.0)  # rest close at entry
    for _ in range(3):
        r.price(3839.0)
    (rec,) = lines(inbox)
    assert list(rec) == ["id", "botId", "botName", "symbol", "side", "pnl", "note", "date", "time"]
    assert (rec["id"], rec["botId"], rec["botName"]) == ("tg-41", "bot-telegram", "TELEGRAM SIGNAL COPIER")
    assert (rec["symbol"], rec["side"], rec["pnl"]) == ("XAUUSD", "BUY", 4.0)
    assert len(rec["date"]) == 10 and len(rec["time"]) == 5 and len(rec["note"]) <= 200
    assert rec["pnl"] == pytest.approx(r.broker.balance - 6000)
    assert not r.engine.state.reports


def test_losing_sell_and_second_signal_append_in_order(tmp_path):
    inbox = tmp_path / "bot_trades_inbox.jsonl"
    r = arena(tmp_path)
    r.price(3869.0)
    r.signal("Gold Sell now 3868 _ 3870\nSL 3885\nTp 3865\nTp 3861", msg_id=1)
    r.price(3885.5)
    r.price(3839.0)
    r.signal(BUY, msg_id=2)
    r.price(3829.9)
    r.price(3829.9)
    first, second = lines(inbox)
    assert (first["id"], first["side"]) == ("tg-1", "SELL") and first["pnl"] < 0
    assert (second["id"], second["side"]) == ("tg-2", "BUY") and second["pnl"] < 0
    assert first["pnl"] + second["pnl"] == pytest.approx(r.broker.balance - 6000)


def test_result_is_not_logged_until_the_broker_has_booked_it(tmp_path):
    inbox = tmp_path / "bot_trades_inbox.jsonl"
    r = arena(tmp_path)
    real = r.broker.closed_pnl
    r.broker.closed_pnl = lambda ticket: None
    r.signal()
    r.price(3829.9)
    r.price(3829.9, 200)
    assert not inbox.exists() and r.noted("not booked")
    assert sum("not booked" in n for n in r.notes) == 1
    r.broker.closed_pnl = real
    r.price(3829.9)
    assert len(lines(inbox)) == 1


def test_missing_ledger_folder_never_stops_trading(tmp_path):
    inbox = tmp_path / "not-mounted" / "bot_trades_inbox.jsonl"
    r = arena(tmp_path, inbox)
    r.signal(msg_id=1)
    r.price(3829.9)
    r.price(3839.0)
    r.price(3839.0)
    assert sum("Cannot write" in n for n in r.notes) == 1
    r.signal(msg_id=2)  # still trades
    assert r.open
    inbox.parent.mkdir()  # the drive comes back
    r.price(3839.0)
    assert [x["id"] for x in lines(inbox)] == ["tg-1"]


def test_pending_report_survives_a_restart(tmp_path):
    from signalbot.state import State

    inbox = tmp_path / "gone" / "bot_trades_inbox.jsonl"
    path = tmp_path / "state.json"
    cfg = Config()
    cfg.report.inbox_path = str(inbox)
    r = Rig(cfg, State(path))
    r.signal(msg_id=9)
    r.price(3829.9)
    r.price(3829.9)
    inbox.parent.mkdir()
    r2 = Rig(cfg, State(path), r.broker, price=None)
    r2.t = r.t + timedelta(seconds=5)
    r2.price(3829.9)
    assert [x["id"] for x in lines(inbox)] == ["tg-9"]


def test_append_is_idempotent_and_repairs_a_torn_line(tmp_path):
    inbox = tmp_path / "inbox.jsonl"
    inbox.write_text('{"id": "tg-1", "pnl": 1.0}\n{"id": "tg-2", "pn', encoding="utf-8")
    assert append_trade(inbox, {"id": "tg-1", "pnl": 1.0}) is False
    assert append_trade(inbox, {"id": "tg-3", "pnl": -2.0}) is True
    rows = inbox.read_text(encoding="utf-8").splitlines()
    assert len(rows) == 3 and json.loads(rows[2]) == {"id": "tg-3", "pnl": -2.0}
