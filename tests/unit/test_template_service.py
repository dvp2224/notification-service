import pytest

from app.services.template_service import TemplateRenderError, render


def test_render_substitutes_variables():
    result = render("Hello {{name}}, order {{order_id}} shipped", {"name": "Ada", "order_id": "123"})
    assert result == "Hello Ada, order 123 shipped"


def test_render_missing_variable_raises():
    with pytest.raises(TemplateRenderError):
        render("Hello {{name}}", {})


def test_render_no_placeholders_returns_unchanged():
    assert render("just plain text", {}) == "just plain text"


def test_render_tolerates_whitespace_in_braces():
    assert render("Hi {{ name }}", {"name": "Ada"}) == "Hi Ada"
