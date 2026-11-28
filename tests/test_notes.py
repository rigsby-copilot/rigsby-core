from rigsby_core import notes


def test_any_line_is_a_note_with_or_without_a_bullet():
    text = "# Rigsby\n\nbounce\n- hello\n* tea, not coffee\n<!-- a comment -->\n-\n"
    assert notes.notes(text) == ["bounce", "hello", "tea, not coffee"]


def test_forget_counts_the_same_notes():
    text = "# Rigsby\nbounce\n- hello\n"
    remaining, removed = notes.without_note(text, 1)
    assert removed == "bounce" and remaining == "# Rigsby\n- hello\n"
    assert notes.without_note(remaining, 1) == ("# Rigsby\n", "hello")


def test_new_notes_are_bullets():
    assert notes.with_note("bounce", "hello") == "bounce\n- hello\n"
