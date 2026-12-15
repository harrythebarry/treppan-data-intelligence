"""The rules that decide a verdict. Pure code: no figure is read and no model is asked."""

import pytest

from app.modules.evidence.verdicts import (
    CANNOT_CHECK,
    CONTRADICTED,
    NOT_YET,
    SUPPORTED,
    Check,
    names_another,
    of_figure,
    overall,
)


def checks(*verdicts):
    return [Check("mail", v, "words") for v in verdicts]


@pytest.mark.parametrize(("found", "verdict"), [
    ((SUPPORTED, SUPPORTED), SUPPORTED), ((SUPPORTED, CONTRADICTED), CONTRADICTED), ((SUPPORTED, NOT_YET), NOT_YET),
    ((SUPPORTED, CANNOT_CHECK), NOT_YET), ((CANNOT_CHECK, CANNOT_CHECK), CANNOT_CHECK), ((), CANNOT_CHECK),
    ((NOT_YET, CANNOT_CHECK), NOT_YET)])
def test_one_thing_against_it_contradicts_and_only_everything_found_supports(found, verdict):
    assert overall(checks(*found)) == verdict


@pytest.mark.parametrize(("loads", "verdict"), [
    (["met", "met"], SUPPORTED), (["met", "not_met"], NOT_YET), (["met"], NOT_YET), (["not_met", "met"], CONTRADICTED),
    (["under_review", "met"], CANNOT_CHECK), ([], CANNOT_CHECK), (["met", "under_review"], NOT_YET)])
def test_a_figure_reaches_its_target_only_when_two_loads_agree(loads, verdict):
    assert of_figure(loads) == verdict


@pytest.mark.parametrize(("loads", "verdict"), [
    (["met"], SUPPORTED), (["met", "not_met"], SUPPORTED), (["not_met", "met"], CONTRADICTED), (["under_review"], CANNOT_CHECK)])
def test_once_the_task_is_done_one_load_is_enough(loads, verdict):
    assert of_figure(loads, done=True) == verdict


@pytest.mark.parametrize(("words", "verdict", "dropped"), [
    ("The claim is supported by the ledger.", CONTRADICTED, True), ("The claim is contradicted.", SUPPORTED, True),
    ("The claim is not supported.", SUPPORTED, True), ("It is supported.", SUPPORTED, False),
    ("It is not yet supported.", NOT_YET, False), ("It is not yet supported.", SUPPORTED, True),
    ("Collections fell in October.", CONTRADICTED, False)])
def test_words_that_name_another_verdict_are_noticed(words, verdict, dropped):
    assert names_another(words, verdict) is dropped
