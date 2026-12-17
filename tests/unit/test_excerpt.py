from org_bloom.adapters.static_writer import excerpt


def test_blocks_end_like_sentences_and_inline_tags_leave_no_gap():
    html = '<h2>Lugny</h2><ul><li>La <a href="x.html">ville</a>, dense &amp; haute</li><li>Vraiment ?</li></ul>'
    assert excerpt(html) == "Lugny. La ville, dense & haute. Vraiment ?"


def test_long_text_is_cut_between_words():
    result = excerpt(f"<p>{'mot ' * 100}</p>")
    assert len(result) <= 160
    assert result.endswith("mot…")


def test_no_text():
    assert excerpt('<p><img src="a.png"></p><script>var a = 1</script>') == ""
