import pytest
from lxml import etree

from parsel import Selector
from parsel.xpathfuncs import set_xpathfunc, has_class, setup
from parsel.selector import _compile_xpath


def test_has_class_function_in_xpath():
    sel = Selector(text='<p class="foo bar-baz">x</p><p class="foo">y</p>')
    # setup() is called on import, but ensure it's active
    setup()
    assert sel.xpath("//p[has-class('foo')]/text()").getall() == ["x", "y"]
    assert sel.xpath("//p[has-class('foo','bar-baz')]/text()").getall() == ["x"]
    assert sel.xpath("//p[has-class('nope')]/text()").getall() == []


def test_has_class_error_cases():
    sel = Selector(text='<p class="foo">x</p>')
    setup()
    with pytest.raises(ValueError, match="must have at least 1 argument"):
        sel.xpath("//p[has-class()]")
    with pytest.raises(ValueError, match="arguments must be strings"):
        sel.xpath("//p[has-class(1)]")


def test_has_class_no_class_attr_returns_false():
    sel = Selector(text='<p>x</p>')
    setup()
    assert sel.xpath("//p[has-class('foo')]").getall() == []


def test_set_xpathfunc_register_and_remove():
    def myfunc(context, a):
        return a == "ok"

    set_xpathfunc("myfunc", myfunc)
    sel = Selector(text="<p>v</p>")
    assert sel.xpath("myfunc('ok')").get() == "1" or sel.xpath("myfunc('ok')").get() is True
    # remove
    set_xpathfunc("myfunc", None)
    # after removal, calling should raise
    with pytest.raises(Exception):
        # need fresh expression; clear cache already done by set_xpathfunc
        Selector(text="<p>v</p>").xpath("myfunc('ok')")


def test_setup_idempotent():
    setup()
    setup()
    sel = Selector(text='<p class="a">x</p>')
    assert sel.xpath("//p[has-class('a')]/text()").get() == "x"
