from chess_coach.db import Database
from chess_coach.ingest import ingest_pgn
from chess_coach.openings import classify_game, import_openings

PGN = """[Event "Test"]
[White "A"]
[Black "B"]
[Result "*"]

1. d4 d5 2. Nf3 Nf6 *
"""


def test_opening_import_classifies_transposition(tmp_path) -> None:
    dataset = tmp_path / "openings.tsv"
    dataset.write_text(
        "eco\tname\tmoves\nD00\tQueen's Pawn\td4 d5 Nf3 Nf6\n"
        "A00\tTransposed Queen's Pawn\tNf3 Nf6 d4 d5\n",
        encoding="utf-8",
    )
    db = Database(":memory:")
    db.initialize()
    ingest_pgn(db, PGN)
    game_id = db.connection.execute("SELECT id FROM games").fetchone()[0]

    assert import_openings(db, dataset, version="test-1", source_url="cc0://test") == 2
    result = classify_game(db, game_id, version="test-1", source_url="cc0://test")

    assert result["matched"] is True
    assert result["confidence"] == 1.0
    assert result["name"] in {"Queen's Pawn", "Transposed Queen's Pawn"}
    assert db.connection.execute("SELECT COUNT(*) FROM opening_edges").fetchone()[0] >= 4

    # Compare both replay paths on the same transpositions, branches and shorter prefix.
    from contextlib import closing

    import pytest

    from chess_coach.opening_rows import _rows
    from chess_coach.opening_snapshot import _SnapshotPath
    from chess_coach.openings import _import_rows, import_rows

    source = {"version": "test-1", "source_url": "cc0://test"}
    rows = _rows(dataset)
    branches = [
        {"name": "Long", "pgn": "1. d4 d5 2. Nf3 Nf6 3. c4"},
        {"name": "Short", "pgn": "1. d4 d5"},
        {"name": "Other", "pgn": "1. d4 d5 2. c4"},
    ]

    def stored(database):
        return [
            database.connection.execute(query).fetchall()
            for query in (
                "SELECT id, version, source_url, content_revision FROM opening_datasets",
                "SELECT * FROM opening_nodes ORDER BY id",
                "SELECT rowid, * FROM opening_edges ORDER BY rowid",
            )
        ]

    with closing(Database(":memory:")) as bundled:
        bundled.initialize()
        for batch, revision in ((rows, 1), (branches, 2), (branches, 2)):
            assert import_rows(db, batch, **source) == len(batch)
            count = _import_rows(bundled, batch, position_keys=_SnapshotPath().keys, **source)
            assert count == len(batch)
            assert stored(bundled) == stored(db)
            revisions = bundled.connection.execute("SELECT content_revision FROM opening_datasets")
            assert revisions.fetchone()[0] == revision

        invalid = [
            {"name": "New", "pgn": "1. d4 d5 2. Nc3"},
            {"name": "Illegal", "pgn": "1. d4 d5 2. e5"},
        ]
        with pytest.raises(ValueError, match="opening row 2: opening row contains an invalid PGN"):
            _import_rows(bundled, invalid, position_keys=_SnapshotPath().keys, **source)
        assert not bundled.connection.in_transaction
        assert stored(bundled) == stored(db)


def test_invalid_dataset_rolls_back(tmp_path) -> None:
    dataset = tmp_path / "bad.tsv"
    dataset.write_text("eco\tname\tmoves\nC20\tBad\te4 not-a-move\n", encoding="utf-8")
    db = Database(":memory:")
    db.initialize()

    import pytest

    with pytest.raises(ValueError):
        import_openings(db, dataset, version="bad", source_url="cc0://bad")
    assert db.connection.execute("SELECT COUNT(*) FROM opening_datasets").fetchone()[0] == 0
