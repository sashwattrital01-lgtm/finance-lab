import json
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from finance_lab import DATA
from finance_lab.cli import parser, run

ROOT = Path(__file__).resolve().parents[1]


def open_page(name):
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
    if name != "overview":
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


def test_overview_has_all_tools_and_passes_the_company_to_the_debate(monkeypatch):
    def no_http(*args, **kwargs):
        pytest.fail("Overview requested a remote resource")

    monkeypatch.setattr("requests.sessions.Session.request", no_http)
    at = open_page("overview")
    assert {link.proto.page for link in at.page_link} == {
        "debate",
        "insiders",
        "calls",
        "inflation",
        "rings",
    }
    at.segmented_control(key="overview_ticker").set_value("TSLA").run()
    at.segmented_control(key="growth").set_value("Net income").run()
    assert at.metric[0].label == "Net income"
    assert at.page_link[0].proto.query_string == "ticker=TSLA"
    at.switch_page("app_pages/debate.py")
    at.query_params["ticker"] = "TSLA"
    at.run()
    assert not at.exception and at.metric[0].value == "$94.83B"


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


def test_package_conversion_survives_navigation_and_resets():
    at = open_page("inflation")
    at.text_area(key="before").set_value("COFFEE 12OZ 8.00")
    at.text_area(key="after").set_value("COFFEE 10OZ 8.00").run()
    assert at.info and not at.metric
    at.toggle(key="adjust_sizes").set_value(True).run()
    assert at.metric[0].value == "+20.00%"
    assert any("per COFFEE 12OZ" in x.value for x in at.text)
    at.switch_page("app_pages/insiders.py").run()
    at.switch_page("app_pages/inflation.py").run()
    assert at.metric[0].value == "+20.00%"
    next(b for b in at.button if b.label == "Restore example receipts").click().run()
    assert at.metric[0].value == "+5.75%" and not at.toggle(key="adjust_sizes").value


def test_insiders_adjust_buyers_and_absent_results():
    at = open_page("insiders")
    assert at.metric[0].value == "110"
    next(x for x in at.slider if x.label == "Minimum buyers").set_value(5).run()
    assert at.metric[0].value == "29"
    at.number_input[0].set_value(100000000000).run()
    assert at.metric[0].value == "0" and at.info and not at.exception


def test_insider_search_filters_after_the_alert_and_clears_a_missing_issuer():
    at = open_page("insiders")
    at.text_input(key="issuer_search").set_value("39368").run()
    assert at.metric[0].value == "1" and at.metric[2].value == "5"
    assert len(at.dataframe[0].value) == 5
    assert at.dataframe[0].value["Share %"].sum() == pytest.approx(100)
    assert len(at.dataframe[1].value) == 7
    at.text_input(key="issuer_search").set_value("missing-issuer-99999").run()
    assert at.info and not at.dataframe
    at.button(key="reset_radar").click().run()
    assert not at.exception and at.metric[0].value == "110"


def test_loop_filter_and_bad_upload():
    at = open_page("rings")
    assert at.metric[0].value == "2"
    at.slider[1].set_value(99).run()
    assert at.metric[0].value == "0" and not at.exception
    at.file_uploader[0].upload("bad.json", b"[]").run()
    assert at.error and not at.exception


def test_account_activity_without_a_matching_loop():
    at = open_page("rings")
    at.selectbox(key="focus_account").set_value("K13").run()
    assert at.metric[0].value == "0" and at.info
    assert set(at.dataframe[0].value["From"]) == {"K12", "K13"}
    at.selectbox(key="focus_account").set_value("B32").run()
    assert at.metric[0].value == "1"
    assert list(at.dataframe[0].value["Drop (USD)"]) == [0, 100, 175]
    at.button(key="reset_rings").click().run()
    assert at.metric[0].value == "2" and not at.exception


def test_call_threshold_and_switch():
    at = open_page("calls")
    assert at.metric[1].value == "1"
    at.slider[0].set_value(35).run()
    assert at.metric[1].value == "5"
    at.segmented_control[0].set_value("Compare two clips").run()
    assert len(at.file_uploader) == 2 and not at.exception


def test_call_review_groups_distinguish_misses_and_unpriced_calls():
    at = open_page("calls")
    at.segmented_control(key="call_filter").set_value("Misses").run()
    assert len(at.selectbox(key="event").options) == 5
    at.slider(key="threshold").set_value(100)
    at.segmented_control(key="call_filter").set_value("Flagged").run()
    assert at.info and not at.selectbox and at.metric[2].value == "8 / 14"
    at.segmented_control(key="call_filter").set_value("Missing prices").run()
    assert "AES" in at.info[0].value and at.metric[0].value == "14 of 15"
    at.button(key="reset_threshold").click().run()
    assert at.metric[1].value == "1" and not at.exception


def test_ocr_upload_when_installed():
    if not Path(".cache/eng.traineddata").is_file():
        pytest.skip("optional Tesseract dictionary")
    pytest.importorskip("tesserocr")
    at = open_page("inflation")
    at.file_uploader[0].upload("earlier.png", (DATA / "before.png").read_bytes()).run()
    at.button(key="read_before").click().run()
    assert not at.exception and at.metric[0].value == "+5.75%"
