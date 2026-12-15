"""Evidence tokens: the model writes references, the backend writes the formatted figures."""

from datetime import date

import pytest

from app.ai import context_values, narrative_evidence, resolve_narrative
from app.errors import ServiceError
from app.formatting import format_value
from tests.fakes import InventingModel

MONEY = {"unit": "AED", "format": "money", "numeric": True, "label": "Outstanding"}
DATASET = {
    "columns": ["project", "month", "ar_open", "collections_vs_plan", "dso", "lines"],
    "column_metadata": {
        "project": {"format": "text", "label": "Project"},
        "month": {"format": "date", "dimension": "month", "label": "Month"},
        "ar_open": MONEY,
        "collections_vs_plan": {"unit": "%", "format": "percent", "numeric": True},
        "dso": {"unit": "days", "format": "number", "numeric": True},
        "lines": {"unit": "lines", "format": "number", "numeric": True},
    },
    "rows": [{"project": "Tower 2", "month": "2026-10-01", "ar_open": "7204551.10",
              "collections_vs_plan": "91.73", "dso": "47.0", "lines": 1204}],
}


def resolved(text, datasets=(DATASET,), values=None):
    facts, _, _ = narrative_evidence(list(datasets), values)
    return resolve_narrative({"headline": "Receivables", "paragraphs": [text]},
                             facts)["paragraphs"][0]


@pytest.mark.parametrize("value,meta,expected", [
    ("7204551.10", MONEY, "AED 7,204,551"),
    ("-1234567.49", MONEY, "-AED 1,234,567"),
    ("512.4", MONEY, "AED 512.40"),
    ("91.73", {"unit": "%"}, "91.7%"),
    ("2026-10-15", {"format": "date"}, "15 Oct 2026"),
    ("2026-10-01", {"format": "date", "dimension": "month"}, "Oct 2026"),
    (date(2026, 10, 1), {"format": "date"}, "1 Oct 2026"),
    (1204, {"numeric": True}, "1,204"),
    ("12345678", {"numeric": True, "format": "number"}, "12,345,678"),
    ("Lake Central", {"format": "text"}, "Lake Central"),
    (None, MONEY, "not supplied"),
])
def test_values_read_the_international_way(value, meta, expected):
    assert format_value(value, meta) == expected


def test_tokens_are_written_in_formatted():
    text = resolved("{{D0_R0_PROJECT}} owes {{D0_R0_AR_OPEN}} for {{D0_R0_MONTH}}; "
                    "collections run at {{D0_R0_COLLECTIONS_VS_PLAN}} of plan, "
                    "{{D0_R0_COLLECTIONS_VS_PLAN}} percent, DSO {{D0_R0_DSO}} days.")
    assert text == ("Tower 2 owes AED 7,204,551 for Oct 2026; collections run at 91.7% of plan, "
                    "91.7%, DSO 47 days.")


def test_context_values_cover_the_as_of_date_period_and_filters():
    pub = {"as_of": date(2026, 11, 17)}
    values = context_values(pub, {"project": "TT01", "period": "this_quarter"},
                            {"date_from": "2026-10-01", "date_to": "2026-11-17"})
    text = resolved("As of {{C_AS_OF}} for {{C_FILTER_PROJECT}}, from {{C_PERIOD_START}} to "
                    "{{C_PERIOD_END}}.", values=values)
    assert text == "As of 17 Nov 2026 for TT01, from 1 Oct 2026 to 17 Nov 2026."


@pytest.mark.parametrize("text", [
    "Receivables rose 12 percent.",                 # a typed figure
    "Receivables are {{D0_R0_AR_OPEN}}%.",          # money claimed as a percentage
    "Lines: {{D0_R0_LINES}} days.",                 # a count claimed as days
    "Collections run at {{D0_R0_AR_OPEN}} percent.",
    "Receivables are $7m.",                         # a currency the data does not establish
    "Receivables are {{D0_R0_AR_OPEN}} or about USD two million.",
    "See {{D9_R0_VALUE}}.",                         # a reference that was not supplied
    "In Q3 there were {{D0_R0_LINES}} lines.",      # a digit outside the token
])
def test_invented_or_mislabelled_figures_are_rejected(text):
    with pytest.raises(ServiceError) as error:
        resolved(text)
    assert error.value.code == "ungrounded_narrative"


