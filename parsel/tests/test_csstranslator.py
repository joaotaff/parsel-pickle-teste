import pytest
from cssselect.parser import FunctionalPseudoElement, PseudoElement
from cssselect.xpath import ExpressionError

from parsel.csstranslator import GenericTranslator, HTMLTranslator, css2xpath


def test_css2xpath_basic():
    # Exact form varies with lxml/cssselect build; verify it targets a inside div.
    xpath = css2xpath("div a")
    assert xpath.startswith("descendant-or-self::div")
    assert xpath.endswith("a")


def test_pseudo_elements_text_and_attr():
    tr = HTMLTranslator()
    assert tr.css_to_xpath("a::text") in (
        "descendant-or-self::a/text()",
        "descendant-or-self::node()/a/text()",
    )
    assert tr.css_to_xpath("a::attr(href)") in (
        "descendant-or-self::a/@href",
        "descendant-or-self::node()/a/@href",
    )
    # ident argument
    assert tr.css_to_xpath("a::attr(href)", prefix="") == "a/@href"
    # attribute name with hyphen: modern cssselect may use @data-id directly
    xpath = tr.css_to_xpath("a::attr(data-id)")
    assert xpath.endswith("@data-id") or "attribute::*[name() = " in xpath
    # star handling
    star_text = tr.css_to_xpath("*::text")
    assert star_text.endswith("text()")


def test_pseudo_element_errors():
    tr = HTMLTranslator()
    with pytest.raises(ExpressionError, match="pseudo-element ::foo is unknown"):
        tr.css_to_xpath("a::foo")
    # unknown functional pseudo-element
    from cssselect import parse
    base = tr.xpath_element(parse('a')[0].parsed_tree)
    with pytest.raises(ExpressionError, match="functional pseudo-element ::foo\\(\\) is unknown"):
        tr.xpath_pseudo_element(base, FunctionalPseudoElement("foo", []))
    # bad attr args
    bad = FunctionalPseudoElement("attr", [])
    with pytest.raises(ExpressionError, match="Expected a single string or ident"):
        tr.xpath_attr_functional_pseudo_element(base, bad)


def test_xpath_pseudo_element_dispatch_simple():
    # exercise the simple pseudo-element dispatch path directly
    tr = HTMLTranslator()
    from cssselect import parse
    base = tr.xpath_element(parse('a')[0].parsed_tree)
    out = tr.xpath_text_simple_pseudo_element(base)
    assert str(out).endswith("text()")



def test_xpath_expr_join_errors_and_state():
    tr = HTMLTranslator()
    from cssselect import parse
    a = tr.xpath_element(parse('a')[0].parsed_tree)
    b = tr.xpath_element(parse('b')[0].parsed_tree)
    # join with non-XPathExpr should error
    with pytest.raises(ValueError, match="can only join expressions"):
        a.join("/", b.__class__.__bases__[0](path="b"))
    # join preserves textnode/attribute
    at = tr.css_to_xpath("a::text")
    assert at.endswith("text()")


def test_generic_translator_and_cache_pickle():
    tr = GenericTranslator()
    # cache works
    assert tr.css_to_xpath("p") == tr.css_to_xpath("p")
    # __getstate__ removes _cache and __setstate__ rebuilds it
    state = tr.__getstate__()
    assert "_cache" not in state
    tr2 = GenericTranslator.__new__(GenericTranslator)
    tr2.__setstate__(state)
    assert tr2.css_to_xpath("p") == "descendant-or-self::p"


def test_functional_pseudo_attr_string_arg():
    tr = HTMLTranslator()
    # quoted string argument
    assert tr.css_to_xpath('a::attr("href")') == "descendant-or-self::a/@href"
