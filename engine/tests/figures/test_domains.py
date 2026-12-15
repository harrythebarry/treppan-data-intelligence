"""Every catalogue measure and analytics view belongs to a data domain."""

from app.domain import registry_model
from app.modules.figures.domains import measure_domains, view_domains
from app.platform.actor import DOMAINS


def test_no_measure_is_without_a_domain_and_none_has_two():
    model = registry_model()
    domains = measure_domains()
    assert set(model.measures) - set(domains) == set()
    assert set(domains) - set(model.measures) == set()
    assert set(domains.values()) <= set(DOMAINS)


def test_every_view_has_its_domains_and_they_include_its_measures_domains():
    model = registry_model()
    views, domains = view_domains(), measure_domains()
    assert set(views) == set(model.views)
    # Treasury's projections are cash figures read from customers' and suppliers' open items: the
    # figure is cash, the rows behind it need receivables or payables.
    projections = {"SCHEDULED_RECEIPTS", "SCHEDULED_PAYMENTS"}
    for measure_id, measure in model.measures.items():
        assert measure_id in projections or domains[measure_id] in views[measure["view"]], measure_id


def test_the_gate_reads_each_domain_with_its_own_rows_and_several_with_what_all_cover(client):
    import pytest

    from app.modules.figures.domains import (
        at_level,
        domains_of_measures,
        domains_of_views,
        reading_scope,
    )
    from app.platform.actor import Actor, ScopeGrant, acting_as, system_actor
    from app.platform.errors import DataError

    dev, hos = (ScopeGrant("Development", None),), (ScopeGrant("Hospitality", None),)
    trt = (ScopeGrant("Development", ("TRT",)),)
    both = (*dev, *hos)
    actor = Actor(id="p", name="P", title="", kind="person", scope=both,
                  levels={"receivables": "export", "cash": "view", "projects": "tracked"},
                  opens={"receivables": {"export": dev, "view": hos}, "cash": {"view": trt},
                         "projects": {"tracked": both}})
    with acting_as(actor):
        assert reading_scope(["receivables"]) == both          # export includes view
        assert reading_scope(["cash"]) == trt
        assert reading_scope(["cash", "receivables"]) == trt   # the rows both cover
        assert reading_scope(["receivables"], within="*") == both
        assert reading_scope(["receivables"], within=hos) == hos
        with at_level("export"):
            assert reading_scope(["receivables"]) == dev
            with pytest.raises(DataError):
                reading_scope(["cash"])
        for closed in (["projects"], ["vat"], ["receivables", "vat"], []):
            with pytest.raises(DataError) as refused:
                reading_scope(closed)
            assert refused.value.code == "out_of_scope"
        with pytest.raises(DataError):
            reading_scope(["cash"], within=hos)
        with at_level("tracked"):
            assert reading_scope(["projects"]) == both
    with acting_as(system_actor("system:verify")):
        assert reading_scope(["vat"]) == "*"
    assert domains_of_measures(["AR_OPEN", "FREE_CASH"]) == ("receivables", "cash")
    assert domains_of_views(["v_project_exposure"]) == ("projects", "cash", "receivables")
    with pytest.raises(DataError):
        domains_of_views(["v_not_listed"])
