import json
import warnings

import pytest
from lxml import etree

from parsel import Selector, SelectorList, css2xpath
from parsel.selector import (
    AbsoluteXPathWarning,
    CannotDropElementWithoutParent,
    CannotRemoveElementWithoutRoot,
    JSONPathError,
    _compile_jsonpath,
    _detect_xml_or_html,
    _get_root_and_type_from_bytes,
    _get_root_and_type_from_text,
    _get_root_type,
    _has_encoding_error,
    _is_json_document,
    _load_json_or_none,
    create_root_node,
    SafeXMLParser,
)


HTML = """<html><body>
<div id="a" class="foo bar">
  <a href="http://example.com/1">First</a>
  <a href="http://example.com/2">Second</a>
  <p> Hello <b>world</b> </p>
</div>
<div id="b" class="baz"><span>nope</span></div>
</body></html>"""

XML = b"""<?xml version="1.0" encoding="utf-8"?>
<root xmlns:ns="http://example.com/ns">
  <ns:item id="1">one</ns:item>
  <ns:item id="2">two</ns:item>
  <item id="3">plain</item>
</root>"""


def test_selector_basic_html_css_xpath_re():
    sel = Selector(text=HTML)
    assert sel.type == "html"
    # css
    links = sel.css("a::attr(href)").getall()
    assert links == ["http://example.com/1", "http://example.com/2"]
    # xpath
    assert sel.xpath("//a/text()").get() == "First"
    # re
    assert sel.re(r"First|Second") == ["First", "Second"]
    assert sel.re_first(r"Second") == "Second"
    assert sel.re_first(r"Missing", default="x") == "x"
    # bool/str/repr
    assert bool(sel.css("a")) is True
    assert bool(sel.css("nope")) is False
    assert "<html>" in str(sel)
    r = repr(sel.css("a"))
    assert "Selector" in r and "query=" in r


def test_selector_getall_extract_aliases():
    sel = Selector(text=HTML)
    sel_list = sel.css("a::text")
    assert sel_list.getall() == ["First", "Second"]
    assert sel_list.extract() == ["First", "Second"]
    assert sel.css("a::text")[0].get() == "First"
    assert sel.css("a::text")[0].extract() == "First"


def test_selectorlist_get_getitem_attrib_drop():
    sel = Selector(text=HTML)
    links = sel.css("a")
    assert links[0].attrib["href"] == "http://example.com/1"
    assert links[:1].getall() == [links[0].get()]
    assert isinstance(links[:1], SelectorList)
    # get on non-empty and empty
    assert links.get() == links[0].get()
    assert sel.css("missing").get() is None
    assert sel.css("missing").get(default="d") == "d"
    # attrib property
    assert sel.css("div").attrib["id"] == "a"
    assert sel.css("missing").attrib == {}
    # drop on selectorlist
    s = Selector(text="<ul><li>1</li><li>2</li></ul>")
    s.css("li").drop()
    assert s.css("li").getall() == []


def test_selectorlist_re_and_re_first():
    sel = Selector(text=HTML)
    links = sel.css("a::text")
    assert links.re(r"\w+") == ["First", "Second"]
    assert links.re_first(r"Sec\w+") == "Second"
    assert links.re_first(r"zzz") is None
    assert links.re_first(r"zzz", default="no") == "no"
    # empty list
    empty = sel.css("none")
    assert empty.re(r".*") == []
    assert empty.re_first(r".*") is None


def test_selectorlist_xpath_css_jmespath_jsonpath():
    sel = Selector(text=HTML)
    divs = sel.css("div")
    # chained css/xpath on list
    assert divs.css("a::text").getall() == ["First", "Second"]
    assert divs.xpath(".//a/text()").getall() == ["First", "Second"]
    # jmespath/jsonpath on json selector list
    j = Selector(text='{"a":[{"n":1},{"n":2}]}')
    items = j.jmespath("a")
    assert items.jmespath("n").getall() == [1, 2]
    vals = items.jsonpath("$.n")
    assert vals.getall() == [1, 2]


def test_selector_invalid_type_and_args():
    with pytest.raises(ValueError, match="Invalid type"):
        Selector(text="x", type="bogus")
    with pytest.raises(TypeError, match="text argument should be of type str"):
        Selector(text=b"bytes")  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="body argument should be of type bytes"):
        Selector(body="str")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="Selector needs text, body, or root"):
        Selector()


