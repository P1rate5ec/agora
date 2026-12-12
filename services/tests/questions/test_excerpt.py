from tests.questions.helpers import ask, listing
from agora.modules.questions.views import EXCERPT, _excerpt, has_code


def test_fences_are_not_flattened_into_prose():
    body = "Why does this fail?\n\n```python\nfor i in range(3):\n    print(i)\n```\n\nIt  worked   yesterday."
    assert _excerpt(body) == "Why does this fail? It worked yesterday."
    assert has_code(body)


def test_code_only_body_gives_empty_excerpt_and_flag():
    assert _excerpt("```\nx = 1\n```") == ""
    assert has_code("```\nx = 1\n```")
    assert not has_code("plain text with `inline` code")


def test_unclosed_fence_and_inline_code_backticks():
    assert _excerpt("Try `foo()` first\n```\nunclosed") == "Try foo() first"


def test_truncates_on_word_boundary():
    out = _excerpt("word " * 200)
    assert out.endswith("…") and len(out) <= EXCERPT and not out[:-1].endswith("wor")
    assert out[:-1].split()[-1] == "word"


def test_list_items_carry_excerpt_and_has_code(client, db, make_user):
    u = make_user("Asker")
    ask(client, u, title="Mixed question about loops", body="Loop trouble.\n```\nfor x in y: pass\n```")
    ask(client, u, title="Only code question here", body="```\nx = 1\n```")
    items = {i["title"]: i for i in listing(client, u)}
    assert items["Mixed question about loops"]["excerpt"] == "Loop trouble."
    assert items["Mixed question about loops"]["has_code"] is True
    assert items["Only code question here"]["excerpt"] == ""
    assert items["Only code question here"]["has_code"] is True
