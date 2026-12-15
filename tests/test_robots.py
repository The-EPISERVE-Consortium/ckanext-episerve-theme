"""robots.txt keeps crawlers off the endless search and filter URLs."""
import re
import urllib.robotparser
from pathlib import Path

import jinja2

TEMPLATE = Path(__file__).parents[1] / 'ckanext/episerve_theme/templates/home/robots.txt'
# CKAN's own home/robots.txt (2.11), which the theme extends.
CORE = """User-agent: *
{% block all_user_agents -%}
Disallow: /dataset/rate/
Disallow: /revision/
Disallow: /dataset/*/history
Disallow: /api/
Crawl-Delay: 10
{%- endblock %}

{% block additional_user_agents -%}
{%- endblock %}
"""


def render():
    """Render the theme's robots.txt on top of CKAN's."""
    source = TEMPLATE.read_text().replace('{% ckan_extends %}', '{% extends "core.txt" %}')
    env = jinja2.Environment(loader=jinja2.DictLoader({'core.txt': CORE, 'robots.txt': source}))
    return env.get_template('robots.txt').render()


def allowed(text, path):
    """Whether a crawler may fetch ``path``, with Google's longest-match rule and ``*`` wildcards."""
    best = (-1, True)
    for kind, rule in re.findall(r'(?m)^(Allow|Disallow):\s*(\S+)', text):
        if re.match(re.escape(rule).replace(r'\*', '.*'), path) and len(rule) > best[0]:
            best = (len(rule), kind == 'Allow')
    return best[1]


def test_search_and_filter_pages_are_off_limits():
    text = render()
    assert 'Crawl-Delay: 10' in text and 'Disallow: /api/' in text
    for path in ('/dataset/?res_format=CSV&res_format=YAML', '/dataset/?q=&res_format=LOG',
                 '/organization/episerve?groups=type-model-run', '/group/type-model-run?sort=title'):
        assert not allowed(text, path), path
    for path in ('/dataset/', '/dataset/?page=2', '/dataset/q1797061214149', '/organization/episerve'):
        assert allowed(text, path), path


def test_python_robots_parser_reads_it():
    parser = urllib.robotparser.RobotFileParser()
    parser.parse(render().splitlines())
    assert parser.crawl_delay('ElevenlabsCrawler') == 10
    assert not parser.can_fetch('SemrushBot', '/dataset/?res_format=CSV')