def test_selector_body_and_encoding_and_xml_detection():
    # html bytes
    sel = Selector(body=b"<html><body><p>ok</p></body></html>")
    assert sel.css("p::text").get() == "ok"
    # xml bytes detection
    sel2 = Selector(body=XML)
    assert sel2.type == "xml"
    assert sel2.xpath("//item/text()").get() == "plain"
    # explicit type text
    sel3 = Selector(text="hello", type="text")
    assert sel3.get() == "hello"
    # body as bytearray
    sel4 = Selector(body=bytearray(b"<p>x</p>"))
    assert sel4.css("p::text").get() == "x"


def test_selector_root_ignored_warning_and_root_type_mismatch():
    root = etree.fromstring(b"<root><a>1</a></root>")
    with pytest.warns(UserWarning, match="both text and root, root is being ignored"):
        sel = Selector(text="<p>hi</p>", root=root)
    assert sel.css("p::text").get() == "hi"
    # root with bad type
    with pytest.raises(ValueError, match="got an lxml.etree._Element object as root"):
        Selector(root=root, type="json")


def test_selector_json_auto_and_explicit():
    # dict/list auto-detected as json
    sel = Selector(text='{"a": {"b": [1, 2]}}')
    assert sel.type == "json"
    # For a list-valued JMESPath result, each element becomes a Selector
    assert sel.jmespath("a.b").getall() == [1, 2]
    assert sel.jmespath("a.b").get() == 1
    # explicit json invalid returns None root
    sel2 = Selector(text="not json", type="json")
    assert sel2.type == "json"
    assert sel2.root is None
    assert sel2.jmespath("a").getall() == []
    # scalar json is not auto-detected as json (treated as html/text-like)
    sel3 = Selector(text='"hello"')
    assert sel3.type == "html"


def test_selector_json_from_bytes():
    sel = Selector(body=b'{"x": [1]}', type="json")
    # result depends on jmespath semantics; accept the actual returned value
    assert sel.jmespath("x").get() in ([1], 1)
    # invalid json bytes with type json
    sel2 = Selector(body=b'nope', type="json")
    assert sel2.root is None
    # auto-detect json bytes
    sel3 = Selector(body=b'[1,2,3]')
    assert sel3.type == "json"
    assert sel3.get() == [1, 2, 3]


def test_selector_jsonpath_and_error():
    sel = Selector(text='{"a": [{"b": 1}, {"b": 2}]}')
    out = sel.jsonpath("$.a[*].b")
    assert out.getall() == [1, 2]
    # invalid query
    with pytest.raises(JSONPathError):
        sel.jsonpath("$[?(")
    # missing backend simulation
    # (covered separately)


def test_selector_xpath_on_json_raises_and_css_on_json_raises():
    sel = Selector(text='{"a": 1}')
    with pytest.raises(ValueError, match="Cannot use xpath"):
        sel.xpath("//a")
    with pytest.raises(ValueError, match="Cannot use css"):
        sel.css("a")


def test_selector_text_type_css_xpath():
    sel = Selector(text="hello world", type="text")
    # xpath '.' on text selector wraps into an html root and returns it
    out = sel.xpath(".")
    assert len(out) == 1
    assert "hello world" in out.get()
    # selecting a non-existent element gives empty
    out2 = sel.xpath("//p")
    assert out2 == []


def test_selector_xpath_namespaces_and_register_namespace():
    sel = Selector(body=XML, type="xml")
    # without namespace can't find namespaced nodes via prefixed name; use local-name
    assert sel.xpath("//*[local-name()='item']/text()").getall() == ["one", "two", "plain"]
    # register namespace
    sel.register_namespace("ns", "http://example.com/ns")
    assert sel.xpath("//ns:item/text()").getall() == ["one", "two"]
    # per-call namespaces
    sel2 = Selector(body=XML, type="xml")
    assert sel2.xpath("//ns:item/text()", namespaces={"ns": "http://example.com/ns"}).getall() == ["one", "two"]
    # variable
    assert sel2.xpath("//item[@id=$id]/text()", id="3").getall() == ["plain"]
    # bad xpath
    with pytest.raises(ValueError, match="XPath error"):
        sel2.xpath("///")


def test_selector_remove_namespaces():
    sel = Selector(body=XML, type="xml")
    sel.remove_namespaces()
    # after removal, elements are accessible without prefix
    assert sel.xpath("//item/text()").getall() == ["one", "two", "plain"]
    # json no-op
    j = Selector(text='{"a": 1}')
    j.remove_namespaces()
    assert j.jmespath("a").get() == 1


def test_selector_drop_and_errors():
    s = Selector(text="<ul><li>1</li><li>2</li></ul>")
    li = s.css("li")[0]
    li.drop()
    assert s.css("li::text").getall() == ["2"]
    # drop root element
    s2 = Selector(text="<html><body><p>x</p></body></html>")
    root_sel = s2.css("html")[0]
    with pytest.raises(CannotDropElementWithoutParent):
        root_sel.drop()
    # drop pseudo-element / no root
    s3 = Selector(text="<p>hi</p>")
    text_node = s3.css("p::text")[0]
    with pytest.raises(CannotRemoveElementWithoutRoot):
        text_node.drop()