def test_aed_and_an_established_currency_are_allowed():
    data = dict(DATASET, columns=DATASET["columns"] + ["currency"],
                rows=[dict(DATASET["rows"][0], currency="GBP")])
    assert resolved("In AED and GBP: {{D0_R0_AR_OPEN}}.", [data]) == \
        "In AED and GBP: AED 7,204,551."
    with pytest.raises(ServiceError):
        resolved("In GBP: {{D0_R0_AR_OPEN}}.")


def test_a_model_that_invents_a_figure_fails_the_answer():
    from app.ai import explain

    with pytest.raises(ServiceError):
        explain(InventingModel(), "Receivables", [DATASET], {})


AGED = {
    "title": "Receivables by age", "columns": ["ageing_bucket", "ar_open"],
    "period": {"label": "Q3 2026", "date_from": "2026-07-01", "date_to": "2026-09-30"},
    "column_metadata": {"ageing_bucket": {"format": "text", "label": "Ageing bucket"},
                        "ar_open": dict(MONEY, label="Receivables over 90 days")},
    "rows": [{"ageing_bucket": "Over 90 days", "ar_open": "1234567.49"},
             {"ageing_bucket": "1-30 days", "ar_open": "99"}],
}


@pytest.mark.parametrize("text,expected", [
    ("Receivables over 90 days stand at {{D0_R0_AR_OPEN}}.",
     "Receivables over 90 days stand at AED 1,234,567."),
    ("Most of it is over 90 days old.", "Most of it is over 90 days old."),
    ("In Q3 2026 the 1-30 days bucket held {{D0_R1_AR_OPEN}}; Q3 was quiet.",
     "In Q3 2026 the 1-30 days bucket held AED 99; Q3 was quiet."),
])
def test_names_with_digits_from_the_evidence_may_be_written_as_they_are(text, expected):
    assert resolved(text, [AGED]) == expected


@pytest.mark.parametrize("text", [
    "Receivables over 90 days rose 12 percent.",   # a name does not cover a typed figure
    "In Q4 receivables fell.",                     # a period the evidence does not hold
    "Receivables are 1234567.49.",                 # a figure copied without its token
])
def test_names_do_not_let_a_typed_figure_through(text):
    with pytest.raises(ServiceError):
        resolved(text, [AGED])


def test_the_period_name_has_a_reference():
    values = context_values({"as_of": date(2026, 11, 17)}, {},
                            {"label": "Q3 2026", "date_from": "2026-07-01",
                             "date_to": "2026-09-30"})
    assert resolved("For {{C_PERIOD}}: {{D0_R0_AR_OPEN}}.", [AGED], values) == \
        "For Q3 2026: AED 1,234,567."


def test_a_rejected_narrative_is_written_once_more_with_the_reason():
    from app.ai import Narrative, explain

    class SecondTime(InventingModel):
        def narrative(self, payload):
            if "rejected_draft" in payload:
                return Narrative(headline="Receivables",
                                 paragraphs=["Outstanding: {{D0_R0_AR_OPEN}}."])
            return super().narrative(payload)

    model = SecondTime()
    answer = explain(model, "Receivables", [DATASET], {})
    assert answer["paragraphs"] == ["Outstanding: AED 7,204,551."]
    retry = model.payloads[-1][1]["rejected_draft"]
    assert retry["text"] == "Receivables rose 12 percent." and "figure" in retry["reason"]


def test_words_already_written_before_a_name_are_not_repeated():
    data = {"columns": ["figure", "compared_with"],
            "column_metadata": {"figure": {"format": "text"}, "compared_with": {"format": "text"}},
            "rows": [{"figure": "Receivables over 90 days", "compared_with": "load of 10 Nov"}]}
    assert resolved("Receivables over {{D0_R0_FIGURE}} fell since the load of "
                    "{{D0_R0_COMPARED_WITH}}.", [data]) == \
        "Receivables over 90 days fell since the load of 10 Nov."


def test_a_reference_that_was_not_supplied_is_named():
    with pytest.raises(ServiceError) as error:
        resolved("See {{D9_R0_VALUE}}.")
    assert "{{D9_R0_VALUE}}" in error.value.message
