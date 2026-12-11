import importlib.util
import sys
import types
from pathlib import Path


def test_docs_conftest_import_fallback_for_old_sybil(monkeypatch):
    """Cover the ImportError fallback in docs/conftest.py."""
    fake = types.ModuleType("sybil.parsers.codeblock")

    class CodeBlockParser:
        def __init__(self, *args, **kwargs):
            self.args = args
            self.kwargs = kwargs

    fake.CodeBlockParser = CodeBlockParser
    # Ensure PythonCodeBlockParser is absent so the try branch fails.
    monkeypatch.setitem(sys.modules, "sybil.parsers.codeblock", fake)

    path = Path(__file__).resolve().parents[1] / "docs" / "conftest.py"
    spec = importlib.util.spec_from_file_location("docs_conftest_fallback", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)

    assert mod.PythonCodeBlockParser is CodeBlockParser