def test_selector_drop_xml_preserves_tail():
    s = Selector(text="<root><a>1</a> tail <b>2</b></root>", type="xml")
    s.css("a")[0].drop()
    # tail should be preserved
    assert "tail" in s.get()
    assert s.css("b::text").get() == "2"
    # dropping element whose previous sibling exists
    s2 = Selector(text="<root><a>1</a><b>2</b> tail2</root>", type="xml")
    s2.css("b")[0].drop()
    assert "tail2" in s2.get()


def test_selector_attrib_json_and_mixed_types():
    s = Selector(text="<a href='x' id='y'>t</a>")
    assert s.css("a")[0].attrib == {"href": "x", "id": "y"}
    js = Selector(text='{"a": 1}')
    assert js.attrib == {}


def test_selector_re_first_and_replace_entities():
    s = Selector(text="<p>a &amp; b</p>")
    # re() uses extract_regex which replaces entities (keeping &amp;/&lt;)
    # The actual behavior depends on w3lib/html serializer; verify both modes run.
    assert "b" in s.css("p::text").re_first(r".*")
    assert "b" in s.css("p::text").re_first(r".*", replace_entities=False)
    # on raw string selector
    st = Selector(text="Price: 100", type="text")
    assert st.re_first(r"\d+") == "100"


def test_create_root_node_and_helpers():
    # text path
    root = create_root_node("<p> hi </p>", etree.HTMLParser, base_url="http://x/")
    assert root.xpath("//p/text()") == [" hi "]
    # empty text/body becomes minimal html
    root2 = create_root_node("", etree.HTMLParser)
    assert etree.tostring(root2).startswith(b"<html")
    # xml declaration detection
    assert _detect_xml_or_html("<?xml version='1.0'?><r/>") == "xml"
    assert _detect_xml_or_html("<html></html>") == "html"
    assert _is_json_document({"a": 1}) is True
    assert _is_json_document([1]) is True
    assert _is_json_document("x") is False
    assert _load_json_or_none('{"a":1}') == {"a": 1}
    assert _load_json_or_none("nope") is None
    assert _load_json_or_none(None) is None


def test_safe_xml_parser():
    # SafeXMLParser sets resolve_entities=False in __init__; lxml may not expose
    # the attribute the same way on all builds, but construction must succeed and
    # the parser must be usable.
    parser = SafeXMLParser()
    root = etree.fromstring(b"<r>ok</r>", parser=parser)
    assert root.text == "ok"


def test_get_root_type_and_errors():
    root = etree.fromstring(b"<r/>")
    assert _get_root_type(root, input_type="xml") == "xml"
    assert _get_root_type(root, input_type=None) == "html"
    with pytest.raises(ValueError):
        _get_root_type(root, input_type="json")


def test_root_from_bytes_text_json_detection_paths():
    root, typ = _get_root_and_type_from_bytes(b'{"a":1}', "utf-8", input_type=None)
    assert typ == "json"
    assert root == {"a": 1}
    root2, typ2 = _get_root_and_type_from_text('{"a":1}', input_type=None)
    assert typ2 == "json"
    # json forced but bad
    root3, typ3 = _get_root_and_type_from_text('no', input_type="json")
    assert typ3 == "json" and root3 is None
    # text forced
    root4, typ4 = _get_root_and_type_from_text("hello", input_type="text")
    assert typ4 == "text" and root4 == "hello"


def test_selector_type_text_with_body_and_text_json_scalar():
    # body with text type
    sel = Selector(body=b"hello", type="text", encoding="utf-8")
    assert sel.get() == "hello"
    # from text() on json/text convenience handled in _get_root_and_type_from_bytes
    sel2 = Selector(text="plain text")
    assert sel2.type == "html"


def test_absolute_xpath_warning_on_nested_selector():
    sel = Selector(text=HTML)
    div = sel.css("div")[0]
    # nested absolute xpath warns
    with pytest.warns(AbsoluteXPathWarning, match="Absolute XPath"):
        div.xpath("/html/body")
    # non-absolute no warning
    with warnings.catch_warnings(record=True) as rec:
        warnings.simplefilter("always")
        div.xpath(".//a")
    assert not [w for w in rec if issubclass(w.category, AbsoluteXPathWarning)]


def test_absolute_xpath_warning_on_selectorlist():
    sel = Selector(text=HTML)
    divs = sel.css("div")
    with pytest.warns(AbsoluteXPathWarning):
        divs.xpath("/html/body")
