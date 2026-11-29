from app.sanitize import MASK, redact_text, redact_value


def test_redacts_kv_and_bearer_and_url_credentials():
    out = redact_text('login ok password=hunter2 token: "abc 123" Authorization: Bearer abcdefgh12345')
    assert "hunter2" not in out and "abc 123" not in out and "abcdefgh12345" not in out
    assert redact_text("db postgres://user:p%40ss@host/db") == f"db postgres://user:{MASK}@host/db"


def test_leaves_normal_text_alone():
    s = "Платіж 123 проведено amount=100"
    assert redact_text(s) == s


def test_redacts_nested_attributes_by_key():
    out = redact_value({"user": "a", "api_key": "k", "nested": {"Password": "x", "items": [{"token": "t"}]},
                        "note": "secret=abc"})
    assert out["api_key"] == MASK and out["nested"]["Password"] == MASK
    assert out["nested"]["items"][0]["token"] == MASK
    assert "abc" not in out["note"] and out["user"] == "a"


def test_redact_raw_json_and_text():
    from app.sanitize import redact_raw
    assert "p1" not in redact_raw('{"user": "a", "password": "p1"}')
    assert "p1" not in redact_raw('{"msg": "x", "password": "p1", broken')      # зламаний JSON -> regex
    assert "p1" not in redact_raw("login password=p1")
