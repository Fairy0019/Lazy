from lazyquiz.textnorm import clean_multiline, clean_text, nfkc, normalize_line, preview, smart_join


def test_normalize_line_collapses_whitespace_and_invisible_chars():
    assert normalize_line("  1.\u3000下列\u00a0题目  ") == "1. 下列 题目"
    assert normalize_line("a\u200bb\ufeffc") == "abc"
    assert normalize_line(None) == ""


def test_clean_text_flattens_newlines():
    assert clean_text("第一行\n第二行\t结束") == "第一行 第二行 结束"


def test_clean_multiline_keeps_paragraph_breaks():
    text = "第一段  \n\n\n\n第二段\n\n"
    assert clean_multiline(text) == "第一段\n\n第二段"


def test_smart_join_cjk_has_no_space_but_latin_does():
    assert smart_join(["这是", "中文"]) == "这是中文"
    assert smart_join(["hello", "world"]) == "hello world"
    assert smart_join(["中文", "English"]) == "中文English"
    assert smart_join(["选项（", "甲", "）"]) == "选项（甲）"


def test_nfkc_and_preview():
    assert nfkc("ＡＢＣ１２") == "ABC12"
    assert preview("一二三四五六七八九十", limit=5) == "一二三四…"
    assert preview("短题", limit=5) == "短题"
