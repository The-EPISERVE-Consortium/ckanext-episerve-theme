from ckanext.episerve_theme import dates


def _pkg(created=None):
    extras = [{"key": "docker_tag", "value": "latest"}]
    if created is not None:
        extras.append({"key": "created", "value": created})
    return {"metadata_created": "2026-10-29T22:14:35.185274", "extras": extras}


def test_the_objects_own_creation_time_replaces_ckans():
    assert dates.with_created(_pkg("2026-09-02T20:27:56Z"))["metadata_created"] == "2026-09-02T20:27:56"
    assert dates.created_for(_pkg("2026-09-02 20:27:56.123+00:00")) == "2026-09-02T20:27:56"


def test_without_a_readable_created_extra_ckans_date_stays():
    for pkg in (_pkg(), _pkg(""), _pkg("yesterday")):
        assert dates.with_created(pkg)["metadata_created"] == "2026-10-29T22:14:35.185274"


def test_an_older_model_run_falls_back_to_its_run_timestamp():
    pkg = _pkg()
    pkg["extras"].append({"key": "run_timestamp", "value": "2026-09-02T20:17:42Z"})
    assert dates.with_created(pkg)["metadata_created"] == "2026-09-02T20:17:42"
    pkg["extras"].append({"key": "created", "value": "2026-09-02T20:10:00Z"})
    assert dates.created_for(pkg) == "2026-09-02T20:10:00"   # the run's own creation time comes first


def test_date_time_extras_in_ckan_form():
    from ckanext.episerve_theme.dates import as_datetime
    assert as_datetime("2026-10-30T00:00:14Z") == "2026-10-30T00:00:14"
    assert as_datetime("2026-10-30T00:45:26.682088666Z") == "2026-10-30T00:45:26"
    assert as_datetime("climate") is None and as_datetime("") is None and as_datetime(None) is None
    assert as_datetime("Q6940002821235") is None


def test_the_created_date_is_indexed_for_ordering():
    def index(**keys):
        return dates.index_created({"metadata_created": "2026-10-29T22:14:35.185274Z", **keys}).get("created_date")
    assert index() == "2026-10-29T22:14:35Z"
    assert index(extras_run_timestamp="2026-09-02T20:17:42Z") == "2026-09-02T20:17:42Z"
    assert index(extras_created="2026-09-01 08:00:00+00:00", extras_run_timestamp="2026-09-02T20:17:42Z") == "2026-09-01T08:00:00Z"
    assert index(extras_created="yesterday") == "2026-10-29T22:14:35Z"
    assert dates.index_created({}) == {}


def test_the_search_can_be_ordered_by_created():
    from pathlib import Path
    import jinja2
    templates = Path(__file__).parents[1] / "ckanext/episerve_theme/templates"
    text = (templates / "snippets/search_form.html").read_text()
    block = text[text.index("{% block search_sortby %}"):text.index("{% endblock %}", text.index("{% block search_sortby %}"))]
    env = jinja2.Environment(autoescape=True)
    tpl = env.from_string(block.replace("{% block search_sortby %}", ""))
    sorting = [("Relevance", "score desc, metadata_modified desc")]
    html = tpl.render(sorting=sorting, form_id="organization-datasets-search-form", sorting_selected="created_date desc", _=lambda t: t)
    assert '<option value="created_date desc" selected="selected">Created</option>' in html
    other = tpl.render(sorting=[("Name", "name asc")], form_id="organization-search-form", sorting_selected="", _=lambda t: t)
    assert "created_date" not in other and '<option value="name asc">Name</option>' in other
