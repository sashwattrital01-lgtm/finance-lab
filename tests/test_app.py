import json
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from finance_lab import DATA
from finance_lab.cli import parser, run

ROOT = Path(__file__).resolve().parents[1]


def open_page(name):
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
    if name != "debate":
        app.switch_page("app_pages/" + name + ".py").run()
    assert not app.exception and not app.error
    return app


@pytest.mark.parametrize("tool", ["debate", "insiders", "inflation", "rings", "calls"])
def test_each_tool_runs_offline(tool, monkeypatch):
    def no_http(*args, **kwargs):
        pytest.fail("A saved example tried to use the network")

    monkeypatch.setattr("requests.sessions.Session.request", no_http)
    result = run(parser().parse_args([tool]))
    assert json.dumps(result, allow_nan=False)


def test_debate_selection_and_provider_error(monkeypatch):
    at = open_page("debate")
    assert at.metric[0].value == "$478.83B"
    at.segmented_control[0].set_value("TSLA").run()
    assert at.metric[0].value == "$94.83B" and not at.exception
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    at.segmented_control[0].set_value("Live EDGAR").run()
    at.button[0].click().run()
    assert at.error and "SEC_USER_AGENT" in at.error[0].value and not at.exception


def test_inflation_edit_and_reset():
    at = open_page("inflation")
    assert at.metric[0].value == "+5.75%"
    at.text_area(key="before").set_value("COFFEE 12OZ 10.49").run()
    assert at.metric[0].value == "+0.00%"
    at.text_area(key="before").set_value("SALT 1.99").run()
    assert at.info and not at.exception
    at.button[0].click().run()
    assert at.metric[0].value == "+5.75%" and not at.exception


def test_insiders_adjust_buyers_and_absent_results():
    at = open_page("insiders")
    assert at.metric[0].value == "110"
    next(x for x in at.slider if x.label == "Minimum buyers").set_value(5).run()
    assert at.metric[0].value == "29"
    at.number_input[0].set_value(100000000000).run()
    assert at.metric[0].value == "0" and at.info and not at.exception


def test_loop_filter_and_bad_upload():
    at = open_page("rings")
    assert at.metric[0].value == "2"
    at.slider[1].set_value(99).run()
    assert at.metric[0].value == "0" and not at.exception
    at.file_uploader[0].upload("bad.json", b"[]").run()
    assert at.error and not at.exception


def test_call_threshold_and_switch():
    at = open_page("calls")
    assert at.metric[1].value == "1"
    at.slider[0].set_value(35).run()
    assert at.metric[1].value == "5"
    at.segmented_control[0].set_value("Compare two clips").run()
    assert len(at.file_uploader) == 2 and not at.exception


def test_ocr_upload_when_installed():
    if not Path(".cache/eng.traineddata").is_file():
        pytest.skip("optional Tesseract dictionary")
    pytest.importorskip("tesserocr")
    at = open_page("inflation")
    at.file_uploader[0].upload("earlier.png", (DATA / "before.png").read_bytes()).run()
    at.button(key="read_before").click().run()
    assert not at.exception and at.metric[0].value == "+5.75%"
