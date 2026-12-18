"""Tests for pipeline/data_dictionary.py (Step 14). Needs PostgreSQL."""

from pipeline import data_dictionary


def test_every_schema_and_table_is_in_the_dictionary(db):
    text = data_dictionary.build_dictionary(db)
    for schema in data_dictionary.SCHEMAS:
        assert f"## Schema `{schema}`" in text
    # one "###" heading per table in the six schemas
    table_count = db.execute(
        "SELECT count(*) FROM information_schema.tables "
        "WHERE table_schema = ANY(%s) AND table_type = 'BASE TABLE'",
        [list(data_dictionary.SCHEMAS)],
    ).fetchone()[0]
    assert text.count("\n### ") == table_count


def test_every_column_has_a_description(db):
    text = data_dictionary.build_dictionary(db)
    rows = [line for line in text.splitlines() if line.startswith("| `")]
    assert len(rows) > 200
    # a column without COMMENT ON would end with an empty last cell
    assert [line for line in rows if line.endswith("|  |")] == []


def test_markdown_special_characters_are_escaped():
    assert data_dictionary.clean("a | b\nc") == "a \\| b c"
    assert data_dictionary.clean(None) == ""
