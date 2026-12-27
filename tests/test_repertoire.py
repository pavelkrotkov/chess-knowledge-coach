"""Behavioral coverage of the private, descriptive repertoire."""

from contextlib import closing

import pytest

from chess_coach.db import Database
from chess_coach.ingest import ingest_pgn
from chess_coach.openings import import_openings
from chess_coach.pipeline_config import PipelineConfig
from chess_coach.pipeline_inputs import game_input
from chess_coach.pipeline_opening import run_opening
from chess_coach.repertoire import game_detail, repertoire_report
from chess_coach.repertoire_sources import games_for_learner
from chess_coach.web import create_app


def game(white, black, moves, result="1-0", *, second=None):
    timestamp = (
        f'[UTCDate "2026.01.01"]\n[UTCTime "00:00:{second:02}"]\n' if second is not None else ""
    )
    return f'''{timestamp}[Event "Fixture"]
[White "{white}"]
[Black "{black}"]
[Result "{result}"]
[TimeControl "600+0"]
[WhiteElo "1500"]
[BlackElo "1600"]

{moves} {result}
'''


def _repertoire_prefix_controls(db, dataset, second, loads, graph_queries, monkeypatch):
    """Compare report prefixes with full canonical hashes on the existing fixture."""
    from collections import Counter
    from types import SimpleNamespace

    import chess_coach.classification_inputs as inputs
    import chess_coach.repertoire as repertoire
    import chess_coach.repertoire_fingerprint as prefix
    import chess_coach.repertoire_game as game_module
    import chess_coach.repertoire_graph_context as graph_context
    import chess_coach.repertoire_staleness as staleness
    import chess_coach.style_projection_graph as projection
    from chess_coach.fact_fingerprint import canonical, digest
    from chess_coach.opening_classification import classify_game
    from chess_coach.recurrence_snapshot import read_snapshot
    from chess_coach.style_projection_graph import graph_scope

    connection = db.connection
    node_id = connection.execute(
        "SELECT id FROM opening_nodes WHERE dataset_id=? ORDER BY id LIMIT 1", (dataset,)
    ).fetchone()[0]
    connection.execute(
        "UPDATE opening_nodes SET eco=NULL, name=? WHERE id=?",
        ('Escaped "quote" ' + chr(92) + " slash " + chr(937), node_id),
    )
    connection.commit()
    classify_game(
        db, 2, version="test", source_url="cc0://test", classifier_version="scope-no-generation"
    )
    connection.commit()
    moves = " ".join(
        f"{number}. " + ("Nf3 Nf6" if number % 2 else "Ng1 Ng8") for number in range(1, 502)
    )
    imported = ingest_pgn(db, game("Learner", "Opponent", moves, result="*", second=4))
    assert imported["games"] == 1 and imported["positions"] == 1002
    long_game_id = connection.execute("SELECT MAX(id) FROM games").fetchone()[0]
    classify_game(
        db,
        long_game_id,
        version="test",
        source_url="cc0://test",
        classifier_version="scope-long-positions",
    )
    connection.commit()

    real_game = repertoire.game_report
    real_graph = inputs._opening_graph
    real_input = staleness.opening_input
    real_positions = inputs.position_input
    real_canonical = prefix.canonical
    real_factory = graph_context.fingerprints
    builds, positions, bases = [], [], {}
    active_dataset = [None]

    def observed_canonical(value):
        if type(value) is dict and set(value) == {"edges", "nodes"}:
            builds.append(active_dataset[0])
        return real_canonical(value)

    def observed_positions(report_db, game_id):
        rows = real_positions(report_db, game_id)
        positions.append((game_id, rows))
        return rows

    def observed_factory(report_db, graphs, check):
        callback = real_factory(report_db, graphs, check)

        def observed(dataset_id, game_id, graph, scoped):
            active_dataset[0] = dataset_id
            try:
                value = callback(dataset_id, game_id, graph, scoped)
                bases[game_id] = (dataset_id, value)
                return value
            finally:
                active_dataset[0] = None

        return observed

    def without_reuse(report_db, game_row, color, learner, *, graph_for=None):
        return real_game(report_db, game_row, color, learner)

    with monkeypatch.context() as patch:
        patch.setattr(prefix, "canonical", observed_canonical)
        patch.setattr(inputs, "position_input", observed_positions)
        patch.setattr(graph_context, "fingerprints", observed_factory)
        with monkeypatch.context() as uncached:
            uncached.setattr(repertoire, "game_report", without_reuse)
            baseline = repertoire_report(db, "learner")
        assert not builds
        classified = [item for item in baseline["games"] if item["opening"]]
        assert {item["opening"]["dataset_id"] for item in classified} == {dataset, second}
        assert any(item["opening"]["pipeline_generation"] is None for item in classified)
        assert any(item["opening"]["pipeline_generation"] is not None for item in classified)

        loads.clear()
        graph_queries.clear()
        positions.clear()
        bases.clear()
        report = repertoire_report(db, "learner")
        assert report == baseline
        assert Counter(dataset_id for _, dataset_id in loads) == {dataset: 1, second: 1}
        assert Counter(graph_queries) == {"nodes": 2, "edges": 2}
        assert Counter(builds) == {dataset: 1, second: 1}
        assert Counter(game_id for game_id, _ in positions) == Counter(
            item["id"] for item in classified
        )
        for item in classified:
            game_id = item["id"]
            rows = next(rows for observed_id, rows in positions if observed_id == game_id)
            expected_rows = [
                list(row)
                for row in connection.execute(
                    "SELECT ply, fen FROM positions WHERE game_id=? ORDER BY ply", (game_id,)
                )
            ]
            assert rows == expected_rows
        assert any(
            len(next(rows for game_id, rows in positions if game_id == item["id"]))
            > len(item["line"])
            for item in classified
        )
        long_game = next(item for item in classified if item["id"] == long_game_id)
        long_rows = next(rows for game_id, rows in positions if game_id == long_game_id)
        assert len(long_rows) == 1002 and len(long_game["moves"]) == 1000
        assert long_game["positions_truncated"] is True

        actual_graphs = {item: real_graph(db, item) for item in (dataset, second)}
        assert any(
            row[1] is None and 'Escaped "quote"' in row[2]
            for row in actual_graphs[dataset]["nodes"]
        )
        for item in classified:
            opening = item["opening"]
            dataset_id = opening["dataset_id"]
            old_base = real_input(db, item["id"], dataset_id, graph=actual_graphs[dataset_id])
            assert bases[item["id"]] == (dataset_id, old_base)
            wrapped = old_base
            if opening["pipeline_generation"] is not None:
                wrapped = digest(
                    canonical(
                        {"base": old_base, "pipeline_generation": opening["pipeline_generation"]}
                    )
                )
            assert item["classification_stale"] == (wrapped != opening["input_hash"])
            assert (
                game_detail(db, "learner", item["id"])["classification_stale"]
                == item["classification_stale"]
            )

        app = create_app(
            db_path=db.path,
            subject="learner",
            actor="reviewer",
            corpus="test",
            login="login",
            origin="https://coach.invalid",
        )
        builds.clear()
        positions.clear()
        bases.clear()
        response = app.test_client().get(
            "/repertoire",
            base_url="https://coach.invalid",
            headers={"Tailscale-User-Login": "login"},
        )
        assert response.status_code == 200 and b"/repertoire/games/1" in response.data
        assert Counter(builds) == {dataset: 1, second: 1}
        assert Counter(game_id for game_id, _ in positions) == Counter(
            item["id"] for item in classified
        )
        assert set(bases) == {item["id"] for item in classified}

        def augmented(report_db, dataset_id):
            graph = real_graph(report_db, dataset_id)
            return {**graph, "extra": "preserved", "positions": [[0, "override"]]}

        fallbacks = []

        def observed_input(report_db, game_id, dataset_id, *, graph=None):
            fallbacks.append(game_id)
            return real_input(report_db, game_id, dataset_id, graph=graph)

        with monkeypatch.context() as unusual:
            unusual.setattr(inputs, "_opening_graph", augmented)
            unusual.setattr(staleness, "opening_input", observed_input)
            with monkeypatch.context() as uncached:
                uncached.setattr(repertoire, "game_report", without_reuse)
                unusual_baseline = repertoire_report(db, "learner")
            builds.clear()
            fallbacks.clear()
            assert repertoire_report(db, "learner") == unusual_baseline
            assert not builds
            assert Counter(fallbacks) == Counter(item["id"] for item in classified)

        def shared_alias_case(shared_top, *, vanishing=False):
            owned = {}
            outcomes = []
            seen = [0]
            budget = SimpleNamespace(failed=False)

            def owned_loader(report_db, dataset_id):
                graph = real_graph(report_db, dataset_id)
                owned[dataset_id] = graph
                return graph

            def scoped_game(report_db, game_row, color, learner, *, graph_for=None):
                opening = game_module._opening(report_db, game_row["id"])
                dataset_id = opening["dataset_id"]
                if dataset_id != dataset:
                    return real_game(report_db, game_row, color, learner, graph_for=graph_for)
                seen[0] += 1
                if seen[0] == 2:
                    graph = owned[dataset]
                    external = (
                        graph if shared_top else {"nodes": graph["nodes"], "edges": graph["edges"]}
                    )
                    assert shared_top or (
                        external is not graph and external["nodes"] is graph["nodes"]
                    )

                    class VanishingScope(dict):
                        token = None

                        def __getitem__(self, key):
                            value = super().__getitem__(key)
                            if vanishing:
                                value["nodes"][0][2] += " via-mapping"
                                self.token = projection.CURRENT.set(None)
                            return value

                    mapping = VanishingScope({dataset: external})
                    with graph_scope(connection, mapping, budget):
                        external["nodes"][0][2] += ' "inside"'
                        try:
                            result = real_game(
                                report_db, game_row, color, learner, graph_for=graph_for
                            )
                            if vanishing:
                                assert projection.CURRENT.get() is None
                        finally:
                            if vanishing and mapping.token is not None:
                                projection.CURRENT.reset(mapping.token)
                else:
                    if seen[0] == 3:
                        owned[dataset]["nodes"][0][2] += " after"
                    result = real_game(report_db, game_row, color, learner, graph_for=graph_for)
                graph = owned[dataset]
                old_base = real_input(report_db, game_row["id"], dataset, graph=graph)
                wrapped = old_base
                if opening["pipeline_generation"] is not None:
                    wrapped = digest(
                        canonical(
                            {
                                "base": old_base,
                                "pipeline_generation": opening["pipeline_generation"],
                            }
                        )
                    )
                assert result["classification_stale"] == (wrapped != opening["input_hash"])
                outcomes.append(bases[game_row["id"]][1])
                return result

            bases.clear()
            with monkeypatch.context() as alias:
                alias.setattr(inputs, "_opening_graph", owned_loader)
                alias.setattr(repertoire, "game_report", scoped_game)
                repertoire_report(db, "learner")
            assert seen[0] >= 3
            assert outcomes[0] is not None and all(value is None for value in outcomes[1:])
            assert not budget.failed

        shared_alias_case(True)
        shared_alias_case(False)
        shared_alias_case(True, vanishing=True)
        assert repertoire_report(db, "learner") == baseline

        with read_snapshot(db):
            graph = inputs.opening_graph(db, dataset)
            second_graph = inputs.opening_graph(db, second)
            unusual = {**graph, "extra": "preserved", "positions": [[0, "override"]]}
            budget = SimpleNamespace(failed=False)
            with graph_scope(connection, {dataset: unusual, second: second_graph}, budget):
                with monkeypatch.context() as uncached:
                    uncached.setattr(repertoire, "game_report", without_reuse)
                    expected = repertoire_report(db, "learner")
                builds.clear()
                assert repertoire_report(db, "learner") == expected
                assert not builds and not budget.failed


def _repertoire_graph_controls(db, tmp_path, source, monkeypatch):
    """Exercise graph reuse against isolated copies of this workflow's actual data."""
    from collections import Counter
    from types import SimpleNamespace

    import chess_coach.classification_inputs as inputs
    import chess_coach.repertoire as repertoire
    from chess_coach.recurrence_snapshot import read_snapshot
    from chess_coach.style_projection_graph import graph_scope

    assert not db.connection.in_transaction
    clone = Database(tmp_path / ".runtime" / "data" / "repertoire-scope.sqlite")
    other = Database(tmp_path / ".runtime" / "data" / "repertoire-other.sqlite")
    db.connection.backup(clone.connection)
    db.connection.backup(other.connection)
    connection = clone.connection
    dataset = connection.execute(
        "SELECT id FROM opening_datasets WHERE version=?", ("test",)
    ).fetchone()[0]
    real_graph = inputs._opening_graph
    real_report = repertoire.game_report
    loads = []
    graph_queries = []

    def observed(report_db, dataset_id):
        loads.append((report_db.connection, dataset_id))
        return real_graph(report_db, dataset_id)

    def trace(statement):
        normalized = " ".join(statement.lower().split())
        if normalized.startswith("select position_key, eco, name, ply from opening_nodes"):
            graph_queries.append("nodes")
        if normalized.startswith("select parent_key, child_key, uci from opening_edges"):
            graph_queries.append("edges")

    def without_reuse(report_db, game_row, color, learner, *, graph_for=None):
        return real_report(report_db, game_row, color, learner)

    try:
        connection.set_trace_callback(trace)
        with monkeypatch.context() as patch:
            patch.setattr(inputs, "_opening_graph", observed)
            with monkeypatch.context() as uncached:
                uncached.setattr(repertoire, "game_report", without_reuse)
                baseline = repertoire_report(clone, "learner")
            assert len(loads) == 4
            assert Counter(graph_queries) == {"nodes": 4, "edges": 4}
            loads.clear()
            graph_queries.clear()
            current = repertoire_report(clone, "learner")
            assert current == baseline
            assert loads == [(connection, dataset)]
            assert Counter(graph_queries) == {"nodes": 1, "edges": 1}

            app = create_app(
                db_path=clone.path,
                subject="learner",
                actor="reviewer",
                corpus="test",
                login="login",
                origin="https://coach.invalid",
            )
            client = app.test_client()
            loads.clear()
            assert client.get("/repertoire", base_url="https://coach.invalid").status_code == 403
            assert not loads
            response = client.get(
                "/repertoire",
                base_url="https://coach.invalid",
                headers={"Tailscale-User-Login": "login"},
            )
            assert response.status_code == 200 and b"/repertoire/games/1" in response.data
            assert len(loads) == 1 and loads[0][1] == dataset

            progress = [0]

            def progress_handler():
                progress[0] += 1
                return 0

            connection.set_progress_handler(progress_handler, 1)
            try:
                connection.execute("BEGIN")
                assert repertoire_report(clone, "learner") == baseline
                assert connection.in_transaction
                before_progress = progress[0]
                connection.execute("SELECT SUM(ply) FROM positions").fetchone()
                assert progress[0] > before_progress
                connection.rollback()
            finally:
                connection.set_progress_handler(None, 0)

            with read_snapshot(clone):
                graph = inputs.opening_graph(clone, dataset)
                budget = SimpleNamespace(failed=False)
                with graph_scope(connection, {dataset: graph}, budget):
                    loads.clear()
                    assert repertoire_report(clone, "learner") == baseline
                    assert not loads
                    with graph_scope(connection, {dataset: graph}, budget):
                        assert repertoire_report(clone, "learner") == baseline
                    assert repertoire_report(clone, "learner") == baseline
                    with pytest.raises(ValueError, match="graph source unavailable"):
                        repertoire_report(other, "learner")
                    assert budget.failed
                    assert connection.in_transaction

            warm_budget = SimpleNamespace(failed=False)
            visited = []
            loads.clear()
            other.connection.execute("BEGIN")

            def foreign_scope_after_first(report_db, game_row, color, learner, *, graph_for=None):
                visited.append(game_row["id"])
                if len(visited) == 2:
                    assert loads == [(connection, dataset)]
                    with graph_scope(other.connection, {dataset: graph}, warm_budget):
                        return real_report(report_db, game_row, color, learner, graph_for=graph_for)
                return real_report(report_db, game_row, color, learner, graph_for=graph_for)

            try:
                with monkeypatch.context() as warm:
                    warm.setattr(repertoire, "game_report", foreign_scope_after_first)
                    with pytest.raises(ValueError, match="graph source unavailable"):
                        repertoire_report(clone, "learner")
                assert len(visited) == 2 and warm_budget.failed
                assert not connection.in_transaction and other.connection.in_transaction
            finally:
                other.connection.rollback()

            connection.execute("CREATE TEMP TABLE report_write_probe(value INTEGER)")
            connection.commit()
            connection.execute("BEGIN")

            def write_during_report(report_db, *args, **kwargs):
                report_db.connection.execute("INSERT INTO report_write_probe VALUES (1)")
                return real_report(report_db, *args, **kwargs)

            with monkeypatch.context() as injection:
                injection.setattr(repertoire, "game_report", write_during_report)
                with pytest.raises(ValueError, match="repertoire source changed"):
                    repertoire_report(clone, "learner")
            assert connection.in_transaction
            assert connection.execute("SELECT COUNT(*) FROM report_write_probe").fetchone()[0] == 1
            connection.rollback()

            connection.execute("BEGIN")
            before_changes = connection.total_changes

            def change_schema(report_db, *args, **kwargs):
                report_db.connection.execute("CREATE TEMP TABLE report_schema_probe(value INTEGER)")
                return real_report(report_db, *args, **kwargs)

            with monkeypatch.context() as injection:
                injection.setattr(repertoire, "game_report", change_schema)
                with pytest.raises(ValueError, match="repertoire source changed"):
                    repertoire_report(clone, "learner")
            assert connection.in_transaction and connection.total_changes == before_changes
            connection.rollback()

            other.connection.execute("BEGIN")

            def change_connection(report_db, *args, **kwargs):
                report_db.connection = other.connection
                return real_report(report_db, *args, **kwargs)

            try:
                with monkeypatch.context() as injection:
                    injection.setattr(repertoire, "game_report", change_connection)
                    with pytest.raises(ValueError, match="repertoire source changed"):
                        repertoire_report(clone, "learner")
                assert not connection.in_transaction
                assert other.connection.in_transaction
            finally:
                clone.connection = connection
                other.connection.rollback()

            row = connection.execute(
                "SELECT id,fen FROM positions WHERE game_id=1 ORDER BY ply LIMIT 1"
            ).fetchone()
            fields = row["fen"].split()
            fields[-1] = str(int(fields[-1]) + 1)
            connection.execute(
                "UPDATE positions SET fen=? WHERE id=?", (" ".join(fields), row["id"])
            )
            connection.commit()
            loads.clear()
            changed_position = repertoire_report(clone, "learner")
            assert loads == [(connection, dataset)]
            assert not next(g for g in baseline["games"] if g["id"] == 1)["classification_stale"]
            assert next(g for g in changed_position["games"] if g["id"] == 1)[
                "classification_stale"
            ]
            assert repertoire_report(other, "learner") == baseline
            connection.execute("UPDATE positions SET fen=? WHERE id=?", (row["fen"], row["id"]))
            connection.commit()
            assert repertoire_report(clone, "learner") == baseline

            node = connection.execute(
                "SELECT id,name FROM opening_nodes WHERE dataset_id=? ORDER BY id LIMIT 1",
                (dataset,),
            ).fetchone()
            connection.execute(
                "UPDATE opening_nodes SET name=? WHERE id=?",
                ((node["name"] or "") + " changed", node["id"]),
            )
            connection.commit()
            loads.clear()
            changed_graph = repertoire_report(clone, "learner")
            assert loads == [(connection, dataset)]
            assert changed_graph["stale"] > baseline["stale"]
            assert repertoire_report(other, "learner") == baseline
            connection.execute(
                "UPDATE opening_nodes SET name=? WHERE id=?", (node["name"], node["id"])
            )
            connection.commit()
            assert repertoire_report(clone, "learner") == baseline

            import_openings(clone, source, version="scope-second", source_url="cc0://scope-second")
            second = connection.execute(
                "SELECT id FROM opening_datasets WHERE version=?", ("scope-second",)
            ).fetchone()[0]
            config = PipelineConfig(
                learner="learner",
                opening_version="scope-second",
                opening_source="cc0://scope-second",
                classifier_version="1.1.0",
            )
            assert run_opening(clone, 1, game_input(clone, 1), config)["status"] == "complete"
            loads.clear()
            mixed = repertoire_report(clone, "learner")
            assert Counter(dataset_id for _, dataset_id in loads) == {dataset: 1, second: 1}
            assert (
                next(g for g in mixed["games"] if g["id"] == 1)["opening"]["dataset_id"] == second
            )
            assert repertoire_report(other, "learner") == baseline
            _repertoire_prefix_controls(clone, dataset, second, loads, graph_queries, monkeypatch)
    finally:
        clone.connection = connection
        connection.set_trace_callback(None)
        clone.close()
        other.close()


def _repertoire_practice_controls(db, tmp_path, monkeypatch, config):
    app = create_app(
        db_path=db.path,
        subject="learner",
        actor="learner",
        corpus="fixture",
        login="fixture@example.test",
        origin="https://coach.invalid",
        project_root=tmp_path,
    )
    client = app.test_client()
    route = "/repertoire/practice"
    owner = {
        "base_url": "https://coach.invalid",
        "headers": {"Tailscale-User-Login": "fixture@example.test"},
    }
    version = db.connection.execute("PRAGMA data_version").fetchone()[0]

    for headers in ({}, {"Tailscale-User-Login": "other@example.test"}):
        forbidden = client.get(route + "?example=3", base_url=owner["base_url"], headers=headers)
        assert forbidden.status_code == 403
        assert forbidden.headers["Cache-Control"] == "no-store"
        assert b"Practice examples" not in forbidden.data

    assert b'href="/repertoire/practice"' in client.get("/repertoire", **owner).data
    response = client.get(route, **owner)
    assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
    selected, index = response.text.split('<nav class="repertoire-practice-index"')
    assert "A10" not in index
    assert "G line · Played as White" in index
    assert "C line · Played as White" in index and "Test · Played as Black" in index
    assert "Private outside opening" not in response.text
    assert "2... d5" in selected and "3. g3" in selected and "3. c4" not in response.text
    assert "<dt>Last move</dt><dd>3. g3</dd>" in selected
    assert "<dt>Played as</dt><dd>White</dd>" in selected
    assert "<dt>To move</dt><dd>Black</dd>" in selected
    assert 'aria-label="Recorded chess position, Black at the bottom and to move"' in selected
    assert 'aria-label="g3 white pawn"' in selected and "pawn g3" in selected
    assert "king e8" in selected and "king e1" in selected
    assert 'id="practice-move"' in selected and 'id="practice-reason"' in selected
    assert 'aria-describedby="practice-move-hint"' in selected
    assert "Use chess notation or write the starting and ending squares." in selected
    assert "checks, captures or threats" in selected and "your own king safe" in selected
    assert "Edit your move or reason" in selected
    for withheld in (
        "/repertoire/games/",
        "1-0",
        "0-1",
        "1600",
        "1500",
        "<form",
        "evidence_detail",
    ):
        assert withheld not in response.text
    assert "1. Nf3" not in index and "3. g3" not in index

    black = client.get(route + "?example=3", **owner)
    assert black.status_code == 200
    assert "<dt>Played as</dt><dd>Black</dd>" in black.text
    assert "<dt>To move</dt><dd>White</dd>" in black.text
    assert "<dt>Last move</dt><dd>2... Nf6</dd>" in black.text
    assert "3. g3" not in black.text and "3. c4" not in black.text

    failures = [
        client.get(route + query, **owner)
        for query in (
            "?example=",
            "?example=4",
            "?example=1&example=2",
            "?example=untrusted-canary",
        )
    ]
    assert all(failure.status_code == 404 for failure in failures)
    assert all(failure.headers["Cache-Control"] == "no-store" for failure in failures)
    assert all(failure.data == failures[0].data for failure in failures)
    assert b"This example is unavailable." in failures[0].data
    assert (
        b"untrusted-canary" not in failures[0].data and b"Practice examples" not in failures[0].data
    )
    assert db.connection.execute("PRAGMA data_version").fetchone()[0] == version

    with monkeypatch.context() as failure:
        failure.setattr(
            "chess_coach.web_repertoire_practice_data.repertoire_report", _practice_canary
        )
        unavailable = client.get(route, **owner)
        assert unavailable.status_code == 503 and unavailable.headers["Cache-Control"] == "no-store"
        assert b"Practice is temporarily unavailable." in unavailable.data
        assert b"untrusted-canary" not in unavailable.data

    missing = db.path.with_name("missing-practice.sqlite")
    assert not missing.exists()
    with monkeypatch.context() as failure:
        failure.setitem(app.config, "DB_PATH", str(missing))
        missing_response = client.get(route, **owner)
    assert missing_response.status_code == 503
    assert missing_response.headers["Cache-Control"] == "no-store"
    assert missing_response.data == unavailable.data
    assert not missing.exists()

    app.config["SUBJECT"] = "other"
    other = client.get(route, **owner)
    assert other.status_code == 200 and b"Private outside opening" in other.data
    assert b"G line" not in other.data and b"C line" not in other.data

    app.config["SUBJECT"] = "missing-learner"
    empty = client.get(route, **owner)
    assert empty.status_code == 200 and b"No current repertoire positions" in empty.data
    assert client.get(route + "?example=1", **owner).status_code == 404

    app.config["SUBJECT"] = "learner"
    imported = ingest_pgn(
        db, game("Learner", "Another Opponent", "1. d4 d5 2. Nf3 Nf6 3. c4", second=4)
    )
    assert imported["games"] == 1
    game_id = db.connection.execute("SELECT MAX(id) FROM games").fetchone()[0]
    assert run_opening(db, game_id, game_input(db, game_id), config)["status"] == "complete"
    repeated = client.get(route + "?example=4", **owner)
    assert repeated.status_code == 200
    assert '?example=1" aria-label="C line · Played as White · Example 1"' in repeated.text
    assert '?example=3" aria-label="C line · Played as White · Example 3"' in repeated.text


def _practice_canary(*_args):
    raise ValueError("untrusted-canary")


def _repertoire_practice_privacy(tmp_path, monkeypatch):
    data_dir = tmp_path / ".runtime" / "data"
    data_dir.mkdir(parents=True, mode=0o700)
    with closing(Database(data_dir / "practice.sqlite")) as db:
        db.initialize()
        for text in (
            game("Learner", "Opponent", "1. d4 d5 2. Nf3 Nf6 3. c4", second=3),
            game("Learner", "Opponent", "1. Nf3 Nf6 2. d4 d5 3. g3", "0-1", second=3),
            game("Opponent", "Learner", "1. d4 d5 2. Nf3 Nf6", second=2),
            game("Other", "Opponent", "1. c3 h5", second=6),
            game("Learner", "Opponent", "1. e4 e5", "*", second=1),
            game("Learner", "Opponent", "1. c4 e5"),
            game("Learner", "Opponent", "1. Nf3 d5", second=70),
        ):
            ingest_pgn(db, text)
        source = tmp_path / "opening.tsv"
        source.write_text(
            "eco\tname\tmoves\nD00\tTest\td4 d5 Nf3 Nf6\nA04\tAlternate\tNf3 Nf6 d4 d5\nD20\tOther\td4 Nf6 c4\nD30\tC line\td4 d5 Nf3 Nf6 c4\nA10\tG line\tNf3 Nf6 d4 d5 g3\nD31\tE line\td4 d5 Nf3 Nf6 e3\nD32\tFollow A\td4 d5 Nf3 Nf6 c4 e6 Nc3\nD33\tFollow B\tNf3 Nf6 d4 d5 c4 e6 e3\nA00\tPrivate outside opening\tc3 h5\n"
        )
        import_openings(db, source, version="test", source_url="cc0://test")
        config = PipelineConfig(
            learner="learner",
            opening_version="test",
            opening_source="cc0://test",
            classifier_version="1.1.0",
        )
        for game_id in (1, 2, 3, 4, 5):
            assert run_opening(db, game_id, game_input(db, game_id), config)["status"] == "complete"
        _repertoire_practice_controls(db, tmp_path, monkeypatch, config)


def test_repertoire_transpositions_colors_refresh_and_privacy(
    tmp_path, monkeypatch, tmp_path_factory
):
    _repertoire_practice_privacy(tmp_path_factory.mktemp("repertoire-practice"), monkeypatch)
    data_dir = tmp_path / ".runtime" / "data"
    data_dir.mkdir(parents=True, mode=0o700)
    planning_dir = tmp_path / ".runtime" / "planning"
    planning_dir.mkdir(mode=0o700)
    path = data_dir / "test.sqlite"
    db = Database(path)
    db.initialize()
    for text in (
        game("Learner", "Opponent", "1. d4 d5 2. Nf3 Nf6 3. c4", second=3),
        game("Learner", "Opponent", "1. Nf3 Nf6 2. d4 d5 3. g3", "0-1", second=3),
        game("Opponent", "Learner", "1. d4 d5 2. Nf3 Nf6", second=2),
        game("Other", "Opponent", "1. d4 d5 2. Nf3 Nf6", second=6),
        game("Learner", "Opponent", "1. e4 e5", "*", second=1),
        game("Learner", "Opponent", "1. c4 e5"),
        game("Learner", "Opponent", "1. Nf3 d5", second=70),
    ):
        ingest_pgn(db, text)
    source = tmp_path / "opening.tsv"
    source.write_text(
        "eco\tname\tmoves\nD00\tTest\td4 d5 Nf3 Nf6\nA04\tAlternate\tNf3 Nf6 d4 d5\nD20\tOther\td4 Nf6 c4\nD30\tC line\td4 d5 Nf3 Nf6 c4\nA10\tG line\tNf3 Nf6 d4 d5 g3\nD31\tE line\td4 d5 Nf3 Nf6 e3\nD32\tFollow A\td4 d5 Nf3 Nf6 c4 e6 Nc3\nD33\tFollow B\tNf3 Nf6 d4 d5 c4 e6 e3\n"
    )
    import_openings(db, source, version="test", source_url="cc0://test")
    config = PipelineConfig(
        learner="learner",
        opening_version="test",
        opening_source="cc0://test",
        classifier_version="1.1.0",
    )
    for game_id in (1, 2, 3, 5):
        assert run_opening(db, game_id, game_input(db, game_id), config)["status"] == "complete"
    db.connection.execute("UPDATE style_game_times SET status='stale' WHERE game_id=4")
    report = repertoire_report(db, "learner")
    assert [g["id"] for g in report["games"]] == [2, 1, 3, 5]
    assert report["games"][0]["played_at"] == "2026-01-01T00:00:03+00:00"
    assert report["games"][0]["date"] == game_detail(db, "learner", 2)["date"]
    assert report["unknown"] == 1
    assert report["time_coverage"]["unknown_time_lower_bound"] == 2
    assert report["time_coverage"]["unknown_ownership_global_lower_bound"] == 1
    assert [row["id"] for row, _ in games_for_learner(db, "learner")[0]] == [7, 6, 5, 3, 2, 1]
    monkeypatch.setattr("chess_coach.repertoire.MAX_GAMES", 1)
    limited = repertoire_report(db, "learner")
    assert [g["id"] for g in limited["games"]] == [2]
    assert limited["game_limit_reached"] and limited["time_coverage"]["boundary_tie"]
    monkeypatch.undo()
    white = next(g for g in report["groups"] if g["color"] == "white" and len(g["lines"]) == 2)
    assert white["count"] == 2 and len(white["lines"]) == 2
    assert white["outcomes"] == {"win": 1, "loss": 1}
    black = next(g for g in report["groups"] if g["color"] == "black" and g["names"])
    assert black["count"] == 1 and black["outcomes"] == {"loss": 1}
    assert game_detail(db, "learner", 1)["learner_rating"] == 1500
    from chess_coach.opening_decision import inspect as inspect_opening

    monkeypatch.setattr("chess_coach.opening_decision_budget.VERSION", "test")
    monkeypatch.setattr("chess_coach.opening_decision_budget.SOURCE", "cc0://test")
    from chess_coach.classification_inputs import opening_graph, opening_input, position_input
    from chess_coach.fact_fingerprint import canonical, digest

    dataset_id = db.connection.execute(
        "SELECT id FROM opening_datasets WHERE version=?", ("test",)
    ).fetchone()[0]
    graph = opening_graph(db, dataset_id)
    monkeypatch.setattr(
        "chess_coach.opening_decision_budget.GRAPH_SHA256", digest(canonical(graph))
    )
    old_payload = {
        "positions": position_input(db, 1),
        "nodes": graph["nodes"],
        "edges": graph["edges"],
    }
    assert opening_input(db, 1, dataset_id) == digest(canonical(old_payload))
    assert opening_input(db, 1, dataset_id, graph=graph) == digest(canonical(old_payload))
    first_move = db.connection.execute(
        "SELECT id FROM positions WHERE game_id=1 AND ply=1"
    ).fetchone()[0]
    transposed_move = db.connection.execute(
        "SELECT id FROM positions WHERE game_id=2 AND ply=1"
    ).fetchone()[0]
    black_move = db.connection.execute(
        "SELECT id FROM positions WHERE game_id=3 AND ply=2"
    ).fetchone()[0]
    first = inspect_opening(db, 1, first_move, "learner")
    transposed = inspect_opening(db, 2, transposed_move, "learner")
    black_choice = inspect_opening(db, 3, black_move, "learner")
    assert first["played"] == "d4" and transposed["played"] == "Nf3"
    assert first["catalog"]["parent"] == transposed["catalog"]["parent"]
    from chess_coach.opening_decision_source import source as opening_source

    after_first = db.connection.execute(
        "SELECT id FROM positions WHERE game_id=1 AND ply=5"
    ).fetchone()[0]
    after_second = db.connection.execute(
        "SELECT id FROM positions WHERE game_id=2 AND ply=5"
    ).fetchone()[0]
    branch_first = inspect_opening(db, 1, after_first, "learner")
    branch_second = inspect_opening(db, 2, after_second, "learner")
    assert branch_first["catalog"]["parent"] == branch_second["catalog"]["parent"]
    assert "g3" in [item["san"] for item in branch_first["catalog"]["items"]]
    assert "c4" in [item["san"] for item in branch_second["catalog"]["items"]]
    board_first = opening_source(db, 1, after_first, "learner")[2]
    board_second = opening_source(db, 2, after_second, "learner")[2]
    assert len(board_first.move_stack) == len(board_second.move_stack) == 4
    assert board_first.move_stack != board_second.move_stack
    assert "Nf3" in [item["san"] for item in first["catalog"]["items"]]
    assert "d4" in [item["san"] for item in transposed["catalog"]["items"]]
    assert black_choice["color"] == "black" and black_choice["played"] == "d5"
    assert "Nf6" in [item["san"] for item in black_choice["catalog"]["items"]]
    assert first["analysis"]["status"] == "current analysis unavailable"

    # A catalog selection is measured once, with no scout or global-best claim.
    import json
    from types import SimpleNamespace

    import chess
    import chess.engine

    import chess_coach.opening_measure_engine as opening_engine
    import chess_coach.opening_measure_grade as opening_grade
    import chess_coach.opening_measure_prepare as opening_measure
    import chess_coach.opening_measure_search as opening_search
    import chess_coach.ops_opening_measure as opening_cli

    fake_retained = _fixture_retained_search
    monkeypatch.setattr(opening_search, "retained_search", fake_retained)
    db.connection.commit()
    _repertoire_graph_controls(db, tmp_path, source, monkeypatch)
    monkeypatch.setenv("CHESS_SUBJECT", "learner")
    engine_calls = []

    class Engine:
        def analyse(self, board, limit, *, multipv, root_moves):
            engine_calls.append((multipv, [move.uci() for move in root_moves]))

            def variation(root):
                line = [root]
                replay = board.copy()
                replay.push(root)
                for _ in range(2):
                    move = next(iter(replay.legal_moves))
                    line.append(move)
                    replay.push(move)
                return line

            return [
                {
                    "pv": variation(root_moves[0]),
                    "score": chess.engine.PovScore(chess.engine.Cp(0), board.turn),
                    "depth": 12,
                    "nodes": 100000,
                },
                {
                    "pv": variation(root_moves[1]),
                    "score": chess.engine.PovScore(chess.engine.Cp(120), board.turn),
                    "depth": 12,
                    "nodes": 100000,
                },
            ]

    monkeypatch.setattr(
        opening_measure, "_config", lambda *args: ("engine", {"engine_path": "engine"})
    )
    monkeypatch.setattr(
        opening_engine, "start_engine", lambda *args, **kwargs: (Engine(), SimpleNamespace(id={}))
    )
    monkeypatch.setattr(opening_engine, "stop_engine", lambda engine: True)
    destination = tmp_path / "opening-result.json"
    monkeypatch.setattr(opening_cli, "planning", lambda *args: None)
    monkeypatch.setattr(opening_cli, "paths", lambda *args: (path, destination))
    opening_cli.prepare(tmp_path, 1, first_move, "g1f3", destination, "engine")
    saved = json.loads(destination.read_text())
    assert saved["sha256"] == digest(canonical(saved["measurement"]))
    result = saved["measurement"]["result"]
    assert result["status"] == "complete"
    assert abs(result["lines"][0]["score_value"] - result["lines"][1]["score_value"]) == 120
    assert engine_calls == [(2, ["d2d4", "g1f3"])]
    assert destination.stat().st_mode & 0o777 == 0o400
    with pytest.raises(ValueError):
        opening_measure._prepare(db, 1, first_move, "e2e4", tmp_path / "bad.json", "engine")
    assert len(engine_calls) == 1

    # Reject non-exact or unequal-depth output, and never publish stale results.
    raw = Engine().analyse(
        chess.Board(),
        None,
        multipv=2,
        root_moves=[chess.Move.from_uci("d2d4"), chess.Move.from_uci("g1f3")],
    )
    raw[1]["depth"] = 11
    assert (
        opening_grade.grade(
            chess.Board(), {"id": first_move, "uci": "d2d4"}, ["d2d4", "g1f3"], raw, None
        )[0]
        is None
    )
    raw[1]["depth"] = 12
    raw[1]["lowerbound"] = True
    assert (
        opening_grade.grade(
            chess.Board(), {"id": first_move, "uci": "d2d4"}, ["d2d4", "g1f3"], raw, None
        )[0]
        is None
    )

    raw[1].pop("lowerbound")
    raw[1]["score"] = chess.engine.PovScore(chess.engine.Mate(2), chess.WHITE)
    assert (
        opening_grade.grade(
            chess.Board(), {"id": first_move, "uci": "d2d4"}, ["d2d4", "g1f3"], raw, None
        )[0]
        is None
    )

    class OversizedEngine:
        timeout = 1

        def analyse(self, *args, **kwargs):
            raw[0]["nodes"] = 200001
            return raw

    import time

    excessive = opening_search.search(
        OversizedEngine(),
        chess.Board(),
        {"id": first_move, "uci": "d2d4"},
        "g1f3",
        time.monotonic() + 10,
    )
    assert excessive["status"] == "insufficient"
    assert excessive["reason"] == "node_limit_unverified"

    class TimedOutEngine:
        timeout = 1

        def analyse(self, *args, **kwargs):
            raise TimeoutError

    timed_out = opening_search.search(
        TimedOutEngine(),
        chess.Board(),
        {"id": first_move, "uci": "d2d4"},
        "g1f3",
        time.monotonic() + 10,
    )
    assert timed_out == {"status": "insufficient", "reason": "engine_timeout"}

    def failed_start(*args, **kwargs):
        raise RuntimeError("sanitized")

    with monkeypatch.context() as patch:
        patch.setattr(opening_engine, "start_engine", failed_start)
        failed = opening_engine.measure(
            "engine",
            {},
            chess.Board(),
            {"id": first_move, "uci": "d2d4"},
            "g1f3",
            time.monotonic() + 10,
        )
    assert failed == {"status": "insufficient", "reason": "engine_start_failed"}

    import sqlite3

    real_measure = opening_measure.measure

    def concurrent_measure(*args):
        measured = real_measure(*args)
        other = sqlite3.connect(path)
        other.execute("CREATE TABLE test_concurrent_marker (id INTEGER)")
        other.commit()
        other.close()
        return measured

    monkeypatch.setattr(opening_measure, "measure", concurrent_measure)
    stale = tmp_path / "stale-result.json"
    from chess_coach.tactical_course_budget import PreviewUnavailable

    with pytest.raises(PreviewUnavailable):
        opening_measure._prepare(db, 1, first_move, "g1f3", stale, "engine")
    assert not stale.exists()
    monkeypatch.setattr(opening_measure, "measure", real_measure)

    with pytest.raises(ValueError, match="unavailable"):
        inspect_opening(db, 3, first_move, "learner")
    with pytest.raises(ValueError, match="unavailable"):
        inspect_opening(db, 1, first_move, "other")
    db.connection.execute("UPDATE opening_datasets SET content_revision=2 WHERE version='test'")
    with pytest.raises(ValueError, match="pinned"):
        inspect_opening(db, 1, first_move, "learner")
    db.connection.execute("UPDATE opening_datasets SET content_revision=1 WHERE version='test'")
    db.connection.commit()
    # The bounded graph and fingerprint share a short snapshot, not the game replay.
    import chess_coach.opening_decision_budget as opening_budget
    import chess_coach.opening_decision_source as opening_source_module

    graph_reader = opening_budget.opening_graph
    history_reader = opening_source_module._history

    def checked_graph(database, selected_dataset):
        assert database.connection.in_transaction
        return graph_reader(database, selected_dataset)

    def checked_history(database, *args):
        assert not database.connection.in_transaction
        return history_reader(database, *args)

    with monkeypatch.context() as patch:
        patch.setattr(opening_budget, "opening_graph", checked_graph)
        patch.setattr(opening_source_module, "_history", checked_history)
        assert inspect_opening(db, 1, first_move, "learner")["played"] == "d4"

    original_fen = db.connection.execute(
        "SELECT fen FROM positions WHERE id=?", (first_move,)
    ).fetchone()[0]
    db.connection.execute("UPDATE positions SET fen=? WHERE id=?", (original_fen + " ", first_move))
    with pytest.raises(ValueError, match="stale"):
        inspect_opening(db, 1, first_move, "learner")
    db.connection.rollback()
    import chess

    from chess_coach.opening_decision_catalog import catalog

    dataset_id = first["opening"]["dataset_id"]
    db.connection.execute(
        "INSERT INTO opening_edges(dataset_id,parent_key,child_key,uci) VALUES(?,?,?,?)",
        (dataset_id, first["catalog"]["parent"], "invalid-child", "a1a8"),
    )
    filtered = catalog(db, dataset_id, chess.Board(), "d2d4")
    assert "a1a8" not in [item["uci"] for item in filtered["items"]]
    from chess_coach.opening_classification import classify_game

    classify_game(db, 1, version="test", source_url="cc0://test")
    with pytest.raises(ValueError, match="pinned opening graph differs"):
        inspect_opening(db, 1, first_move, "learner")
    db.connection.rollback()
    with pytest.raises(ValueError, match="unavailable"):
        game_detail(db, "learner", 4)
    app = create_app(
        db_path=path,
        project_root=tmp_path,
        subject="learner",
        actor="reviewer",
        corpus="test",
        login="login",
        origin="https://coach.invalid",
    )
    client = app.test_client()
    headers = {"Tailscale-User-Login": "login"}
    game_page = client.get("/repertoire/games/1", base_url="https://coach.invalid", headers=headers)
    assert b"Explore opening alternatives" in game_page.data
    route = f"/repertoire/games/1/openings/{first_move}"
    assert client.get(route, base_url="https://coach.invalid").status_code == 403
    for invalid in (0, 2**63):
        assert (
            client.get(
                f"/repertoire/games/{invalid}/openings/{first_move}",
                base_url="https://coach.invalid",
                headers=headers,
            ).status_code
            == 404
        )
        assert (
            client.get(
                f"/repertoire/games/1/openings/{invalid}",
                base_url="https://coach.invalid",
                headers=headers,
            ).status_code
            == 404
        )
    response = client.get(route, base_url="https://coach.invalid", headers=headers)
    assert response.status_code == 200 and b"Nf3" in response.data
    assert b"No qualified same-search comparison" in response.data
    assert b"See public reference games for this position" in response.data

    # The authenticated form queues one immutable source-bound request. GET never
    # starts the engine; a later worker completes it once and recovers its result.
    import chess_coach.opening_queue_binding as queue_binding
    import chess_coach.opening_queue_worker as queue_worker

    real_measure_config = queue_binding._config
    monkeypatch.setattr(
        queue_binding, "_config", lambda *args: ("engine", {"engine_path": "engine"})
    )
    with client.session_transaction(base_url="https://coach.invalid") as browser_session:
        csrf = browser_session["csrf"]
    post_headers = {**headers, "Origin": "https://coach.invalid"}
    form = {"csrf": csrf, "alternative": "g1f3"}
    compare_route = route + "/compare"
    assert (
        client.post(compare_route, data=form, base_url="https://coach.invalid").status_code == 403
    )
    assert (
        client.post(
            compare_route, data=form, base_url="https://coach.invalid", headers=headers
        ).status_code
        == 403
    )
    before = len(engine_calls)

    # Waitress runs requests off the main thread; its SQLite connection and
    # deadline guard must work there without using process signals.
    from concurrent.futures import ThreadPoolExecutor

    def threaded_request():
        browser = app.test_client()
        page = browser.get(route, base_url="https://coach.invalid", headers=headers)
        with browser.session_transaction(base_url="https://coach.invalid") as session:
            threaded_csrf = session["csrf"]
        sent = browser.post(
            compare_route,
            data={"csrf": threaded_csrf, "alternative": "g1f3"},
            base_url="https://coach.invalid",
            headers=post_headers,
        )
        shown = browser.get(route, base_url="https://coach.invalid", headers=headers)
        return page.status_code, sent.status_code, b"Comparison queued" in shown.data

    with ThreadPoolExecutor(max_workers=1) as pool:
        assert pool.submit(threaded_request).result() == (200, 302, True)
    assert len(engine_calls) == before
    assert (
        client.post(
            compare_route, data=form, base_url="https://coach.invalid", headers=post_headers
        ).status_code
        == 302
    )
    assert (
        client.post(
            compare_route, data=form, base_url="https://coach.invalid", headers=post_headers
        ).status_code
        == 302
    )
    queued = client.get(route, base_url="https://coach.invalid", headers=headers)
    assert b"Comparison queued" in queued.data and len(engine_calls) == before
    experiment_url = route + "/experiment/g1f3"
    assert (
        client.get(experiment_url, base_url="https://coach.invalid", headers=headers).status_code
        == 404
    )
    second_route = f"/repertoire/games/2/openings/{transposed_move}/compare"
    assert (
        client.post(
            second_route,
            data={"csrf": csrf, "alternative": "d2d4"},
            base_url="https://coach.invalid",
            headers=post_headers,
        ).status_code
        == 409
    )

    # Both measured roots reach the same structural position by different move orders.
    class TransposingEngine(Engine):
        def analyse(self, board, limit, *, multipv, root_moves):
            items = super().analyse(board, limit, multipv=multipv, root_moves=root_moves)
            lines = {
                "d2d4": ("d2d4", "d7d5", "g1f3", "g8f6"),
                "g1f3": ("g1f3", "g8f6", "d2d4", "d7d5"),
            }
            for item in items:
                item["pv"] = [chess.Move.from_uci(move) for move in lines[item["pv"][0].uci()]]
            return items

    with monkeypatch.context() as patch:
        patch.setattr(
            opening_engine,
            "start_engine",
            lambda *args, **kwargs: (TransposingEngine(), SimpleNamespace(id={})),
        )
        queue_worker.run(db, config, tmp_path)
    assert len(engine_calls) == before + 1
    queue_worker.run(db, config, tmp_path)
    assert len(engine_calls) == before + 1
    completed = client.get(route, base_url="https://coach.invalid", headers=headers)
    assert b"Selected comparison" in completed.data and b"120 cp" in completed.data
    assert b"100000 nodes" in completed.data and b"requested cap of 200000" in completed.data
    assert len(engine_calls) == before + 1
    assert b"Rehearse this opening experiment" in completed.data
    learning_before = tuple(
        db.connection.execute("SELECT count(*) FROM " + table).fetchone()[0]
        for table in ("evidence_mappings", "training_attempts")
    )
    experiment = client.get(experiment_url, base_url="https://coach.invalid", headers=headers)
    assert experiment.status_code == 200
    assert b"played 0 cp; alternative 120 cp" in experiment.data
    assert b"choose Nf3" in experiment.data
    assert b"Reveal your continuation" in experiment.data
    assert b"Overall soundness and personal fit remain unknown" in experiment.data
    assert b"alternative=g1f3" in experiment.data
    assert b"Checked preparation scope" in experiment.data
    assert b"not a complete opening tree" in experiment.data
    assert client.get(experiment_url, base_url="https://coach.invalid").status_code == 403

    # The same versioned inventory is available through the actual private CLI.
    import contextlib as preparation_contextlib
    import io as preparation_io
    import sys as preparation_sys

    import chess_coach.opening_preparation_history as preparation_history
    import chess_coach.ops_opening_profile as profile_cli

    def private_inventory(patch):
        output = preparation_io.StringIO()
        patch.setenv("CHESS_DB", str(path))
        patch.setattr(
            preparation_sys,
            "argv",
            [
                "opening-profile",
                "--project-root",
                str(tmp_path),
                "--game-id",
                "1",
                "--position-id",
                str(first_move),
                "--alternative",
                "g1f3",
                "--preparation",
            ],
        )
        with preparation_contextlib.redirect_stdout(output):
            profile_cli.main()
        return json.loads(output.getvalue())

    original_recent = preparation_history.recent_games

    def checked_recent(database, *args, **kwargs):
        assert database.connection.in_transaction
        return original_recent(database, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(preparation_history, "recent_games", checked_recent)
        inventory = private_inventory(patch)
    assert inventory["version"] == "opening-preparation-inventory-v1"
    assert inventory["binding"].encode() in experiment.data
    assert inventory["branches"]["shared_positions"] >= 2
    assert inventory["history"]["covered_positions"] > 0
    assert inventory["history"]["status"] == "incomplete"
    assert inventory["history"]["not_seen_positions"] is None
    with monkeypatch.context() as patch:
        patch.setattr(preparation_history, "MAX_GAMES", 1)
        limited_inventory = private_inventory(patch)
    assert limited_inventory["history"]["uncertainty"]["game_limit_reached"]
    assert limited_inventory["history"]["not_seen_edges"] is None
    with monkeypatch.context() as patch:
        patch.setattr(preparation_history, "MAX_POSITIONS", 1)
        oversized_inventory = private_inventory(patch)
    assert oversized_inventory["history"]["skipped_games"] > 0
    assert oversized_inventory["history"]["not_seen_positions"] is None
    with monkeypatch.context() as patch:
        patch.setattr(preparation_history, "MAX_GAME_BYTES", 1)
        excluded_inventory = private_inventory(patch)
    assert excluded_inventory["history"]["uncertainty"]["candidate_recheck_failed"] > 0
    assert excluded_inventory["history"]["not_seen_positions"] is None
    with monkeypatch.context() as patch:
        patch.setenv("CHESS_SUBJECT", "other")
        with pytest.raises(SystemExit, match="Opening profile unavailable"):
            private_inventory(patch)
    with monkeypatch.context() as patch:
        patch.setattr("chess_coach.opening_decision_budget.GRAPH_SHA256", "stale")
        with pytest.raises(SystemExit, match="Opening profile unavailable"):
            private_inventory(patch)
    assert len(engine_calls) == before + 1
    assert learning_before == tuple(
        db.connection.execute("SELECT count(*) FROM " + table).fetchone()[0]
        for table in ("evidence_mappings", "training_attempts")
    )
    assert (
        client.get(
            route + "/experiment/e2e4", base_url="https://coach.invalid", headers=headers
        ).status_code
        == 404
    )
    download = client.get(
        experiment_url + "?download=1", base_url="https://coach.invalid", headers=headers
    )
    assert download.status_code == 200 and download.mimetype == "application/x-chess-pgn"
    assert "no-store" in download.headers["Cache-Control"]
    import io

    import chess.pgn

    chapter = chess.pgn.read_game(io.StringIO(download.get_data(as_text=True)))
    assert chapter is not None
    assert (
        not chapter.errors
        and chapter.headers["White"] == "White"
        and chapter.headers["Black"] == "Black"
    )
    alternative_node = next(node for node in chapter.variations if node.move.uci() == "g1f3")
    reply = alternative_node.variations[0].san()
    assert f"After {reply}".encode() in experiment.data
    assert f"after {reply}" in chapter.comment
    assert {node.move.uci() for node in chapter.variations} == {"d2d4", "g1f3"}
    assert all(3 <= len(list(node.mainline_moves())) + 1 <= 4 for node in chapter.variations)
    assert len(engine_calls) == before + 1
    assert b"Preview an opening revision course" in experiment.data
    course_url = experiment_url + "/course"
    assert client.get(course_url, base_url="https://coach.invalid").status_code == 403
    import chess_coach.web_opening_course_select as course_view
    from chess_coach.tactical_course_budget import PreviewUnavailable
    from chess_coach.tactical_course_deadline import PreviewDeadline

    for error, status in (
        (PreviewUnavailable("deadline"), 503),
        (PreviewDeadline(), 503),
        (OSError("temporary I/O failure"), 503),
        (RuntimeError("deep engine is unavailable"), 503),
        (ValueError("source unavailable"), 404),
        (RuntimeError("unexpected failure"), 500),
    ):
        with monkeypatch.context() as patch:

            def fail(*_args, _error=error, **_kwargs):
                raise _error

            patch.setattr(course_view, "preview", fail)
            failed = client.get(course_url, base_url="https://coach.invalid", headers=headers)
        assert failed.status_code == status
    partial_course = client.get(course_url, base_url="https://coach.invalid", headers=headers)
    assert partial_course.status_code == 200 and b"Partial preview" in partial_course.data
    assert b"In Lichess, use Preview for an interactive chapter" in partial_course.data
    assert b"Moves in a Study do not update your coach practice record" in partial_course.data
    assert b"Request private Study" not in partial_course.data
    assert b"You play White" in partial_course.data and b'class="board"' in partial_course.data
    assert b"played 0 cp; alternative 120 cp" in partial_course.data
    assert b"Your worked comparison" in partial_course.data
    import re

    partial_version_match = re.search(
        r"Preview version: <code>([0-9a-f]{64})</code>", partial_course.get_data(as_text=True)
    )
    assert partial_version_match
    partial_version = partial_version_match.group(1)
    from chess_coach import opening_study_session

    with monkeypatch.context() as patch:
        patch.setenv("CHESS_DB", str(path))
        patch.setattr(
            opening_study_session, "_publish", lambda *_args, **_kwargs: pytest.fail("provider")
        )
        with pytest.raises(ValueError, match="complete opening preview"):
            opening_study_session.publish_locked(tmp_path, 1, first_move, "g1f3", partial_version)
    assert (
        client.get(
            course_url + "?download=1", base_url="https://coach.invalid", headers=headers
        ).status_code
        == 409
    )
    partial_download = client.get(
        course_url + "?download=1&version=" + partial_version,
        base_url="https://coach.invalid",
        headers=headers,
    )
    assert (
        partial_download.status_code == 200
        and "no-store" in partial_download.headers["Cache-Control"]
    )
    partial_stream = io.StringIO(partial_download.get_data(as_text=True))
    partial_explanation = chess.pgn.read_game(partial_stream)
    partial_owned = chess.pgn.read_game(partial_stream)
    assert partial_explanation is not None and partial_owned is not None
    assert chess.pgn.read_game(partial_stream) is None
    assert "Opening revision explanation" in partial_explanation.headers["Event"]
    assert "If a public continuation is provided" in partial_explanation.comment
    assert "Opening experiment" in partial_owned.headers["Event"]
    assert partial_explanation.board().fen() == partial_owned.board().fen()
    assert not partial_explanation.errors and not partial_owned.errors
    assert {node.move.uci() for node in partial_owned.variations} == {"d2d4", "g1f3"}

    import copy

    import chess_coach.opening_queue_artifact as queue_artifact
    from chess_coach.opening_queue_proof import complete as qualified

    queued_slot = json.loads((planning_dir / "opening-comparison-slot.json").read_text())
    artifact = queue_artifact.load(planning_dir, queued_slot)
    result_body = artifact["result"]
    assert qualified(result_body, queued_slot["source"], chess.Board())
    from chess_coach.opening_experiment import qualified as experiment_qualified

    choice = next(item for item in first["catalog"]["items"] if item["uci"] == "g1f3")
    borderline = copy.deepcopy(result_body)
    played_line = next(line for line in borderline["lines"] if line["root_move"] == "d2d4")
    alternate_line = next(line for line in borderline["lines"] if line["root_move"] == "g1f3")
    alternate_line["score_value"] = played_line["score_value"] - 50
    assert experiment_qualified(first, choice, borderline)
    alternate_line["score_value"] -= 1
    assert experiment_qualified(first, choice, borderline) is None
    with monkeypatch.context() as patch:
        patch.setattr(
            "chess_coach.opening_experiment_current.statuses",
            lambda *_args, **_kwargs: {"g1f3": borderline},
        )
        assert (
            client.get(
                experiment_url, base_url="https://coach.invalid", headers=headers
            ).status_code
            == 404
        )
    alternate_line["score_value"] += 1
    alternate_line["pv"] = "g1f3 g8f6"
    assert experiment_qualified(first, choice, borderline) is None
    invalid_work = copy.deepcopy(result_body)
    invalid_work["work"]["nodes"] = 200001
    assert not qualified(invalid_work, queued_slot["source"], chess.Board())
    invalid_work["work"]["nodes"] = None
    assert not qualified(invalid_work, queued_slot["source"], chess.Board())
    invalid_envelope = {"measurement": copy.deepcopy(artifact)}
    invalid_envelope["measurement"]["version"] = "unsupported"
    invalid_envelope["sha256"] = digest(canonical(invalid_envelope["measurement"]))
    with monkeypatch.context() as patch:
        patch.setattr(queue_artifact, "read", lambda path: invalid_envelope)
        with pytest.raises(ValueError, match="version"):
            queue_artifact.load(planning_dir, queued_slot)

    # Replacing the slot preserves completed history and bounded prior attempts.
    second_form = {"csrf": csrf, "alternative": "d2d4"}
    second_page = f"/repertoire/games/2/openings/{transposed_move}"
    assert (
        client.post(
            second_route, data=second_form, base_url="https://coach.invalid", headers=post_headers
        ).status_code
        == 302
    )
    monkeypatch.setattr(
        opening_measure,
        "measure",
        lambda *args: {"status": "insufficient", "reason": "engine_timeout"},
    )
    for attempt in range(3):
        queue_worker.run(db, config, tmp_path)
        unavailable = client.get(second_page, base_url="https://coach.invalid", headers=headers)
        assert b"Comparison unavailable" in unavailable.data
        if attempt < 2:
            assert b">Retry</button>" in unavailable.data
            assert (
                client.post(
                    second_route,
                    data={**second_form, "retry": "1"},
                    base_url="https://coach.invalid",
                    headers=post_headers,
                ).status_code
                == 302
            )
    assert b"retry limit was reached" in unavailable.data
    assert b">Retry</button>" not in unavailable.data
    earlier = client.get(route, base_url="https://coach.invalid", headers=headers)
    assert b"Selected comparison" in earlier.data and b"120 cp" in earlier.data
    assert (
        client.post(
            compare_route,
            data={**form, "retry": "1"},
            base_url="https://coach.invalid",
            headers=post_headers,
        ).status_code
        == 302
    )
    slot = json.loads((planning_dir / "opening-comparison-slot.json").read_text())
    assert slot["attempt"] == 0
    queue_worker.run(db, config, tmp_path)
    assert len(engine_calls) == before + 1
    assert (
        client.post(
            second_route,
            data={**second_form, "retry": "1"},
            base_url="https://coach.invalid",
            headers=post_headers,
        ).status_code
        == 409
    )
    assert (
        client.post(
            second_route, data=second_form, base_url="https://coach.invalid", headers=post_headers
        ).status_code
        == 302
    )
    slot = json.loads((planning_dir / "opening-comparison-slot.json").read_text())
    assert slot["attempt"] == 2
    monkeypatch.setattr(
        queue_binding, "_config", lambda *args: ("engine", {"engine_path": "changed"})
    )
    changed_page = client.get(second_page, base_url="https://coach.invalid", headers=headers)
    assert b"comparison is stale" in changed_page.data
    assert (
        client.get(experiment_url, base_url="https://coach.invalid", headers=headers).status_code
        == 404
    )
    assert (
        client.get(
            experiment_url + "?download=1", base_url="https://coach.invalid", headers=headers
        ).status_code
        == 404
    )
    assert (
        client.get(course_url, base_url="https://coach.invalid", headers=headers).status_code == 404
    )
    monkeypatch.setattr(
        queue_binding, "_config", lambda *args: ("engine", {"engine_path": "engine"})
    )
    monkeypatch.setattr(opening_measure, "measure", real_measure)

    # Changed engine policy is rejected before the queued worker starts a search.
    black_route = f"/repertoire/games/3/openings/{black_move}/compare"
    assert (
        client.post(
            black_route,
            data={"csrf": csrf, "alternative": "g8f6"},
            base_url="https://coach.invalid",
            headers=post_headers,
        ).status_code
        == 302
    )
    with monkeypatch.context() as patch:
        patch.setattr(
            opening_measure, "_config", lambda *args: ("engine", {"engine_path": "changed"})
        )
        queue_worker.run(db, config, tmp_path)
    assert len(engine_calls) == before + 1
    black_page = client.get(
        f"/repertoire/games/3/openings/{black_move}",
        base_url="https://coach.invalid",
        headers=headers,
    )
    assert b"Comparison unavailable" in black_page.data
    failed_slot = json.loads((planning_dir / "opening-comparison-slot.json").read_text())
    receipt = planning_dir / f"opening-comparison-{failed_slot['id']}-0.failed.json"
    failure = json.loads(receipt.read_text())["failure"]
    assert failure["status"] == "unavailable" and "score" not in failure
    # Replacing the slot cannot erase the failed attempt or restart it at zero.
    assert (
        client.post(
            compare_route, data=form, base_url="https://coach.invalid", headers=post_headers
        ).status_code
        == 302
    )
    revisited = client.get(
        f"/repertoire/games/3/openings/{black_move}",
        base_url="https://coach.invalid",
        headers=headers,
    )
    assert b"Comparison unavailable" in revisited.data
    assert (
        client.post(
            black_route,
            data={"csrf": csrf, "alternative": "g8f6", "retry": "1"},
            base_url="https://coach.invalid",
            headers=post_headers,
        ).status_code
        == 302
    )
    retried = json.loads((planning_dir / "opening-comparison-slot.json").read_text())
    assert retried["attempt"] == 1

    import hashlib

    import chess_coach.opening_reference_source as reference_source
    from chess_coach.opening_reference_index import build as build_reference
    from chess_coach.opening_reference_read import matches as reference_matches
    from chess_coach.opening_reference_url import game_site, site

    assert not site("https://[invalid/broadcast")
    assert not site("https://lichess.org/broadcast/x/../abcdefgh")
    assert not game_site("https://lichess.org/broadcast/example/series/abcdefgh")
    assert game_site("https://lichess.org/broadcast/example/series/abcdefgh/ABCDEFGH/").endswith(
        "ABCDEFGH"
    )
    reference_dir = tmp_path / ".runtime" / "planning"
    reference_dir.mkdir(parents=True, mode=0o700, exist_ok=True)
    archive = reference_dir / reference_source.SOURCE_NAME
    archive.write_bytes(b"synthetic archive")
    with pytest.raises(ValueError, match="pinned source"):
        build_reference(tmp_path, "learner")
    sample = (
        game("Public A", "Public B", "1. d4 d5 2. Nf3 Nf6 3. c4 e6")
        + "\n"
        + game("Public C", "Public D", "1. Nf3 Nf6 2. d4 d5 3. g3")
    )
    sample += "\n" + game("Public A", "Public B", "1. d4 d5 2. Nf3 Nf6 3. c4 e6")
    sample = sample.replace(
        '[Event "Fixture"]',
        '[GameURL "https://lichess.org/broadcast/example/series/abcdefgh/ABCDEFGH"]\n[Event "Fixture"]',
        1,
    )
    sample = sample.replace("[GameURL ", '[UTCDate "2026.01.02"]\n[GameURL ', 1)
    same_url = game("Changed", "Names", "1. e4 e5").replace(
        '[Event "Fixture"]',
        '[GameURL "https://lichess.org/broadcast/example/series/abcdefgh/ABCDEFGH"]\n[Event "Other"]',
    )
    sample += "\n" + same_url
    sample += "\n" + game("Bad", "Game", "1. e4 e5", "*")
    sample += "\n" + game("Bad", "Mate", "1. f3 e5 2. g4 Qh4#", "1-0")
    with monkeypatch.context() as patch:
        patch.setattr(reference_source, "SOURCE_BYTES", len(archive.read_bytes()))
        patch.setattr(
            reference_source, "SOURCE_SHA256", hashlib.sha256(archive.read_bytes()).hexdigest()
        )
        patch.setattr(reference_source, "_decode", lambda file: (sample.encode(), False))
        coverage = build_reference(tmp_path, "learner")
        assert coverage["accepted"] == 2 and coverage["duplicates"] == 2
        assert coverage["excluded"] == 2
        with pytest.raises(ValueError, match="already exists"):
            build_reference(tmp_path, "learner")
    # Build a separate ordered index from the same synthetic pinned archive.

    import chess_coach.opening_profile_lookup as profile_lookup
    from chess_coach.opening_profile_index import INDEX_NAME as PROFILE_INDEX
    from chess_coach.opening_profile_index import build as build_profile
    from chess_coach.opening_profile_read import profile as read_profile
    from chess_coach.opening_reference_index import INDEX_NAME as REFERENCE_INDEX
    from chess_coach.opening_storage import position_key

    french = game(
        "Public E",
        "Public F",
        "1. e4 e6 2. d4 d5 3. e5 c5 4. Nf3 Nc6 5. Ng1 Nb8 6. Nf3 Nc6 7. Nc3 Bd7",
    )
    black_french = game("Public G", "Public H", "1. e3 e5 2. d4 d5 3. c4 e4")
    late_french = game(
        "Later",
        "Opponent",
        "1. e4 e6 2. Nf3 Nf6 3. Ng1 Ng8 4. Nf3 Nf6 5. Ng1 Ng8 6. Nf3 Nf6 7. d4 d5 8. e5 c5",
    )
    frontier_game = chess.pgn.Game()
    frontier_game.headers.update(White="Frontier", Black="Opponent", Result="1-0")
    frontier_board, frontier_node = chess.Board(), frontier_game
    frontier_node = frontier_node.add_variation(frontier_board.parse_uci("g1f3"))
    frontier_board.push_uci("g1f3")
    for index in range(59):
        choices = []
        for move in sorted(frontier_board.legal_moves, key=lambda value: value.uci()):
            after = frontier_board.copy()
            after.push(move)
            if after.outcome(claim_draw=False) is None:
                choices.append(move)
        move = choices[(17 * index + 7) % len(choices)]
        frontier_node = frontier_node.add_variation(move)
        frontier_board.push(move)
    repeated = game("Repeater", "Public I", "1. Nf3 Nf6 2. Ng1 Ng8 3. Nf3 Nf6 4. g3")
    french_copy = french.replace('[Event "Fixture"]', '[Event "Other event"]')
    center_game = game("Central", "Capture", "1. d4 d5 2. e4 dxe4")
    inconsistent_game = game("Inconsistent", "Opponent", "1. d4 d5 2. Nf3 Nf6")
    owned_alt = next(line for line in result_body["lines"] if line["root_move"] == "g1f3")
    duplicate_game = chess.pgn.Game()
    duplicate_game.headers["White"] = "Public duplicate"
    duplicate_game.headers["Black"] = "Public opponent"
    duplicate_game.headers["Result"] = "1-0"
    replay = chess.Board()
    node = duplicate_game
    for text in owned_alt["pv"].split():
        move = replay.parse_uci(text)
        node = node.add_variation(move)
        replay.push(move)
    node.add_variation(next(iter(replay.legal_moves)))
    profile_sample = (
        str(duplicate_game)
        + "\n\n"
        + sample
        + "\n"
        + french
        + "\n"
        + french_copy
        + "\n"
        + black_french
        + "\n"
        + late_french
        + "\n"
        + str(frontier_game)
        + "\n\n"
        + repeated
        + "\n"
        + center_game
        + "\n"
        + game("Branch", "Response", "1. d4 d5 2. Nf3 e6 3. e3 Nf6")
        + "\n"
        + game("Branch Two", "Response", "1. d4 d5 2. Nf3 Nf6 3. e3 e6")
        + "\n"
        + inconsistent_game
    )
    for index in range(11):
        profile_sample += "\n" + game(f"Sample {index}", f"Opponent {index}", "1. Nf3 Nf6")
    old_index = reference_dir / REFERENCE_INDEX
    old_hash = hashlib.sha256(old_index.read_bytes()).hexdigest()
    import chess_coach.opening_profile_index as profile_index

    original_moves_for = profile_index.moves_for

    def one_inconsistent(game_value):
        result = original_moves_for(game_value)
        if game_value.headers.get("White") == "Inconsistent":
            moves, positions = result
            ply, _parent, san, uci, shapes = positions[1]
            positions[1] = (ply, position_key(chess.Board()), san, uci, shapes)
            return moves, positions
        return result

    with monkeypatch.context() as patch:
        patch.setattr(reference_source, "SOURCE_BYTES", len(archive.read_bytes()))
        patch.setattr(
            reference_source, "SOURCE_SHA256", hashlib.sha256(archive.read_bytes()).hexdigest()
        )
        patch.setattr(reference_source, "_decode", lambda file: (profile_sample.encode(), False))
        patch.setattr(profile_index, "moves_for", one_inconsistent)
        ordered_coverage = build_profile(tmp_path, "learner")
        assert (ordered_coverage["accepted"], ordered_coverage["duplicates"]) == (23, 3), (
            ordered_coverage["accepted"],
            ordered_coverage["duplicates"],
            ordered_coverage["examined"],
        )
        with pytest.raises(ValueError, match="already exists"):
            build_profile(tmp_path, "learner")
    assert hashlib.sha256(old_index.read_bytes()).hexdigest() == old_hash
    # The first-turn page checks both colors against the ordered public index.
    from chess_coach.opening_snapshot import import_snapshot
    from chess_coach.opening_unfamiliar import explore_unfamiliar

    experiment_path = data_dir / "first-turn.sqlite"
    experiment_db = Database(experiment_path)
    experiment_db.initialize()
    import_snapshot(experiment_db)
    ingest_pgn(experiment_db, game("Learner", "Other", "1. d4 d5 2. c4 e6", second=8))
    ingest_pgn(experiment_db, game("Other", "Learner", "1. e4 e5 2. Nf3 Nc6", second=9))
    experiment_db.connection.commit()
    result = explore_unfamiliar(experiment_db, tmp_path, "learner")
    assert result["white_count"] == result["black_count"] == 1
    assert result["parent"] == "e4" and result["parent_count"] == 1
    assert result["white"]["uci"] == "e2e3" and result["black"]["uci"] == "e7e6"
    assert len(result["white"]["line"]["san"]) == 4

    # Context inventory keeps checked history and public source replay separate.
    import contextlib
    import sys

    from chess_coach.opening_context_inventory import inventory
    from chess_coach.opening_unfamiliar_measure_first import at_path

    anchored = at_path(experiment_db, "learner", 1, "white", ["d2d4", "d7d5"])
    assert anchored is not None and anchored[0]["ply"] == 3
    assert at_path(experiment_db, "learner", 1, "white", ["d2d4", "g8f6"]) is None

    before_inventory = experiment_db.connection.total_changes
    before_inventory_hash = hashlib.sha256(experiment_path.read_bytes()).hexdigest()
    contexts = inventory(experiment_db, tmp_path, "learner")
    assert contexts["status"] == "prepared"
    assert contexts["limits"]["parents_per_color"] == 2
    assert all(group["omitted"] >= 0 for group in contexts["contexts"].values())
    assert {len(item["path"]) for item in contexts["contexts"]["white"]["parents"]} == {0, 2}
    assert {len(item["path"]) for item in contexts["contexts"]["black"]["parents"]} == {1}
    items = [
        item
        for group in contexts["contexts"].values()
        for parent in group["parents"]
        for item in parent["items"]
    ]
    supported = next(item for item in items if item["source"] is not None)
    white_context = next(
        parent for parent in contexts["contexts"]["white"]["parents"] if len(parent["path"]) == 2
    )
    response_tree = next(
        item["distance"] for item in white_context["items"] if item["uci"] == "g1f3"
    )
    assert response_tree["branches"] >= 2 and response_tree["counts"]["responses"] >= 2
    assert response_tree["history"]["status"] == "checked"
    assert response_tree["counts"]["revised_edges"] >= 1
    assert response_tree["limits"]["branch_plies"] == 4
    assert response_tree["transpositions"] >= 1
    assert response_tree["branch_partition"]["new_branches"] >= 1
    assert supported["source"]["source_history"]["ply"] >= 1
    assert supported["selection"]["sample_identity"] == contexts["sample_identity"]
    assert supported["selection"]["reference_index_sha256"] == contexts["reference_index_sha256"]
    assert supported["selection"]["source"]["reference"] == supported["source"]["line"]["reference"]
    assert (
        supported["selection"]["source"]["prefix_sha256"]
        == supported["source"]["source_history"]["prefix_sha256"]
    )
    assert all(
        item["history"] in {"seen_in_checked_sample", "not_seen_in_checked_sample"}
        for item in items
    )
    assert experiment_db.connection.total_changes == before_inventory
    empty_root = tmp_path / "unavailable-context"
    (empty_root / ".runtime" / "planning").mkdir(parents=True, mode=0o700)
    assert inventory(experiment_db, empty_root, "learner")["status"] == "unavailable"

    from chess_coach import cli as context_cli

    with monkeypatch.context() as context_patch, contextlib.redirect_stdout(io.StringIO()) as out:
        context_patch.delenv("CHESS_DB", raising=False)
        context_patch.delenv("CHESS_SCHEMA_COMPAT", raising=False)
        context_patch.setattr(
            sys,
            "argv",
            [
                "chess-coach",
                "--db",
                str(experiment_path),
                "repertoire",
                "--learner",
                "learner",
                "--unfamiliar-contexts",
                "--project-root",
                str(tmp_path),
            ],
        )
        context_patch.setattr(
            Database, "initialize", lambda *_: pytest.fail("read-only CLI initialized DB")
        )
        context_patch.setattr(
            Database, "__init__", lambda *_args, **_kwargs: pytest.fail("CLI constructed DB")
        )
        context_cli.main()
    cli_contexts = json.loads(out.getvalue())
    assert cli_contexts["version"] == "opening-context-inventory-v1"
    assert cli_contexts["status"] == "prepared"
    for color in ("white", "black"):
        assert [parent["path"] for parent in cli_contexts["contexts"][color]["parents"]] == [
            parent["path"] for parent in contexts["contexts"][color]["parents"]
        ]
    assert experiment_db.connection.total_changes == before_inventory
    assert hashlib.sha256(experiment_path.read_bytes()).hexdigest() == before_inventory_hash
    app_first = create_app(
        db_path=experiment_path,
        project_root=tmp_path,
        subject="learner",
        actor="reviewer",
        corpus="test",
        login="login",
        origin="https://coach.invalid",
    )
    client_first = app_first.test_client()

    # A versioned comparison covers every legal root in one bounded search.
    # The equal-to-50 reference gap is admitted; a one-point wider gap is not.
    from chess_coach.opening_measure_prepare import V1, V2

    scores = {"reference": 150}

    fake_engine = tmp_path / "reference-engine"
    fake_engine.write_text("#!/bin/sh\nexit 0\n")
    fake_engine.chmod(0o700)

    all_roots = _reference_search(scores, fake_retained)

    _conditional_fit_workflow(tmp_path, monkeypatch, fake_engine, all_roots, scores)
    _unfamiliar_public_fork_workflow(tmp_path, monkeypatch)

    # New context previews and downloads revalidate without recording exposure.
    import html
    import re

    import chess.engine
    import chess.pgn

    from chess_coach.opening_context_choice import reason as context_reason
    from chess_coach.opening_context_choice import token as context_token

    chosen = next(
        item
        for item in items
        if context_reason(contexts, item) == "available"
        and item["selection"]["color"] == "white"
        and len(item["selection"]["path"]) == 2
    )
    black_choice = next(
        item
        for item in items
        if context_reason(contexts, item) == "available" and item["selection"]["color"] == "black"
    )
    choice = context_token(chosen["selection"])
    from chess_coach.opening_context_choice import select as select_context
    from chess_coach.opening_context_preview import preview as context_preview

    base_contexts = inventory(experiment_db, tmp_path, "learner", annotation=False)
    selected_contexts = inventory(experiment_db, tmp_path, "learner", annotation=choice)
    for reduced in (base_contexts, selected_contexts):
        assert reduced["sample_identity"] == contexts["sample_identity"]
        assert reduced["reference_index_sha256"] == contexts["reference_index_sha256"]
        for color in ("white", "black"):
            original = contexts["contexts"][color]["parents"]
            checked = reduced["contexts"][color]["parents"]
            assert [(p["parent"], p["path"]) for p in checked] == [
                (p["parent"], p["path"]) for p in original
            ]
            for left, right in zip(original, checked, strict=True):
                assert [item["selection"] for item in left["items"]] == [
                    item["selection"] for item in right["items"]
                ]
    base_choice = select_context(base_contexts, choice)
    selected_choice = select_context(selected_contexts, choice)
    assert base_choice["source"] == chosen["source"]
    assert not {"distance", "owned_comparison", "comparison"} & base_choice.keys()
    for field in ("distance", "owned_comparison", "comparison"):
        assert selected_choice[field] == chosen[field]
    assert (
        context_preview(base_contexts, choice)["version"]
        == context_preview(contexts, choice)["version"]
    )
    assert (
        context_preview(selected_contexts, choice)["version"]
        == context_preview(contexts, choice)["version"]
    )
    annotated = [
        item
        for group in selected_contexts["contexts"].values()
        for parent in group["parents"]
        for item in parent["items"]
        if "distance" in item
    ]
    assert len(annotated) == 1 and annotated[0]["selection"] == chosen["selection"]
    with pytest.raises(ValueError, match="selection"):
        select_context(base_contexts, "0" * 64)
    import chess_coach.opening_context_collect as context_collect

    starting_parent = next(
        parent["parent"]
        for parent in contexts["contexts"]["white"]["parents"]
        if not parent["path"]
    )
    with monkeypatch.context() as invalid_path:
        invalid_path.setattr(
            context_collect,
            "ordered",
            lambda _contexts: ([((starting_parent, ("a2a3",)), 1)], 0, False),
        )
        with pytest.raises(ValueError, match="parent differs"):
            inventory(experiment_db, tmp_path, "learner", annotation=False)
    before_web_hash = hashlib.sha256(experiment_path.read_bytes()).hexdigest()

    # Prepare one public result with the same all-root synthetic engine used below.
    from chess_coach.opening_public_comparison_prepare import prepare as prepare_public_comparison
    from chess_coach.opening_public_comparison_read import key as comparison_key
    from chess_coach.opening_public_comparison_read import legacy_key as comparison_legacy_key
    from chess_coach.opening_public_proof_files import ATTEMPTS as COMPARISON_ATTEMPTS
    from chess_coach.opening_public_proof_files import _path as comparison_slot

    with monkeypatch.context() as public_engine:
        public_engine.setattr(opening_search, "retained_search", all_roots)
        public_engine.setattr(
            opening_engine,
            "start_engine",
            lambda *args, **kwargs: (
                Engine(),
                SimpleNamespace(
                    id={}, options={"MultiPV": SimpleNamespace(type="spin", min=1, max=256)}
                ),
            ),
        )
        from chess_coach import ops_opening_public_comparison as public_comparison_cli

        public_engine.setenv("CHESS_DB", str(experiment_path))
        public_engine.setenv("CHESS_SUBJECT", "learner")
        public_engine.delenv("CHESS_SCHEMA_COMPAT", raising=False)
        public_engine.setattr(
            sys,
            "argv",
            [
                "opening-public-comparison",
                "--project-root",
                str(tmp_path),
                "--selection",
                choice,
                "--engine",
                str(fake_engine),
            ],
        )
        with contextlib.redirect_stdout(io.StringIO()) as public_output:
            public_comparison_cli.main()
        assert "admitted" in public_output.getvalue()
        previous_public = {
            path: hashlib.sha256(path.read_bytes()).hexdigest()
            for path in reference_dir.glob("opening-public-proof-*.json")
        }
        scores["reference"] = 151
        worse_public = prepare_public_comparison(
            experiment_db, tmp_path, "learner", choice, str(fake_engine)
        )
        scores["reference"] = 150
        assert worse_public["status"] == "materially_worse"
        old_comparison_key = comparison_key(chosen["selection"])
        old_comparison_slots = {
            comparison_slot(reference_dir, old_comparison_key, attempt): (
                comparison_slot(reference_dir, old_comparison_key, attempt).read_bytes()
                if comparison_slot(reference_dir, old_comparison_key, attempt).exists()
                else None
            )
            for attempt in range(COMPARISON_ATTEMPTS)
        }
        old_comparison_envelopes = {
            path: json.loads(raw) for path, raw in old_comparison_slots.items() if raw is not None
        }
        assert len(old_comparison_envelopes) == 2
        assert all(
            envelope["binding"] == old_comparison_key
            and envelope["payload"]["selection"] == chosen["selection"]
            and envelope["payload"]["configuration"]
            for envelope in old_comparison_envelopes.values()
        )
        assert all(
            hashlib.sha256(path.read_bytes()).hexdigest() == value
            for path, value in previous_public.items()
        )
        with pytest.raises(ValueError, match="selection"):
            prepare_public_comparison(
                experiment_db, tmp_path, "learner", "0" * 64, str(fake_engine)
            )
    assert hashlib.sha256(experiment_path.read_bytes()).hexdigest() == before_web_hash
    with monkeypatch.context() as read_only:
        read_only.setattr(
            chess.engine.SimpleEngine,
            "popen_uci",
            lambda *_args, **_kwargs: pytest.fail("engine used"),
        )
        read_only.setattr(
            opening_engine,
            "start_engine",
            lambda *_args, **_kwargs: pytest.fail("public engine used on GET"),
        )
        read_only.setattr(
            "chess_coach.web_tactical_exposure.record",
            lambda *_args, **_kwargs: pytest.fail("exposure recorded"),
        )
        chooser = client_first.get(
            "/repertoire/unfamiliar?contexts=1", base_url="https://coach.invalid", headers=headers
        )
        assert chooser.status_code == 200 and b"Explore opening responses" in chooser.data
        assert b"history outside" in chooser.data.lower() and choice.encode() in chooser.data
        selected_page = client_first.get(
            f"/repertoire/unfamiliar?contexts=1&choice={choice}",
            base_url="https://coach.invalid",
            headers=headers,
        )
        assert selected_page.status_code == 200 and b"Public source" in selected_page.data
        assert b"more than 50 centipawns" in selected_page.data
        assert b"White to move after d4 d5" in selected_page.data
        assert ("Selected move: " + chosen["san"]).encode() in selected_page.data
        black_page = client_first.get(
            "/repertoire/unfamiliar?contexts=1&choice=" + context_token(black_choice["selection"]),
            base_url="https://coach.invalid",
            headers=headers,
        )
        assert black_page.status_code == 200 and b"Black to move after e4" in black_page.data
        assert ("Selected move: " + black_choice["san"]).encode() in black_page.data
        assert b"/course/study" not in selected_page.data
        match = re.search(rb"href=\"([^\"]+download=1[^\"]+)\"", selected_page.data)
        assert match is not None
        download = client_first.get(
            html.unescape(match.group(1).decode()),
            base_url="https://coach.invalid",
            headers=headers,
        )
        assert download.status_code == 200 and download.mimetype == "application/x-chess-pgn"
        wrong_version = client_first.get(
            f"/repertoire/unfamiliar?contexts=1&choice={choice}&download=1&version={'0' * 64}",
            base_url="https://coach.invalid",
            headers=headers,
        )
        assert wrong_version.status_code == 409
        downloaded = chess.pgn.read_game(io.StringIO(download.get_data(as_text=True)))
        assert downloaded is not None
        profile = chosen["source"]["profile"]
        source_url = chosen["source"]["line"]["site"] or profile["source"]
        assert all(
            value in downloaded.comment
            for value in (source_url, profile["source"], profile["license"], profile["license_url"])
        )
        stale = client_first.get(
            "/repertoire/unfamiliar?contexts=1&choice=" + "0" * 64,
            base_url="https://coach.invalid",
            headers=headers,
        )
        assert stale.status_code == 409
    assert hashlib.sha256(experiment_path.read_bytes()).hexdigest() == before_web_hash
    assert (
        client_first.get("/repertoire/unfamiliar", base_url="https://coach.invalid").status_code
        == 403
    )
    page = client_first.get(
        "/repertoire/unfamiliar", base_url="https://coach.invalid", headers=headers
    )
    assert (
        page.status_code == 200
        and b"Exploratory" in page.data
        and b"Black reply to e4" in page.data
    )
    assert b"CC BY-SA 4.0" in page.data and b"Style compatibility" in page.data
    assert page.data.count(b"No current owned first-turn decision") == 2

    # Optional comparisons use current owned first turns and never mutate the course report.
    import chess_coach.opening_decision_budget as decision_budget
    import chess_coach.opening_unfamiliar_measure_state as measure_state
    from chess_coach.opening_snapshot import GRAPH_SHA256, SOURCE, VERSION
    from chess_coach.opening_unfamiliar_measure import measurements

    pinned = PipelineConfig(learner="learner", opening_version=VERSION, opening_source=SOURCE)
    for owned_game in (1, 2):
        assert (
            run_opening(experiment_db, owned_game, game_input(experiment_db, owned_game), pinned)[
                "status"
            ]
            == "complete"
        )
    experiment_db.connection.commit()
    calls = []
    kind = {"status": "queued"}

    def synthetic_states(
        _db, _root, _learner, decision, *, deadline=None, with_identity=False, budget=None
    ):
        choice = decision["catalog"]["items"][0]
        calls.append((decision["color"], decision["ply"]))
        if kind["status"] != "complete":
            return {choice["uci"]: {"status": kind["status"]}}
        board = chess.Board(decision["fen"])
        lines = []
        for root in (decision["played_uci"], choice["uci"]):
            b = board.copy()
            moves = [root]
            b.push_uci(root)
            for _ in range(2):
                reply = next(iter(b.legal_moves))
                moves.append(reply.uci())
                b.push(reply)
            score = -100 if root == choice["uci"] and decision["color"] == "black" else 0
            lines.append(
                {"root_move": root, "score_value": score, "depth": 8, "pv": " ".join(moves)}
            )
        value = {
            "status": "complete",
            "lines": lines,
            "work": {"nodes": 100, "node_limit_exceeded": False},
        }
        if with_identity:
            value["_identity"] = "a" * 64
        return {choice["uci"]: value}

    real_statuses = measure_state.statuses
    with monkeypatch.context() as patch:
        patch.setattr(decision_budget, "VERSION", VERSION)
        patch.setattr(decision_budget, "SOURCE", SOURCE)
        patch.setattr(decision_budget, "GRAPH_SHA256", GRAPH_SHA256)
        patch.setattr(measure_state, "statuses", synthetic_states)
        before_changes = experiment_db.connection.total_changes
        before_data_version = experiment_db.connection.execute("PRAGMA data_version").fetchone()[0]
        previous_slot = (planning_dir / "opening-comparison-slot.json").read_bytes()
        found = measurements(experiment_db, tmp_path, "learner", result)
        assert calls == [("white", 1), ("black", 2)]
        assert found["white"]["status"] == found["black"]["status"] == "queued"
        anchored_contexts = inventory(experiment_db, tmp_path, "learner")
        advanced_anchor = next(
            item["owned_comparison"]
            for parent in anchored_contexts["contexts"]["white"]["parents"]
            for item in parent["items"]
            if len(parent["path"]) == 2 and item["uci"] == "g1f3"
        )
        assert advanced_anchor["status"] == "queued"
        assert advanced_anchor["decision"]["game_id"] == 1
        assert advanced_anchor["decision"]["ply"] == 3
        current = client_first.get(
            "/repertoire/unfamiliar", base_url="https://coach.invalid", headers=headers
        )
        assert current.data.count(b"Comparison pending") == 2
        assert current.data.count(b"Open the verified comparison") == 2
        kind["status"] = "complete"
        current = client_first.get(
            "/repertoire/unfamiliar", base_url="https://coach.invalid", headers=headers
        )
        assert current.data.count(b"Current comparison at depth 8") == 2
        assert b"50 cp disadvantage limit" in current.data

        # The requested ninth move also reaches rehearsal and versioned PGN export.
        import chess_coach.opening_experiment_current as experiment_current

        patch.setattr(experiment_current, "statuses", synthetic_states)
        white = found["white"]
        white_decision = white["decision"]
        white_move = white["choice"]["uci"]
        experiment_path_url = (
            f"/repertoire/games/{white_decision['game_id']}/openings/"
            f"{white_decision['position_id']}/experiment/{white_move}"
        )
        assert (
            client_first.get(
                experiment_path_url, base_url="https://coach.invalid", headers=headers
            ).status_code
            == 200
        )
        assert (
            client_first.get(
                experiment_path_url + "?download=1",
                base_url="https://coach.invalid",
                headers=headers,
            ).status_code
            == 200
        )
        revision = client_first.get(
            experiment_path_url + "/course", base_url="https://coach.invalid", headers=headers
        )
        assert revision.status_code == 200
        version_match = re.search(
            r"version: <code>([0-9a-f]{64})</code>", revision.get_data(as_text=True)
        )
        assert version_match
        assert (
            client_first.get(
                experiment_path_url + "/course?download=1&version=" + version_match.group(1),
                base_url="https://coach.invalid",
                headers=headers,
            ).status_code
            == 200
        )

        kind["status"] = "stale"
        current = client_first.get(
            "/repertoire/unfamiliar", base_url="https://coach.invalid", headers=headers
        )
        assert current.data.count(b"earlier comparison is stale") == 2
        assert experiment_db.connection.total_changes == before_changes
        assert (
            experiment_db.connection.execute("PRAGMA data_version").fetchone()[0]
            > before_data_version
        )
        assert (planning_dir / "opening-comparison-slot.json").read_bytes() == previous_slot

        # Admission independently rechecks both choices beyond the normal eight.
        import chess_coach.opening_queue_request as queue_request
        from chess_coach.opening_measure_source import selection as source_selection
        from chess_coach.opening_unfamiliar_course import preview as course_preview

        baseline_course = course_preview(experiment_db, tmp_path, "learner")
        with client_first.session_transaction(base_url="https://coach.invalid") as session:
            unfamiliar_csrf = session["csrf"]
        patch.setattr(queue_request, "read", lambda _path: None)
        for color in ("white", "black"):
            item = found[color]
            decision = item["decision"]
            alternative = item["choice"]["uci"]
            normal = inspect_opening(
                experiment_db, decision["game_id"], decision["position_id"], "learner"
            )
            assert decision["catalog"]["items"][:8] == normal["catalog"]["items"]
            assert item["choice"] not in normal["catalog"]["items"]
            binding, _ = source_selection(
                experiment_db, decision["game_id"], decision["position_id"], "learner", alternative
            )
            assert (
                binding["alternative"] == alternative and binding["decision_fen"] == decision["fen"]
            )
            decision_path = (
                f"/repertoire/games/{decision['game_id']}/openings/{decision['position_id']}"
            )
            decision_page = client_first.get(
                decision_path + "?alternative=" + alternative,
                base_url="https://coach.invalid",
                headers=headers,
            )
            assert f'value="{alternative}"'.encode() in decision_page.data
            queued_response = client_first.post(
                decision_path + "/compare",
                data={"csrf": unfamiliar_csrf, "alternative": alternative},
                base_url="https://coach.invalid",
                headers={**headers, "Origin": "https://coach.invalid"},
            )
            assert queued_response.status_code == 302
            queued_payload = json.loads((planning_dir / "opening-comparison-slot.json").read_text())
            assert queued_payload["source"]["alternative"] == alternative
            assert queued_payload["source"]["decision_fen"] == decision["fen"]
            patch.setattr(measure_state, "statuses", real_statuses)
            real_page = client_first.get(
                "/repertoire/unfamiliar", base_url="https://coach.invalid", headers=headers
            )
            assert b"Comparison pending for a later worker run" in real_page.data
            patch.setattr(measure_state, "statuses", synthetic_states)
            assert (
                course_preview(experiment_db, tmp_path, "learner")["version"]
                == baseline_course["version"]
            )
            (planning_dir / "opening-comparison-slot.json").write_bytes(previous_slot)

        # A changed indexed source cannot supply a comparison.
        black_position = found["black"]["decision"]["position_id"]
        old_fen = experiment_db.connection.execute(
            "SELECT fen FROM positions WHERE id=?", (black_position,)
        ).fetchone()[0]
        experiment_db.connection.execute(
            "UPDATE positions SET fen=? WHERE id=?", (old_fen + " ", black_position)
        )
        experiment_db.connection.commit()
        stale = measurements(experiment_db, tmp_path, "learner", result)
        assert stale["black"]["status"] == "missing"
        experiment_db.connection.execute(
            "UPDATE positions SET fen=? WHERE id=?", (old_fen, black_position)
        )
        experiment_db.connection.commit()

    # The private course and its PGN contain the same checked two-color lessons.
    from chess_coach.opening_unfamiliar_course import preview as unfamiliar_course_preview

    course_path = "/repertoire/unfamiliar/course"
    assert client_first.get(course_path, base_url="https://coach.invalid").status_code == 403
    version_before = experiment_db.connection.execute("PRAGMA data_version").fetchone()[0]
    from datetime import UTC, datetime

    before_delivery = datetime.now(UTC).isoformat()
    page = client_first.get(course_path, base_url="https://coach.invalid", headers=headers)
    assert page.status_code == 200 and b"Exploratory opening course preview" in page.data
    assert b"In Lichess, use Preview for an interactive chapter" in page.data
    assert b"Moves in a Study do not update your coach practice record" in page.data
    assert b"Play White" in page.data and b"Play Black" in page.data
    assert b"pause" in page.data and b"Revisit" in page.data and b"CC BY-SA 4.0" in page.data
    assert page.data.count(b"pause and choose") == 2
    assert b"True" not in page.data and b"False" not in page.data
    match = re.search(r"Version: <code>([0-9a-f]{64})</code>", page.get_data(as_text=True))
    assert match
    course_version = match.group(1)
    course = unfamiliar_course_preview(experiment_db, tmp_path, "learner")
    assert course["version"] == course_version and len(course["chapters"]) == 2
    from chess_coach.tactical_exposure_admission import eligible
    from chess_coach.tactical_exposure_check import check as exposure_check
    from chess_coach.tactical_exposure_progress import qualifying

    observed = experiment_db.connection.execute(
        """SELECT e.prompt_key FROM tactical_exposures e
        WHERE e.artifact_hash=? AND e.kind='served' AND NOT EXISTS
        (SELECT 1 FROM tactical_exposures earlier WHERE earlier.subject=e.subject
         AND earlier.prompt_key=e.prompt_key AND earlier.occurred_at<?) LIMIT 1""",
        (course_version, before_delivery),
    ).fetchone()
    assert observed is not None
    key = observed[0]
    assert exposure_check(experiment_db, "learner", key) == "provided"
    assert (
        exposure_check(experiment_db, "learner", key, answered_at=before_delivery) == "not_recorded"
    )
    assert exposure_check(experiment_db, "other", key) == "not_recorded"
    assert not eligible(experiment_db, "learner", {"prompt_key": key})
    from chess_coach.related_capture_position import prompt_key

    row = {"subject": "learner", "prompt_fen": course["chapters"][0]["fen"]}
    assert qualifying(experiment_db, row, "correct", datetime.now(UTC).isoformat()) == (
        "not_held_out",
        "provided",
    )
    unprovided = prompt_key("4k3/8/8/8/8/8/4q3/4R1K1 w - - 0 1")
    assert eligible(experiment_db, "learner", {"prompt_key": unprovided})
    assert all(
        lesson["mode"] == "conceal"
        and lesson["orientation"] == lesson["color"]
        and lesson["source"]["selection_hash"]
        and lesson["source"]["reference"]
        and lesson["source_snapshot"]["prompt_fen"] == lesson["fen"]
        for lesson in course["chapters"]
    )
    assert (
        client_first.get(
            course_path + "?download=1", base_url="https://coach.invalid", headers=headers
        ).status_code
        == 409
    )
    download_path = course_path + "?download=1&version=" + course_version
    download = client_first.get(download_path, base_url="https://coach.invalid", headers=headers)
    assert download.status_code == 200 and "no-store" in download.headers["Cache-Control"]
    stream = io.StringIO(download.get_data(as_text=True))
    for color, lesson in zip(("white", "black"), course["chapters"], strict=True):
        parsed = chess.pgn.read_game(stream)
        assert parsed is not None and not parsed.errors
        assert parsed.board().fen() == result[color]["line"]["fen"]
        assert [move.uci() for move in parsed.mainline_moves()] == result[color]["line"]["moves"]
        assert parsed.comment == lesson["note"]
        assert "Exploratory" in parsed.comment and "CC BY-SA 4.0" in parsed.comment
    assert chess.pgn.read_game(stream) is None
    assert experiment_db.connection.execute("PRAGMA data_version").fetchone()[0] > version_before

    # The group and a nondefault one-branch course share one checked source.
    import os

    from chess_coach.opening_unfamiliar_options import group as unfamiliar_options

    group_report, options = unfamiliar_options(experiment_db, tmp_path, "learner")
    assert len(options["white"]) >= 2 and options["black"]
    selected = next(
        item["selection"] for item in options["white"] if item["uci"] != result["white"]["uci"]
    )
    assert group_report["sample_identity"] == result["sample_identity"]
    import chess_coach.opening_unfamiliar_guard as unfamiliar_guard

    identity = unfamiliar_guard._identity
    checked = []

    def changed_group_index(path):
        value = identity(path)
        checked.append(value)
        return value if len(checked) == 1 else (*value[:-1], value[-1] + 1)

    with monkeypatch.context() as patch:
        patch.setattr(unfamiliar_guard, "_identity", changed_group_index)
        with pytest.raises(ValueError, match="index changed"):
            unfamiliar_options(experiment_db, tmp_path, "learner")
    checked.clear()
    with monkeypatch.context() as patch:
        patch.setattr(unfamiliar_guard, "_identity", changed_group_index)
        with pytest.raises(ValueError, match="index changed"):
            unfamiliar_options(experiment_db, tmp_path, "learner", include_fit=True)
    choice_page = client_first.get(
        "/repertoire/unfamiliar?choices=1", base_url="https://coach.invalid", headers=headers
    )
    assert choice_page.status_code == 200 and b"Choose an exploratory opening" in choice_page.data
    import chess_coach.opening_fit as opening_fit
    from chess_coach.tactical_course_budget import PreviewUnavailable as FitUnavailable

    with monkeypatch.context() as patch:
        patch.setattr(opening_fit, "collect", lambda *_: (_ for _ in ()).throw(FitUnavailable()))
        deferred = client_first.get(
            "/repertoire/unfamiliar?choices=1", base_url="https://coach.invalid", headers=headers
        )
    assert deferred.status_code == 200 and b"All choices remain exploratory" in deferred.data
    assert b"Exploratory:" in deferred.data and b"Learning opportunity fit" not in deferred.data
    selected_page = client_first.get(
        course_path, query_string=selected, base_url="https://coach.invalid", headers=headers
    )
    assert selected_page.status_code == 200 and b"Play White" in selected_page.data
    assert b"CC BY-SA 4.0" in selected_page.data and b"Play Black" not in selected_page.data
    selected_course = unfamiliar_course_preview(experiment_db, tmp_path, "learner", selected)
    selected_version = selected_course["version"]
    assert selected_course["selection"] == selected and len(selected_course["chapters"]) == 1

    # A real queued v2 artifact must reach the selected course through the
    # bounded hint scan, current owned decision, and repeated source proof.
    import chess_coach.opening_queue_request as real_queue_request
    import chess_coach.opening_queue_view as real_queue_view
    import chess_coach.opening_unfamiliar_course_hints as real_course_hints
    import chess_coach.opening_unfamiliar_course_proof as real_course_proof
    from chess_coach.opening_measure_prepare import V1 as MEASURE_V1
    from chess_coach.opening_measure_reference import ReferenceIterations as CourseIterations
    from chess_coach.opening_unfamiliar_measure_decision import candidate as course_candidate

    selected_item = selected_course["report"]["white"]
    course_directory = tmp_path / ".runtime" / "course-reference-hints"
    course_directory.mkdir(mode=0o700)
    course_engine = tmp_path / "course-reference-engine"
    course_engine.write_text("#!/bin/sh\nexit 0\n")
    course_engine.chmod(0o700)
    original_location = real_queue_request.location

    def course_location(database, root, learner):
        _, identity = original_location(database, root, learner)
        return course_directory, identity

    def course_config(database, game_id, _engine, board=None, policy=MEASURE_V1):
        return real_measure_config(database, game_id, str(course_engine), board, policy)

    def course_roots(
        _engine, board, position, _limit, roots, _deadline, *, bounds, reference=False
    ):
        assert reference and set(roots) == set(board.legal_moves)
        state = CourseIterations(board, position, roots, bounds)
        for rank, root in enumerate(roots, 1):
            replay, pv = board.copy(), [root]
            replay.push(root)
            for _ in range(2):
                move = next(iter(replay.legal_moves))
                pv.append(move)
                replay.push(move)
            state.add(
                {
                    "multipv": rank,
                    "pv": pv,
                    "score": chess.engine.PovScore(chess.engine.Cp(0), board.turn),
                    "depth": 10,
                    "nodes": 100000,
                    "time": 1.0,
                }
            )
        return state, None

    with monkeypatch.context() as course_test:
        course_test.setattr(decision_budget, "VERSION", VERSION)
        course_test.setattr(decision_budget, "SOURCE", SOURCE)
        course_test.setattr(decision_budget, "GRAPH_SHA256", GRAPH_SHA256)
        course_found = course_candidate(
            experiment_db, "learner", 1, "white", chess.Board().fen(), selected_item
        )
        assert course_found is not None
        selected_decision, selected_choice = course_found
        for module in (
            real_queue_request,
            queue_worker,
            real_queue_view,
            real_course_hints,
            real_course_proof,
        ):
            course_test.setattr(module, "location", course_location)
        course_test.setattr(queue_binding, "_config", course_config)
        course_test.setattr(opening_measure, "_config", course_config)
        course_test.setattr(opening_search, "retained_search", course_roots)
        course_test.setattr(
            opening_engine,
            "start_engine",
            lambda *args, **kwargs: (
                Engine(),
                SimpleNamespace(
                    id={}, options={"MultiPV": SimpleNamespace(type="spin", min=1, max=256)}
                ),
            ),
        )
        before_course = experiment_db.connection.total_changes
        requested = real_queue_request.admit(
            experiment_db,
            tmp_path,
            "learner",
            selected_decision["game_id"],
            selected_decision["position_id"],
            selected_choice["uci"],
        )
        queue_worker.run(experiment_db, pinned, tmp_path)
        course_artifact = queue_artifact.load(course_directory, requested)
        assert course_artifact["version"] == "opening-catalog-measurement-v2"
        checked_course = unfamiliar_course_preview(experiment_db, tmp_path, "learner", selected)
        assert checked_course["measurement"]["source_identity"] == requested["id"]
        assert checked_course["measurement"]["played"]["depth"] == 10
        assert checked_course["measurement"]["reason"] is None
        assert checked_course["version"] != selected_course["version"]
        assert experiment_db.connection.total_changes == before_course

    black_selection = options["black"][0]["selection"]
    black_course = unfamiliar_course_preview(experiment_db, tmp_path, "learner", black_selection)
    assert [chapter["orientation"] for chapter in black_course["chapters"]] == ["black"]
    assert black_course["report"]["black"]["uci"] == black_selection["move"]
    selected_download = client_first.get(
        course_path,
        query_string={**selected, "download": 1, "version": selected_version},
        base_url="https://coach.invalid",
        headers=headers,
    )
    assert selected_download.status_code == 200
    selected_pgn = chess.pgn.read_game(io.StringIO(selected_download.get_data(as_text=True)))
    assert selected_pgn and not selected_pgn.errors
    assert [move.uci() for move in selected_pgn.mainline_moves()] == selected_course["report"][
        "white"
    ]["line"]["moves"]
    assert "Exploratory" in selected_pgn.comment and "CC BY-SA 4.0" in selected_pgn.comment
    bad_parent = {**selected, "parent": "changed"}
    assert (
        client_first.get(
            course_path, query_string=bad_parent, base_url="https://coach.invalid", headers=headers
        ).status_code
        == 409
    )
    index_path = planning_dir / PROFILE_INDEX
    info = index_path.stat()
    os.utime(index_path, ns=(info.st_atime_ns, info.st_mtime_ns + 1))
    assert (
        client_first.get(
            course_path,
            query_string={**selected, "download": 1, "version": selected_version},
            base_url="https://coach.invalid",
            headers=headers,
        ).status_code
        == 409
    )
    selected_course = unfamiliar_course_preview(experiment_db, tmp_path, "learner", selected)
    selected_version = selected_course["version"]
    assert (
        unfamiliar_course_preview(experiment_db, tmp_path, "learner")["version"] == course_version
    )

    # Admission replays the line and source binding even if content is rehashed.
    from chess_coach.opening_unfamiliar_course import VERSION as UNFAMILIAR_VERSION
    from chess_coach.opening_unfamiliar_study_course import build as build_unfamiliar_study

    def rehash_unfamiliar(value):
        value["version"] = digest(
            canonical(
                {
                    "schema": UNFAMILIAR_VERSION,
                    "report": value["report"],
                    "chapters": value["chapters"],
                }
            )
        )
        return value["version"]

    selected_admission = build_unfamiliar_study(selected_course, selected_version)
    assert len(selected_admission["course"]["chapters"]) == 1
    assert selected_admission["course"]["chapters"][0]["orientation"] == "white"
    with pytest.raises(ValueError, match="version"):
        build_unfamiliar_study(selected_course, course_version)

    altered_course = copy.deepcopy(course)
    altered_game = chess.pgn.read_game(io.StringIO(altered_course["chapters"][0]["pgn"]))
    assert altered_game is not None
    tail = altered_game.end()
    assert tail.parent is not None
    tail.parent.remove_variation(tail)
    altered_course["chapters"][0]["pgn"] = str(altered_game)
    with pytest.raises(ValueError, match="line differs"):
        build_unfamiliar_study(altered_course, rehash_unfamiliar(altered_course))
    altered_course = copy.deepcopy(course)
    altered_course["chapters"][0]["source"]["license"] = "unrelated"
    with pytest.raises(ValueError, match="chapter differs"):
        build_unfamiliar_study(altered_course, rehash_unfamiliar(altered_course))

    # Exact unfamiliar previews use the existing strict private Study ledger.
    import os
    import sys
    from contextlib import nullcontext

    from chess_coach import (
        opening_unfamiliar_study,
        ops_opening_study_publish,
        study_anonymous,
        study_session,
    )
    from chess_coach.study_remote import StudyError
    from tests.test_private_study import Provider

    unfamiliar_provider = Provider()
    with monkeypatch.context() as cli:
        calls = []
        cli.setattr(
            ops_opening_study_publish, "publish_unfamiliar", lambda *args: calls.append(args)
        )
        cli.setattr(
            sys,
            "argv",
            [
                "publish",
                "--project-root",
                str(tmp_path),
                "--unfamiliar",
                "--color",
                selected["color"],
                "--parent",
                selected["parent"],
                "--move",
                selected["move"],
                "--preview-version",
                selected_version,
            ],
        )
        ops_opening_study_publish.main()
        assert calls == [(tmp_path, selected_version, selected)]

    with monkeypatch.context() as patch:
        patch.setenv("CHESS_DB", str(experiment_path))
        patch.setattr(
            study_session.httpx, "Client", lambda **_kwargs: nullcontext(unfamiliar_provider)
        )
        patch.setattr(study_anonymous, "request", unfamiliar_provider.anonymous)
        patch.delenv("LICHESS_STUDY_TOKEN", raising=False)
        with pytest.raises(ValueError, match="credentials"):
            opening_unfamiliar_study.publish_locked(tmp_path, course_version)
        assert unfamiliar_provider.created == 0
        assert not (planning_dir / f"opening-study-{course_version}-intent.json").exists()
        # A browser request is exact, private, resumable, and never publishes on GET.
        from concurrent.futures import ThreadPoolExecutor

        from chess_coach import opening_study_worker
        from chess_coach.pipeline_lock import pipeline_lock

        def threaded_post(browser, target, data):
            with ThreadPoolExecutor(max_workers=1) as pool:
                return pool.submit(
                    browser.post,
                    target,
                    data=data,
                    base_url="https://coach.invalid",
                    headers={**headers, "Origin": "https://coach.invalid"},
                ).result()

        study_path = course_path + "/study"
        with client_first.session_transaction(base_url="https://coach.invalid") as session:
            study_csrf = session["csrf"]
        form = {**selected, "version": selected_version, "csrf": study_csrf}
        post_headers = {**headers, "Origin": "https://coach.invalid"}
        assert (
            client_first.post(
                study_path, data=form, base_url="https://coach.invalid", headers=post_headers
            ).status_code
            == 409
        )
        assert not (planning_dir / "opening-study-request.json").exists()
        assert (
            client_first.post(
                study_path,
                data={**form, "csrf": "wrong"},
                base_url="https://coach.invalid",
                headers=post_headers,
            ).status_code
            == 403
        )
        patch.setenv("LICHESS_STUDY_TOKEN", "fixture-token")
        with monkeypatch.context() as browser:
            provider = Provider()
            provider.timeout_create = False
            request = provider.request

            def malformed_create(method, url, **kwargs):
                response = request(method, url, **kwargs)
                if method == "POST" and url.endswith("/api/study"):
                    return study_session.httpx.Response(200, content=b"{", request=response.request)
                return response

            browser.setattr(provider, "request", malformed_create)
            browser.setattr(study_session.httpx, "Client", lambda **_kwargs: nullcontext(provider))
            browser.setattr(study_anonymous, "request", provider.anonymous)
            assert (
                client_first.post(
                    study_path,
                    data={**form, "version": "0" * 64},
                    base_url="https://coach.invalid",
                    headers=post_headers,
                ).status_code
                == 409
            )
            assert threaded_post(client_first, study_path, form).status_code == 302
            slot = planning_dir / "opening-study-request.json"
            queued = slot.read_bytes()
            assert (
                client_first.post(
                    study_path, data=form, base_url="https://coach.invalid", headers=post_headers
                ).status_code
                == 302
            )
            assert slot.read_bytes() == queued and provider.created == 0
            pending_page = client_first.get(
                course_path,
                query_string=selected,
                base_url="https://coach.invalid",
                headers=headers,
            )
            assert b"Publication is queued" in pending_page.data and slot.read_bytes() == queued
            with monkeypatch.context() as unavailable:
                unavailable.delenv("LICHESS_STUDY_TOKEN")
                waiting = client_first.get(
                    course_path,
                    query_string=selected,
                    base_url="https://coach.invalid",
                    headers=headers,
                )
                assert b"Publication is queued" in waiting.data
                assert b"credentials are unavailable" in waiting.data
            with pipeline_lock(experiment_path, sync=True):
                opening_study_worker.run(experiment_db, "learner", tmp_path)
            assert provider.created == 0 and json.loads(slot.read_text())["state"] == "incomplete"
            opening_study_worker.run(experiment_db, "learner", tmp_path)
            assert provider.created == 1 and json.loads(slot.read_text())["state"] == "incomplete"
            other = {**black_selection, "version": black_course["version"], "csrf": study_csrf}
            assert (
                client_first.post(
                    study_path, data=other, base_url="https://coach.invalid", headers=post_headers
                ).status_code
                == 409
            )
            opening_study_worker.run(experiment_db, "learner", tmp_path)
            assert json.loads(slot.read_text())["state"] == "incomplete"
            opening_study_worker.run(experiment_db, "learner", tmp_path)
            assert json.loads(slot.read_text())["state"] == "complete"
            before_get = slot.read_bytes()
            verified = client_first.get(
                course_path,
                query_string=selected,
                base_url="https://coach.invalid",
                headers=headers,
            )
            assert b"Open verified private Study" in verified.data and provider.created == 1
            import chess_coach.opening_study_receipt as study_receipt
            from chess_coach import opening_study_request_prior

            receipt_path = planning_dir / f"opening-study-{selected_version}-intent.json"
            receipt_state = json.loads(receipt_path.read_text())
            with monkeypatch.context() as malformed:
                for bad_time in (None, 5, "invalid", "2026-01-01"):
                    malformed.setattr(
                        study_receipt,
                        "read",
                        lambda _path, value=bad_time: {**receipt_state, "verified_at": value},
                    )
                    assert (
                        study_receipt.verified(
                            planning_dir, "learner", selected_version, selected_admission
                        )
                        is None
                    )
                malformed.setattr(opening_study_request_prior, "read", lambda _path: None)
                previous = json.loads(slot.read_text())
                with pytest.raises(ValueError, match="incomplete"):
                    opening_study_request_prior.unchanged(
                        previous,
                        {**previous, "version": "a" * 64},
                        previous["database"],
                        "learner",
                        planning_dir,
                    )
            assert slot.read_bytes() == before_get
            opening_study_worker.run(experiment_db, "learner", tmp_path)
            assert provider.created == 1 and slot.read_bytes() == before_get

        # The selected course adds only current bounded scores to the public line.
        from chess_coach.opening_unfamiliar_study_current import admitted

        def short_states(*args, **kwargs):
            from chess_coach.opening_queue_proof import complete

            decision = args[3]
            values = synthetic_states(*args, **kwargs)
            for alternative, value in values.items():
                if value["status"] == "complete":
                    value["lines"][0]["pv"] = value["lines"][0]["root_move"]
                    for line in value["lines"]:
                        line.update(
                            status="limited",
                            score_kind="cp",
                            score_bound="exact",
                            score_pov=decision["color"],
                            semantics="same-board-roots-v1",
                            role="candidate",
                            decision_fen=decision["fen"],
                        )
                    source = {"played": decision["played_uci"], "alternative": alternative}
                    assert complete(value, source, chess.Board(decision["fen"]))
            return values

        with monkeypatch.context() as measured:
            import chess_coach.opening_unfamiliar_course_measure as course_measure

            measured.setattr(
                course_measure,
                "hints",
                lambda _db, _root, _learner, _parent, _item, _budget: {1, 2},
            )
            measured.setattr(decision_budget, "VERSION", VERSION)
            measured.setattr(decision_budget, "SOURCE", SOURCE)
            measured.setattr(decision_budget, "GRAPH_SHA256", GRAPH_SHA256)
            measured.setattr(measure_state, "statuses", short_states)

            def check_hint_lookup():
                # Artifact hints are bounded and cannot replace the current proof.
                from contextlib import nullcontext
                from types import SimpleNamespace

                import chess_coach.opening_unfamiliar_course_hints as course_hints
                from chess_coach.deep_selection_source import learner_key
                from chess_coach.fact_fingerprint import canonical, digest
                from chess_coach.opening_queue_binding import identity

                database = ["fixture"]
                item = {"uci": "e2e4", "child_key": "child"}
                source = {
                    "game_id": 1,
                    "learner_key": learner_key("learner"),
                    "decision_fen": "parent",
                    "alternative": item["uci"],
                    "child": item["child_key"],
                }
                payload = {
                    "version": "opening-catalog-measurement-v1",
                    "source": source,
                    "configuration": {},
                    "result": {"status": "complete"},
                }
                name = f"opening-comparison-{identity(database, source, {})}-0.json"
                envelope = {"measurement": payload, "sha256": digest(canonical(payload))}
                other = {**source, "game_id": 2, "alternative": "d2d4"}
                other_name = f"opening-comparison-{identity(database, other, {})}-0.json"
                invalid_name = f"opening-comparison-{'f' * 64}-0.json"
                entries = [
                    SimpleNamespace(name=value) for value in (name, other_name, invalid_name)
                ]
                values = {
                    name: envelope,
                    other_name: {"measurement": {**payload, "source": other}, "sha256": "invalid"},
                    invalid_name: None,
                }
                with monkeypatch.context() as hint_test:
                    hint_test.setattr(course_hints, "location", lambda *_: (planning_dir, database))
                    hint_test.setattr(
                        course_hints.os, "scandir", lambda *_: nullcontext(iter(entries))
                    )
                    hint_test.setattr(course_hints, "read", lambda path: values[path.name])
                    fake_budget = SimpleNamespace(check=lambda: None)
                    assert course_hints.hints(
                        experiment_db, tmp_path, "learner", "parent", item, fake_budget
                    ) == {1}
                    hint_test.setattr(course_hints, "MAX_ARTIFACTS", 2)
                    assert not course_hints.hints(
                        experiment_db, tmp_path, "learner", "parent", item, fake_budget
                    )

                # An unusable hinted proof cannot hide the next current candidate.
                with monkeypatch.context() as stale_hint:
                    rows = [({"id": 2}, "white"), ({"id": 1}, "white")]
                    stale_hint.setattr(course_measure, "recent", lambda *_: (rows, {}))
                    stale_hint.setattr(
                        course_measure,
                        "candidates",
                        lambda *_: iter(
                            (
                                ({"game_id": 2, "position_id": 20, "ply": 1}, {}),
                                ({"game_id": 1, "position_id": 10, "ply": 1}, {}),
                            )
                        ),
                    )
                    stale_hint.setattr(
                        course_measure, "checked", lambda *_, **__: {"status": "complete"}
                    )
                    proofs = iter((None, {}))
                    stale_hint.setattr(course_measure, "verify", lambda *_: next(proofs))
                    budget = SimpleNamespace(scope=lambda **_: nullcontext())
                    value = course_measure._lookup(
                        experiment_db, tmp_path, "learner", "white", chess.Board(), item, budget
                    )
                    assert value["_decision"] == {"game_id": 1, "position_id": 10, "ply": 1}
                    assert value["decision"] == value["_decision"]

            check_hint_lookup()

            kind["status"] = "complete"
            measured_course = unfamiliar_course_preview(
                experiment_db, tmp_path, "learner", selected
            )
            assert measured_course["legacy_version"] == selected_version
            assert measured_course["version"] != selected_version
            assert "source_stamp" not in measured_course["measurement"]

            # Newer matching games without a comparison must not hide a current older one.
            memory = Database(":memory:")
            experiment_db.connection.backup(memory.connection)
            memory.path = experiment_path
            for second in (10, 11):
                ingest_pgn(
                    memory, game("Learner", f"New {second}", "1. d4 d5 2. c4 e6", second=second)
                )
                game_id = memory.connection.execute("SELECT max(id) FROM games").fetchone()[0]
                assert (
                    run_opening(memory, game_id, game_input(memory, game_id), pinned)["status"]
                    == "complete"
                )

            def older_only(*args, **kwargs):
                if args[3]["game_id"] != 1:
                    return {args[3]["catalog"]["items"][0]["uci"]: {"status": "missing"}}
                return short_states(*args, **kwargs)

            with monkeypatch.context() as older:
                older.setattr(measure_state, "statuses", older_only)
                older_course = unfamiliar_course_preview(memory, tmp_path, "learner", selected)
                assert older_course["measurement"]["decision"]["game_id"] == 1
                assert "an earlier game you played" in older_course["chapters"][0]["note"]
                from chess_coach.opening_unfamiliar_course_payload import payload as course_payload
                from chess_coach.opening_unfamiliar_measured_alias import measured_alias

                previous_measurement = {
                    key: value
                    for key, value in older_course["measurement"].items()
                    if key != "decision"
                }
                previous_payload, _ = course_payload(
                    older_course["report"], selected, previous_measurement
                )
                previous_version = digest(canonical(previous_payload))
                previous_course = measured_alias(older_course, previous_version)
                assert previous_course["version"] == previous_version
                assert "decision" not in previous_course["measurement"]
                assert (
                    measured_alias(previous_course, older_course["version"])["version"]
                    == (older_course["version"])
                )
                assert measured_alias(older_course, "0" * 64) is older_course
                assert build_unfamiliar_study(previous_course, previous_version)

                import chess_coach.opening_unfamiliar_legacy as legacy_resolver

                with monkeypatch.context() as alias_test:
                    alias_test.setattr(
                        legacy_resolver, "preview", lambda *_args, **_kwargs: older_course
                    )
                    restored = legacy_resolver.resolve(
                        memory, tmp_path, "learner", selected, previous_version, planning_dir
                    )
                    assert restored["version"] == previous_version
                    assert build_unfamiliar_study(restored, previous_version)

                study_course = build_unfamiliar_study(older_course, older_course["version"])
                pgn = study_course["course"]["chapters"][0]["pgn"]
                assert "an earlier game you played" in pgn and "your game 1" not in pgn
                from chess_coach.opening_unfamiliar_lesson import lesson as opening_lesson

                sensitive = copy.deepcopy(older_course["measurement"])
                sensitive["decision"]["game_id"] = 948271635
                chapter = opening_lesson(
                    older_course["report"],
                    selected["color"],
                    older_course["report"][selected["color"]],
                    sensitive,
                )
                assert "948271635" not in chapter["pgn"]
                import chess_coach.web_unfamiliar_course as course_view

                with monkeypatch.context() as rendered:
                    rendered.setattr(
                        course_view, "preview", lambda *_args: copy.deepcopy(older_course)
                    )
                    rendered.setattr(course_view, "status", lambda *_args: None)
                    page = client_first.get(
                        course_path,
                        query_string={**selected, "version": older_course["version"]},
                        base_url="https://coach.invalid",
                        headers=headers,
                    )
                    from flask import url_for

                    decision = older_course["measurement"]["decision"]
                    with app_first.test_request_context():
                        link = url_for(
                            "repertoire_views.opening_decision",
                            game_id=decision["game_id"],
                            position_id=decision["position_id"],
                            alternative=selected["move"],
                        )
                    assert page.status_code == 200 and link.encode() in page.data
                    assert b"Inspect the measured decision" in page.data
                    download = client_first.get(
                        course_path,
                        query_string={
                            **selected,
                            "version": older_course["version"],
                            "download": "1",
                        },
                        base_url="https://coach.invalid",
                        headers=headers,
                    )
                    assert download.status_code == 200
                    assert b"an earlier game you played" in download.data
                    assert b"your game 1" not in download.data
                    previous_download = client_first.get(
                        course_path,
                        query_string={**selected, "version": previous_version, "download": "1"},
                        base_url="https://coach.invalid",
                        headers=headers,
                    )
                    assert previous_download.status_code == 200
                    assert b"an earlier game you played" not in previous_download.data

                from chess_coach.opening_unfamiliar_course import legacy_from

                assert legacy_from(older_course)["version"] == older_course["legacy_version"]

                older.setattr(
                    measure_state,
                    "statuses",
                    lambda _db, _root, _learner, decision, **_kwargs: {
                        decision["catalog"]["items"][0]["uci"]: {"status": "stale"}
                    },
                )
                stale = unfamiliar_course_preview(memory, tmp_path, "learner", selected)
                assert (
                    "measurement" not in stale
                    and stale["version"] == older_course["legacy_version"]
                )

                from chess_coach.tactical_course_deadline import PreviewDeadline

                def timed_out(*_args, **_kwargs):
                    raise PreviewDeadline()

                older.setattr(measure_state, "statuses", timed_out)
                expired = unfamiliar_course_preview(memory, tmp_path, "learner", selected)
                assert expired["version"] == stale["version"] and "measurement" not in expired
            memory.close()

            import chess_coach.opening_unfamiliar_course_proof as measure_proof

            with monkeypatch.context() as changed_metadata:
                changed_metadata.setattr(measure_proof, "fingerprint", lambda *_args: [["changed"]])
                assert (
                    unfamiliar_course_preview(experiment_db, tmp_path, "learner", selected)[
                        "version"
                    ]
                    == measured_course["version"]
                )
            assert "shorter than three plies" in measured_course["chapters"][0]["note"]
            assert build_unfamiliar_study(measured_course, measured_course["version"])
            forged = copy.deepcopy(measured_course)
            forged["measurement"]["other"]["score"] += 1
            from chess_coach.opening_unfamiliar_course import MEASURED_VERSION

            forged["version"] = digest(
                canonical(
                    {
                        "schema": MEASURED_VERSION,
                        "report": forged["report"],
                        "chapters": forged["chapters"],
                        "selection": forged["selection"],
                        "measurement": forged["measurement"],
                    }
                )
            )
            with pytest.raises(ValueError, match="measurement differs"):
                build_unfamiliar_study(forged, forged["version"])

            import chess_coach.opening_unfamiliar_selected as selected_source

            original_selected = selected_source.selected
            selected_deadlines = []

            def counted_selected(*args, **kwargs):
                selected_deadlines.append(kwargs.get("deadline"))
                return original_selected(*args, **kwargs)

            measured.setattr(selected_source, "selected", counted_selected)
            with admitted(
                experiment_path,
                planning_dir,
                tmp_path,
                "learner",
                measured_course["version"],
                selected,
            ):
                pass
            assert len(selected_deadlines) == 2
            assert selected_deadlines[0] is not None and len(set(selected_deadlines)) == 1
            selected_deadlines.clear()
            with admitted(
                experiment_path, planning_dir, tmp_path, "learner", selected_version, selected
            ):
                pass
            assert len(selected_deadlines) == 2
            assert selected_deadlines[0] is not None and len(set(selected_deadlines)) == 1
            import chess_coach.opening_unfamiliar_legacy as legacy_admission

            with monkeypatch.context() as missing_intent:
                missing_intent.setattr(legacy_admission, "retained", lambda *_args: False)
                with (
                    pytest.raises(ValueError, match="previous opening intent"),
                    admitted(
                        experiment_path,
                        planning_dir,
                        tmp_path,
                        "learner",
                        selected_version,
                        selected,
                    ),
                ):
                    pass
            measured_page = client_first.get(
                course_path,
                query_string=selected,
                base_url="https://coach.invalid",
                headers=headers,
            )
            assert b"shorter than three plies" in measured_page.data
            measured_pgn = client_first.get(
                course_path,
                query_string={**selected, "version": measured_course["version"], "download": "1"},
                base_url="https://coach.invalid",
                headers=headers,
            )
            assert measured_pgn.status_code == 200 and b"licensed public game" in measured_pgn.data
            assert b'[White "Learner"]' not in measured_pgn.data
            repeated_pgn = client_first.get(
                course_path,
                query_string={**selected, "version": measured_course["version"], "download": "1"},
                base_url="https://coach.invalid",
                headers=headers,
            )
            assert repeated_pgn.status_code == 200 and repeated_pgn.data == measured_pgn.data
            selected_deadlines.clear()
            legacy_page = client_first.get(
                course_path,
                query_string={**selected, "version": selected_version},
                base_url="https://coach.invalid",
                headers=headers,
            )
            assert b"Open verified private Study" in legacy_page.data
            assert selected_deadlines == [None]

            def changed_scores(*args, **kwargs):
                values = short_states(*args, **kwargs)
                for value in values.values():
                    if value["status"] == "complete":
                        value["lines"][1]["score_value"] += 1
                return values

            measured.setattr(measure_state, "statuses", changed_scores)
            assert (
                unfamiliar_course_preview(experiment_db, tmp_path, "learner", selected)["version"]
                != measured_course["version"]
            )
            measured.setattr(measure_state, "statuses", short_states)
            kind["status"] = "stale"
            assert (
                unfamiliar_course_preview(experiment_db, tmp_path, "learner", selected)["version"]
                == selected_version
            )
            assert (
                client_first.get(
                    course_path,
                    query_string={
                        **selected,
                        "version": measured_course["version"],
                        "download": "1",
                    },
                    base_url="https://coach.invalid",
                    headers=headers,
                ).status_code
                == 409
            )

        with admitted(
            experiment_path, planning_dir, tmp_path, "learner", selected_version, selected
        ) as selected_source:
            assert selected_source[0]["course_sha256"] == selected_admission["course_sha256"]
        with (
            pytest.raises(ValueError, match="version"),
            admitted(experiment_path, planning_dir, tmp_path, "learner", course_version, selected),
        ):
            pass
        assert unfamiliar_provider.created == 0
        with pytest.raises(ValueError, match="version"):
            opening_unfamiliar_study.publish_locked(tmp_path, "0" * 64)
        assert unfamiliar_provider.created == 0
        import chess_coach.opening_unfamiliar_public as public_source

        with monkeypatch.context() as missing:
            missing.setattr(public_source, "_private_file", lambda *_args: False)
            with pytest.raises(ValueError, match="version"):
                opening_unfamiliar_study.publish_locked(tmp_path, course_version)
        assert unfamiliar_provider.created == 0
        unfamiliar_provider.scopes = "study:read"
        with pytest.raises(StudyError, match="scopes"):
            opening_unfamiliar_study.publish_locked(tmp_path, course_version)
        assert unfamiliar_provider.created == 0
        unfamiliar_provider.scopes = "study:read,study:write"

        # Index drift after freeze must abort before provider creation.
        original_freeze = opening_study_session.freeze

        def change_unfamiliar_source(*args):
            guard = original_freeze(*args)
            index = planning_dir / PROFILE_INDEX
            info = index.stat()
            os.utime(index, ns=(info.st_atime_ns, info.st_mtime_ns + 1))
            return guard

        with monkeypatch.context() as changed:
            changed.setattr(opening_study_session, "freeze", change_unfamiliar_source)
            with pytest.raises(ValueError, match="source changed"):
                opening_unfamiliar_study.publish_locked(tmp_path, course_version)
        assert unfamiliar_provider.created == 0
        with pytest.raises(StudyError, match="unknown"):
            opening_unfamiliar_study.publish_locked(tmp_path, course_version)
        frozen = planning_dir / f"opening-study-{course_version}-course.json"
        intent = planning_dir / f"opening-study-{course_version}-intent.json"
        assert frozen.is_file() and frozen.stat().st_mode & 0o777 == 0o400
        assert intent.is_file() and unfamiliar_provider.created == 1
        assert not unfamiliar_provider.uploaded

        # Source drift blocks upload, but uncertain creation can be reconciled read-only.
        original_pgn = experiment_db.connection.execute(
            "SELECT pgn FROM games WHERE id=1"
        ).fetchone()[0]
        experiment_db.connection.execute(
            "UPDATE games SET pgn=replace(pgn, ?, ?) WHERE id=1",
            ('[Event "Fixture"]', '[Event "Changed fixture"]'),
        )
        experiment_db.connection.commit()
        with pytest.raises(ValueError, match="version"):
            opening_unfamiliar_study.publish_locked(tmp_path, course_version)
        assert not unfamiliar_provider.uploaded
        with monkeypatch.context() as cli:
            cli.setattr(
                sys,
                "argv",
                [
                    "publish",
                    "--project-root",
                    str(tmp_path),
                    "--preview-version",
                    course_version,
                    "--reconcile-only",
                ],
            )
            ops_opening_study_publish.main()
        assert json.loads(intent.read_text())["study"] == "abcd1234"
        assert unfamiliar_provider.created == 1 and not unfamiliar_provider.uploaded
        experiment_db.connection.execute("UPDATE games SET pgn=? WHERE id=1", (original_pgn,))
        from chess_coach.style_time_projection import update_projection

        update_projection(experiment_db.connection, 1)
        experiment_db.connection.commit()
        with pytest.raises(StudyError, match="unknown"):
            opening_unfamiliar_study.publish_locked(tmp_path, course_version)
        assert len(unfamiliar_provider.uploaded) == 1
        opening_unfamiliar_study.publish_locked(tmp_path, course_version)
        assert unfamiliar_provider.created == 1 and len(unfamiliar_provider.uploaded) == 2
        assert [item["orientation"] for item in unfamiliar_provider.uploaded] == ["white", "black"]
        assert all(item["mode"] == "conceal" for item in unfamiliar_provider.uploaded)
        assert [item["pgn"] for item in unfamiliar_provider.uploaded] == [
            item["pgn"] for item in course["chapters"]
        ]
        receipt = json.loads(intent.read_text())
        assert receipt["chapters"] == ["done", "done"] and len(receipt["chapter_ids"]) == 2
        assert receipt["empty_chapter"] == unfamiliar_provider.empty_id
        assert all(
            receipt[flag]
            for flag in ("complete", "privacy_verified", "anonymous_verified", "ordered_verified")
        )
        with monkeypatch.context() as cli:
            cli.setattr(
                sys,
                "argv",
                [
                    "publish",
                    "--project-root",
                    str(tmp_path),
                    "--unfamiliar",
                    "--preview-version",
                    course_version,
                ],
            )
            ops_opening_study_publish.main()
        assert unfamiliar_provider.created == 1 and len(unfamiliar_provider.uploaded) == 2
        unfamiliar_provider.anonymous_status = 200
        with pytest.raises(StudyError, match="anonymous"):
            opening_unfamiliar_study.publish_locked(tmp_path, course_version)
        unfamiliar_provider.anonymous_status = 401
        unfamiliar_provider.uploaded.reverse()
        with pytest.raises(StudyError, match="order"):
            opening_unfamiliar_study.publish_locked(tmp_path, course_version)
        unfamiliar_provider.uploaded.reverse()
        original = unfamiliar_provider.uploaded[1]["pgn"]
        altered = chess.pgn.read_game(io.StringIO(original))
        altered.comment = "Attribution removed."
        unfamiliar_provider.uploaded[1]["pgn"] = str(altered)
        with pytest.raises(StudyError, match="different content"):
            opening_unfamiliar_study.publish_locked(tmp_path, course_version)
        unfamiliar_provider.uploaded[1]["pgn"] = original

    empty = explore_unfamiliar(experiment_db, tmp_path / "missing", "learner")
    assert empty["white"] is None and empty["black"] is None
    missing_app = create_app(
        db_path=experiment_path,
        project_root=tmp_path / "missing",
        subject="learner",
        actor="reviewer",
        corpus="test",
        login="login",
        origin="https://coach.invalid",
    )
    missing_client = missing_app.test_client()
    missing_page = missing_client.get(
        course_path, base_url="https://coach.invalid", headers=headers
    )
    assert missing_page.status_code == 200 and b"no PGN can be downloaded" in missing_page.data
    assert (
        b"No verified White lesson" in missing_page.data
        and b"No verified Black lesson" in missing_page.data
    )
    missing_match = re.search(
        r"Version: <code>([0-9a-f]{64})</code>", missing_page.get_data(as_text=True)
    )
    assert missing_match
    missing_version = missing_match.group(1)
    assert (
        missing_client.get(
            course_path + "?download=1&version=" + missing_version,
            base_url="https://coach.invalid",
            headers=headers,
        ).status_code
        == 404
    )
    # One available color remains usable while the other is explicit and absent.
    import chess_coach.opening_unfamiliar_course as unfamiliar_course

    with monkeypatch.context() as patch:
        patch.setattr(
            unfamiliar_course, "explore_unfamiliar", lambda *_args: {**result, "black": None}
        )
        partial = client_first.get(course_path, base_url="https://coach.invalid", headers=headers)
        assert b"Play White" in partial.data and b"No verified Black lesson" in partial.data
        partial_match = re.search(
            r"Version: <code>([0-9a-f]{64})</code>", partial.get_data(as_text=True)
        )
        assert partial_match
        partial_export = client_first.get(
            course_path + "?download=1&version=" + partial_match.group(1),
            base_url="https://coach.invalid",
            headers=headers,
        )
        assert partial_export.status_code == 200
        partial_course = unfamiliar_course_preview(experiment_db, tmp_path, "learner")
        partial_study = build_unfamiliar_study(partial_course, partial_match.group(1))
        assert len(partial_study["course"]["chapters"]) == 1
        partial_stream = io.StringIO(partial_export.get_data(as_text=True))
        assert chess.pgn.read_game(partial_stream) is not None
        assert chess.pgn.read_game(partial_stream) is None
    # Unattributed-time history still excludes already imported exact first turns.
    ingest_pgn(experiment_db, game("Learner", "Other", "1. e3 e5 2. d4 d5"))
    ingest_pgn(experiment_db, game("Other", "Learner", "1. e4 e6 2. d4 d5"))
    experiment_db.connection.commit()
    assert (
        client_first.get(
            download_path, base_url="https://coach.invalid", headers=headers
        ).status_code
        == 409
    )
    later = explore_unfamiliar(experiment_db, tmp_path, "learner")
    assert later["white"] is None or later["white"]["uci"] != "e2e3"
    assert later["black"] is None or later["black"]["uci"] != "e7e6"
    # A same-count sample replacement changes the opaque source identity and version.
    ingest_pgn(experiment_db, game("Learner", "Other", "1. d4 d5 2. c4 e6", second=7))
    with monkeypatch.context() as patch:
        patch.setattr("chess_coach.opening_explore_recent.LIMIT", 2)
        before_replacement = unfamiliar_course_preview(experiment_db, tmp_path, "learner")
        ingest_pgn(experiment_db, game("Learner", "Other", "1. d4 d5 2. c4 e6", second=10))
        after_replacement = unfamiliar_course_preview(experiment_db, tmp_path, "learner")
        old_report, new_report = before_replacement["report"], after_replacement["report"]
        assert {k: v for k, v in old_report.items() if k != "sample_identity"} == {
            k: v for k, v in new_report.items() if k != "sample_identity"
        }
        assert old_report["sample_identity"] != new_report["sample_identity"]
        assert before_replacement["version"] != after_replacement["version"]
        assert (
            client_first.get(
                course_path + "?download=1&version=" + before_replacement["version"],
                base_url="https://coach.invalid",
                headers=headers,
            ).status_code
            == 409
        )
        experiment_db.connection.execute(
            "UPDATE games SET pgn=replace(pgn, ?, ?) WHERE id=(SELECT MAX(id) FROM games)",
            ('[Event "Fixture"]', '[Event "Changed fixture"]'),
        )
        experiment_db.connection.commit()
        changed_source = unfamiliar_course_preview(experiment_db, tmp_path, "learner")
        assert changed_source["version"] != after_replacement["version"]
        assert (
            client_first.get(
                course_path + "?download=1&version=" + after_replacement["version"],
                base_url="https://coach.invalid",
                headers=headers,
            ).status_code
            == 409
        )
    # A custom starting position can reach a standard child without playing its move.
    from chess_coach.opening_unfamiliar_history import seen as history_seen

    standard = chess.Board()
    standard.push_uci("g1f3")
    knight = {"uci": "g1f3", "child_key": position_key(standard)}
    setup = chess.Board()
    setup.remove_piece_at(chess.G1)
    setup.set_piece_at(chess.H4, chess.Piece(chess.KNIGHT, chess.WHITE))
    collision = chess.pgn.Game()
    collision.setup(setup)
    collision.headers["White"] = "Learner"
    collision.headers["Black"] = "Other"
    collision.add_variation(chess.Move.from_uci("h4f3"))
    ingest_pgn(experiment_db, str(collision))
    collision.headers["Variant"] = "Atomic"
    ingest_pgn(experiment_db, str(collision))
    setup = chess.Board()
    setup.halfmove_clock = 7
    collision = chess.pgn.Game()
    collision.setup(setup)
    collision.headers["White"] = "Learner"
    collision.headers["Black"] = "Other"
    collision.add_variation(chess.Move.from_uci("g1f3"))
    ingest_pgn(experiment_db, str(collision))
    experiment_db.connection.commit()
    assert not history_seen(experiment_db, "learner", knight, "white", position_key(chess.Board()))
    setup = chess.Board()
    setup.remove_piece_at(chess.E2)
    setup.set_piece_at(chess.E3, chess.Piece(chess.PAWN, chess.WHITE))
    collision = chess.pgn.Game()
    collision.setup(setup)
    collision.headers["White"] = "Other"
    collision.headers["Black"] = "Learner"
    first_custom = collision.add_variation(chess.Move.from_uci("e3e4"))
    first_custom.add_variation(chess.Move.from_uci("c7c5"))
    ingest_pgn(experiment_db, str(collision))
    experiment_db.connection.commit()
    parent = chess.Board()
    parent.push_uci("e2e4")
    reply = parent.copy()
    reply.push_uci("c7c5")
    black_collision = {"uci": "c7c5", "child_key": position_key(reply)}
    assert not history_seen(
        experiment_db, "learner", black_collision, "black", position_key(parent)
    )
    # A corrupted matching source is unknown, never evidence of unfamiliarity.
    ingest_pgn(experiment_db, game("Other", "Learner", "1. e4 c5 2. Nf3 d6"))
    experiment_db.connection.execute(
        "UPDATE positions SET uci=? WHERE game_id=(SELECT MAX(id) FROM games) AND ply=2",
        ("e7e6",),
    )
    experiment_db.connection.commit()
    assert history_seen(experiment_db, "learner", black_collision, "black", position_key(parent))

    # Replacing an index between the two reads or expiring mid-read cannot publish a result.
    import chess_coach.opening_unfamiliar_public as unfamiliar_public
    from chess_coach.opening_queue_budget import BrowserBudget
    from chess_coach.tactical_course_budget import PreviewUnavailable

    budget = BrowserBudget(experiment_db)
    identity = unfamiliar_public._identity
    identities = iter((identity(ordered_path := reference_dir / PROFILE_INDEX), (0, 0, 0, 0, 0)))
    with monkeypatch.context() as patch:
        patch.setattr(unfamiliar_public, "_identity", lambda _path: next(identities))
        assert (
            unfamiliar_public.public(
                tmp_path, "learner", position_key(chess.Board()), "e2e3", budget
            )
            is None
        )
    budget = BrowserBudget(experiment_db)
    with monkeypatch.context() as patch:

        def expire(*_args, **_kwargs):
            budget.expires = 0
            return None, "unavailable"

        patch.setattr(unfamiliar_public, "continuation", expire)
        with pytest.raises(PreviewUnavailable):
            unfamiliar_public.public(
                tmp_path, "learner", position_key(chess.Board()), "e2e3", budget
            )
    # The public index progress handler also interrupts SQLite execution.
    import time

    from chess_coach.opening_profile_lookup import guard as public_guard

    with sqlite3.connect(":memory:") as guarded:
        public_guard(guarded, time.monotonic() - 1)
        with pytest.raises(sqlite3.OperationalError, match="interrupted"):
            guarded.execute(
                "WITH RECURSIVE n(x) AS (VALUES(1) UNION ALL SELECT x+1 FROM n WHERE x<100000) "
                "SELECT sum(x) FROM n"
            ).fetchone()
        guarded.set_progress_handler(None, 0)
    # Explicit setup headers at the standard FEN are rejected by the queue
    # source gate; continue to the older admitted White and retain Black.
    setup_game = game("Learner", "Other", "1. d4 d5 2. c4 e6", second=59).replace(
        '[Event "Fixture"]',
        f'[SetUp "1"]\n[FEN "{chess.Board().fen()}"]\n[Event "Fixture"]',
    )
    ingest_pgn(experiment_db, setup_game)
    setup_id = experiment_db.connection.execute("SELECT MAX(id) FROM games").fetchone()[0]
    assert (
        run_opening(experiment_db, setup_id, game_input(experiment_db, setup_id), pinned)["status"]
        == "complete"
    )
    experiment_db.connection.commit()
    setup_position = experiment_db.connection.execute(
        "SELECT id FROM positions WHERE game_id=? AND ply=1", (setup_id,)
    ).fetchone()[0]
    with monkeypatch.context() as patch:
        patch.setattr(decision_budget, "VERSION", VERSION)
        patch.setattr(decision_budget, "SOURCE", SOURCE)
        patch.setattr(decision_budget, "GRAPH_SHA256", GRAPH_SHA256)
        with pytest.raises(ValueError):
            source_selection(
                experiment_db, setup_id, setup_position, "learner", result["white"]["uci"]
            )
        kind["status"] = "queued"
        patch.setattr(measure_state, "statuses", synthetic_states)
        fallback = measurements(experiment_db, tmp_path, "learner", result)
        assert fallback["white"]["decision"]["game_id"] == 1
        assert fallback["black"]["decision"]["game_id"] == 2

        def one_status_fails(_db, _root, _learner, decision, **kwargs):
            if decision["color"] == "white":
                raise ValueError("synthetic status failure")
            return synthetic_states(_db, _root, _learner, decision, **kwargs)

        patch.setattr(measure_state, "statuses", one_status_fails)
        independent = measurements(experiment_db, tmp_path, "learner", result)
        assert independent["white"]["status"] == "unavailable"
        assert independent["black"]["status"] == "queued"
    # A second actual opponent first move is a separate Black parent context.
    ingest_pgn(experiment_db, game("Other", "Learner", "1. d4 d5 2. Nf3 Nf6", second=10))
    multiple = inventory(experiment_db, tmp_path, "learner")
    black_parents = multiple["contexts"]["black"]["parents"]
    assert len(black_parents) == 2
    assert len({item["parent"] for item in black_parents}) == 2
    assert any(
        parent["truncated"]
        for group in multiple["contexts"].values()
        for parent in group["parents"]
    )
    broken_game = experiment_db.connection.execute("SELECT MAX(id) FROM games").fetchone()[0]
    experiment_db.connection.execute(
        "UPDATE positions SET uci=? WHERE game_id=? AND ply=2", ("a1a1", broken_game)
    )
    experiment_db.connection.commit()
    unknown = inventory(experiment_db, tmp_path, "learner")
    assert unknown["sample_failed"] >= 1 and unknown["sample_incomplete"]
    changed_comparison = next(
        item
        for group in unknown["contexts"].values()
        for parent in group["parents"]
        for item in parent["items"]
        if item["selection"]["parent"] == chosen["selection"]["parent"]
        and item["selection"]["move"] == chosen["selection"]["move"]
    )
    changed_selection = changed_comparison["selection"]
    assert changed_selection["sample_identity"] != chosen["selection"]["sample_identity"]
    assert context_token(changed_selection) != choice
    assert comparison_key(changed_selection) != old_comparison_key
    with pytest.raises(ValueError, match="opening selection changed"):
        select_context(unknown, choice)
    for binding in (comparison_key(changed_selection), comparison_legacy_key(changed_selection)):
        for attempt in range(COMPARISON_ATTEMPTS):
            slot = comparison_slot(reference_dir, binding, attempt)
            assert not slot.exists() and not slot.is_symlink()
    assert changed_comparison["comparison"] == {"status": "unmeasured"}
    for old_slot_path, raw in old_comparison_slots.items():
        if raw is None:
            assert not old_slot_path.exists() and not old_slot_path.is_symlink()
        else:
            assert old_slot_path.read_bytes() == raw
            envelope = json.loads(old_slot_path.read_bytes())
            assert envelope == old_comparison_envelopes[old_slot_path]
            assert envelope["binding"] == old_comparison_key
            assert (
                envelope["payload"]["configuration"]
                == old_comparison_envelopes[old_slot_path]["payload"]["configuration"]
            )

    unknown_distances = [
        item["distance"]
        for group in unknown["contexts"].values()
        for parent in group["parents"]
        for item in parent["items"]
        if item["distance"].get("counts")
    ]
    assert any(
        value["history"]["status"] == "incomplete" and value["counts"]["new_edges"] is None
        for value in unknown_distances
    )

    unknown_page = client_first.get(
        "/repertoire/unfamiliar?contexts=1", base_url="https://coach.invalid", headers=headers
    )
    assert unknown_page.status_code == 200 and b"withheld" in unknown_page.data
    assert all(
        item["history_incomplete"]
        for group in unknown["contexts"].values()
        for parent in group["parents"]
        for item in parent["items"]
    )
    experiment_db.close()

    start_key = position_key(chess.Board())
    legacy_profile = read_profile(tmp_path, "learner", start_key, "e2e4")
    assert "extended" not in legacy_profile and "min_span" not in legacy_profile
    assert all("later_only" not in shape for shape in legacy_profile["families"])
    assert all("extended_positions" not in example for example in legacy_profile["examples"])
    white_profile = read_profile(tmp_path, "learner", start_key, "e2e4", extended=True)
    assert {
        key: value
        for key, value in white_profile.items()
        if key not in {"extended", "min_span", "max_span", "examples"}
    } == {key: value for key, value in legacy_profile.items() if key != "examples"}
    assert [
        {
            key: value
            for key, value in item.items()
            if key not in {"extended_positions", "later_only"}
        }
        for item in white_profile["examples"]
    ] == legacy_profile["examples"]
    assert white_profile["games"] == 2
    assert any(
        shape["family"] == "french_advance" and shape["color"] == "white" and shape["count"] == 1
        for shape in white_profile["families"]
    )
    assert white_profile["short_windows"] == 0 and white_profile["window_cutoffs"] == 2
    late_shape = next(
        shape
        for shape in white_profile["extended"]["families"]
        if shape["family"] == "french_advance" and shape["color"] == "white"
    )
    assert (late_shape["count"], late_shape["later_only"]) == (2, 1)
    later_example = next(
        item for item in white_profile["examples"] if item["context"]["White"] == "Later"
    )
    assert ("french_advance", "white") in later_example["later_only"]
    black_profile = read_profile(tmp_path, "learner", start_key, "e2e3")
    assert black_profile["games"] == 1 and black_profile["short_windows"] == 1
    assert any(
        shape["family"] == "french_advance" and shape["color"] == "black" and shape["count"] == 1
        for shape in black_profile["families"]
    )
    ordered_path = reference_dir / PROFILE_INDEX
    with sqlite3.connect(ordered_path.as_uri() + "?mode=ro", uri=True) as ordered:
        repeater_id = next(
            row[0]
            for row in ordered.execute("SELECT id,context FROM games")
            if json.loads(row[1])["White"] == "Repeater"
        )
        occurrences = ordered.execute(
            "SELECT ply FROM moves WHERE game_id=? AND parent=? AND uci=? ORDER BY ply",
            (repeater_id, start_key, "g1f3"),
        ).fetchall()
        frontier_id = next(
            row[0]
            for row in ordered.execute("SELECT id,context FROM games")
            if json.loads(row[1])["White"] == "Frontier"
        )
        assert (
            ordered.execute(
                "SELECT COUNT(*) FROM moves WHERE game_id=?", (frontier_id,)
            ).fetchone()[0]
            == 52
        )
        frontier_parent, frontier_move = ordered.execute(
            "SELECT parent,uci FROM moves WHERE game_id=? AND ply=40", (frontier_id,)
        ).fetchone()
    assert occurrences == [(1,), (5,)]
    boundary_profile = read_profile(
        tmp_path, "learner", frontier_parent, frontier_move, extended=True
    )
    boundary_example = next(
        item for item in boundary_profile["examples"] if item["context"]["White"] == "Frontier"
    )
    assert boundary_example["first_ply"] == 40
    assert boundary_example["extended_positions"] == 13
    assert boundary_profile["extended"]["frontier_windows"] >= 1
    repeated_profile = read_profile(tmp_path, "learner", start_key, "g1f3")
    assert repeated_profile["games"] == 10 and repeated_profile["more_matches"]
    assert (
        next(
            item for item in repeated_profile["examples"] if item["context"]["White"] == "Repeater"
        )["first_ply"]
        == 1
    )
    empty_profile = read_profile(tmp_path, "learner", start_key, "e2e5")
    assert empty_profile["games"] == 0 and empty_profile["center"]["valid"] == 0
    d4_profile = read_profile(tmp_path, "learner", start_key, "d2d4")
    assert d4_profile["games"] == 5
    assert d4_profile["center"]["valid"] == 4
    assert d4_profile["center"]["capture"] == 1
    assert d4_profile["center"]["inconsistent"] == 1
    assert repeated_profile["center"]["short"] > 0
    for profile in (d4_profile, repeated_profile, empty_profile):
        center = profile["center"]
        assert (
            sum(center[key] for key in ("valid", "short", "inconsistent", "unavailable"))
            == profile["games"]
        )

    from chess_coach.opening_profile_center_replay import inspect as center_window

    def ordered_window(board, moves):
        parent = position_key(board)
        rows = []
        for ply, text in enumerate(moves, 1):
            move = board.parse_uci(text)
            rows.append((ply, position_key(board), text, board.san(move)))
            board.push(move)
        return rows, parent

    recapture_board = chess.Board()
    for text in ("e2e4", "d7d5", "e4d5"):
        recapture_board.push_uci(text)
    recapture_moves = ["e7e6", "d5e6", "f7e6", "g1f3"]
    recapture_rows, recapture_parent = ordered_window(recapture_board, recapture_moves)
    state, central = center_window(recapture_rows, 1, 4, recapture_parent, recapture_moves[0])
    assert state == "valid" and central["capture"] and central["recapture"]
    bad_rows = list(recapture_rows)
    ply, parent, _uci, _san = bad_rows[1]
    bad_rows[1] = (ply, parent, "0000", "--")
    assert center_window(bad_rows, 1, 4, recapture_parent, recapture_moves[0])[0] == "inconsistent"
    assert (
        center_window(recapture_rows[:3], 1, 4, recapture_parent, recapture_moves[0])[0]
        == "inconsistent"
    )
    assert (
        center_window(recapture_rows[:3], 1, 3, recapture_parent, recapture_moves[0])[0] == "short"
    )

    opening_board = chess.Board("4k3/8/4p3/3P4/8/8/8/4K3 w - - 0 1")
    opening_moves = ["d5e6", "e8e7", "e1d2", "e7e6"]
    opening_rows, opening_parent = ordered_window(opening_board, opening_moves)
    state, central = center_window(opening_rows, 1, 4, opening_parent, opening_moves[0])
    assert state == "valid" and central["opened_d"] and central["opened_e"]
    with monkeypatch.context() as patch:
        patch.setattr(profile_lookup, "GRAPH_SHA256", "different")
        assert read_profile(tmp_path, "learner", start_key, "e2e4") is None
    with monkeypatch.context() as patch:
        patch.setattr(profile_lookup, "SOURCE_SHA256", "different")
        assert read_profile(tmp_path, "learner", start_key, "e2e4") is None

    import chess_coach.opening_profile_read as profile_read

    nonfile = reference_dir / "not-an-index"
    nonfile.mkdir(mode=0o700)
    with monkeypatch.context() as patch:
        patch.setattr(profile_read, "INDEX_NAME", nonfile.name)
        assert read_profile(tmp_path, "learner", start_key, "e2e4") is None

    profile_url = route + "/profile"
    assert client.get(profile_url, base_url="https://coach.invalid").status_code == 403
    before_profile = len(engine_calls)
    profile_page = client.get(profile_url, base_url="https://coach.invalid", headers=headers)
    assert profile_page.status_code == 200
    assert (
        b"Your played move" in profile_page.data
        and b"One legal catalog alternative" in profile_page.data
    )
    assert (
        b"bounded convenience sample" in profile_page.data
        and b"Broadcast source" in profile_page.data
    )
    assert profile_lookup.SOURCE_SHA256.encode() in profile_page.data
    assert (
        f"Among {d4_profile['center']['valid']} complete, legally consistent four-ply windows".encode()
        in profile_page.data
    )
    assert b"Extended window: up to 36 positions" in profile_page.data
    assert b"First seen later" in profile_page.data
    assert b"1 contained a central pawn-on-pawn capture" in profile_page.data
    assert b"1 had inconsistent ordered moves" in profile_page.data
    assert b"had a shorter valid window" in profile_page.data
    assert b"played 0 cp; alternative 120 cp" in profile_page.data
    selected_profile = client.get(
        profile_url + "?alternative=g1f3", base_url="https://coach.invalid", headers=headers
    )
    assert (
        b"Selected catalog alternative" in selected_profile.data and b"Nf3" in selected_profile.data
    )
    assert (
        client.get(
            profile_url + "?alternative=e2e4", base_url="https://coach.invalid", headers=headers
        ).status_code
        == 404
    )
    assert len(engine_calls) == before_profile

    # The version changes when a distinct public chapter becomes available;
    # downloads are bound to the exact preview currently shown.
    assert path == db.path
    read_only = Database(path)
    statements = []
    read_only.connection.set_trace_callback(
        lambda sql: statements.append(sql.split(None, 1)[0].upper())
    )
    before_files = {
        item.name: (item.stat().st_size, item.stat().st_mtime_ns)
        for item in reference_dir.iterdir()
        if item.is_file()
    }
    with monkeypatch.context() as patch:
        patch.setattr("chess_coach.web_opening_course.database", lambda: read_only)
        course = client.get(course_url, base_url="https://coach.invalid", headers=headers)
    read_only.close()
    assert not {"INSERT", "UPDATE", "DELETE", "REPLACE"} & set(statements)
    after_files = {
        item.name: (item.stat().st_size, item.stat().st_mtime_ns)
        for item in reference_dir.iterdir()
        if item.is_file()
    }
    assert after_files == before_files
    assert course.status_code == 200
    assert b"1. Why study this position" in course.data
    assert b"2. Your worked comparison" in course.data
    assert b"3. Public continuation" in course.data and b"ungraded" in course.data
    assert b"CC BY-SA 4.0" in course.data and b"same position" in course.data
    version_match = re.search(
        r"Preview version: <code>([0-9a-f]{64})</code>", course.get_data(as_text=True)
    )
    assert version_match
    course_version = version_match.group(1)
    assert course_version != partial_version
    repeated_course = client.get(course_url, base_url="https://coach.invalid", headers=headers)
    assert course_version.encode() in repeated_course.data
    assert (
        client.get(
            course_url + "?download=1&version=" + partial_version,
            base_url="https://coach.invalid",
            headers=headers,
        ).status_code
        == 409
    )
    exported = client.get(
        course_url + "?download=1&version=" + course_version,
        base_url="https://coach.invalid",
        headers=headers,
    )
    assert exported.status_code == 200 and "no-store" in exported.headers["Cache-Control"]
    stream = io.StringIO(exported.get_data(as_text=True))
    explanation_chapter = chess.pgn.read_game(stream)
    owned_chapter = chess.pgn.read_game(stream)
    public_chapter = chess.pgn.read_game(stream)
    assert (
        explanation_chapter is not None and owned_chapter is not None and public_chapter is not None
    )
    assert chess.pgn.read_game(stream) is None
    assert not explanation_chapter.errors and not owned_chapter.errors and not public_chapter.errors
    assert "bounded estimates for two moves" in explanation_chapter.comment
    assert "ungraded" in public_chapter.comment
    assert all(
        game_value.headers["White"] == "White" and game_value.headers["Black"] == "Black"
        for game_value in (explanation_chapter, owned_chapter, public_chapter)
    )
    public_moves = [move.uci() for move in public_chapter.mainline_moves()]
    assert len(public_moves) == 4 and public_moves[0] == "g1f3"
    assert public_moves[: len(owned_alt["pv"].split())] != owned_alt["pv"].split()
    import chess_coach.opening_course_public_lookup as course_lookup

    with monkeypatch.context() as patch:
        patch.setattr(course_lookup, "MAX_GAMES", 1)
        duplicate_only = client.get(course_url, base_url="https://coach.invalid", headers=headers)
    assert (
        b"Partial preview" in duplicate_only.data
        and b"no distinct continuation" in duplicate_only.data
    )
    assert position_key(public_chapter.board()) == position_key(owned_chapter.board())
    assert explanation_chapter.board().fen() == owned_chapter.board().fen()
    from chess_coach.opening_revision_course import preview as legacy_preview
    from chess_coach.opening_revision_roles import three_roles
    from chess_coach.opening_study_course import build as build_opening_study
    from chess_coach.opening_study_revision import current as current_opening_study

    legacy = legacy_preview(db, tmp_path, "learner", 1, first_move, "g1f3")
    modern = three_roles(legacy)
    assert legacy["schema"] == "opening-revision-course-v1"
    assert [item["kind"] for item in legacy["chapters"]] == ["owned", "public"]
    assert modern["version"] == course_version
    legacy_study = build_opening_study(legacy, legacy["version"], 1, first_move, "g1f3")
    assert legacy_study["course"]["kind"] == "opening-study-course-v1"
    restored = current_opening_study(
        db, tmp_path, "learner", 1, first_move, "g1f3", legacy["version"], deadline=None
    )
    assert restored["version"] == legacy["version"] and restored["chapters"] == legacy["chapters"]
    assert build_opening_study(restored, legacy["version"], 1, first_move, "g1f3") == legacy_study
    with pytest.raises(ValueError, match="complete opening preview"):
        build_opening_study(
            {**modern, "schema": legacy["schema"]}, course_version, 1, first_move, "g1f3"
        )
    changed = {
        **modern,
        "chapters": [
            *modern["chapters"][:-1],
            {**modern["chapters"][-1], "pgn": modern["chapters"][-1]["pgn"] + "\n"},
        ],
    }
    with pytest.raises(ValueError, match="version differs"):
        build_opening_study(changed, course_version, 1, first_move, "g1f3")
    assert "CC BY-SA 4.0" in public_chapter.comment
    assert "https://database.lichess.org/" in public_chapter.comment
    assert len(engine_calls) == before_profile

    # A reviewed complete preview freezes before private create; retries reconcile.
    from chess_coach import study_anonymous, study_session
    from chess_coach.study_remote import StudyError
    from tests.test_private_study import Provider

    provider = Provider()
    monkeypatch.setenv("CHESS_DB", str(path))
    monkeypatch.setenv("LICHESS_STUDY_TOKEN", "fixture-token")
    monkeypatch.setattr(study_anonymous, "request", provider.anonymous)

    class SyntheticStudyClient:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            pass

        def request(self, method, url, **kwargs):
            return provider.request(method, url, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(study_session.httpx, "Client", SyntheticStudyClient)
        from chess_coach import opening_study_request, opening_study_view, opening_study_worker
        from chess_coach.pipeline_lock import pipeline_lock

        for module in (opening_study_request, opening_study_view, opening_study_worker):
            patch.setattr(module, "SLOT", "revision-test-slot.json")
        revision_slot = planning_dir / "revision-test-slot.json"
        revision_path = course_url + "/study"
        with client.session_transaction(base_url="https://coach.invalid") as session:
            revision_csrf = session["csrf"]
        revision_form = {"csrf": revision_csrf, "version": course_version}
        assert (
            threaded_post(client, revision_path, {**revision_form, "csrf": "wrong"}).status_code
            == 403
        )
        assert (
            threaded_post(
                client, revision_path, {**revision_form, "version": partial_version}
            ).status_code
            == 409
        )
        assert threaded_post(client, revision_path, revision_form).status_code == 302
        assert json.loads(revision_slot.read_text())["state"] == "queued"
        queued_revision = revision_slot.read_bytes()
        assert threaded_post(client, revision_path, revision_form).status_code == 302
        assert revision_slot.read_bytes() == queued_revision and provider.created == 0
        pending_revision = client.get(course_url, base_url="https://coach.invalid", headers=headers)
        assert b"Publication is queued" in pending_revision.data
        from chess_coach import opening_revision_course

        real_continuation = opening_revision_course.continuation

        def changed_during_preview(*args, **kwargs):
            result = real_continuation(*args, **kwargs)
            with sqlite3.connect(path) as other:
                other.execute("UPDATE games SET event=event WHERE id=1")
            return result

        with monkeypatch.context() as concurrent:
            concurrent.setattr(opening_revision_course, "continuation", changed_during_preview)
            opening_study_worker.run(db, "learner", tmp_path)
        assert json.loads(revision_slot.read_text())["state"] == "incomplete"
        assert provider.created == 0
        with pipeline_lock(path, sync=True):
            opening_study_worker.run(db, "learner", tmp_path)
        assert json.loads(revision_slot.read_text())["state"] == "incomplete"
        assert provider.created == 0
        incomplete_page = client.get(course_url, base_url="https://coach.invalid", headers=headers)
        assert b"Publication is incomplete" in incomplete_page.data
        with monkeypatch.context() as stale:
            item = json.loads(revision_slot.read_text())
            stale.setattr(opening_study_view, "read", lambda _path: {**item, "state": "stale"})
            page = client.get(course_url, base_url="https://coach.invalid", headers=headers)
            assert b"The requested preview changed" in page.data
        with pytest.raises(ValueError, match="version"):
            opening_study_session.publish_locked(tmp_path, 1, first_move, "g1f3", partial_version)
        assert provider.created == 0
        import os

        from chess_coach.opening_profile_index import INDEX_NAME

        original_freeze = opening_study_session.freeze

        def change_after_freeze(*args):
            guard = original_freeze(*args)
            index = planning_dir / INDEX_NAME
            info = index.stat()
            os.utime(index, ns=(info.st_atime_ns, info.st_mtime_ns + 1))
            return guard

        with monkeypatch.context() as changed:
            changed.setattr(opening_study_session, "freeze", change_after_freeze)
            with pytest.raises(ValueError, match="source changed"):
                opening_study_session.publish_locked(
                    tmp_path, 1, first_move, "g1f3", course_version
                )
        assert provider.created == 0
        frozen = planning_dir / f"opening-study-{course_version}-course.json"

        def change_config(*args):
            guard = original_freeze(*args)
            config_file = tmp_path / ".runtime" / "config.env"
            config_file.write_text("synthetic setting")
            config_file.chmod(0o600)
            return guard

        with monkeypatch.context() as changed:
            changed.setattr(opening_study_session, "freeze", change_config)
            with pytest.raises(ValueError, match="source changed"):
                opening_study_session.publish_locked(
                    tmp_path, 1, first_move, "g1f3", course_version
                )
        assert provider.created == 0

        def change_frozen(*args):
            guard = original_freeze(*args)
            info = frozen.stat()
            os.utime(frozen, ns=(info.st_atime_ns, info.st_mtime_ns + 1))
            return guard

        with monkeypatch.context() as changed:
            changed.setattr(opening_study_session, "freeze", change_frozen)
            with pytest.raises(ValueError, match="frozen opening course changed"):
                opening_study_session.publish_locked(
                    tmp_path, 1, first_move, "g1f3", course_version
                )
        assert provider.created == 0
        with monkeypatch.context() as cooldown:
            cooldown.setattr(study_session, "active_deadline", lambda *_args: "later")
            with pytest.raises(StudyError, match="retry delay"):
                opening_study_session.publish_locked(
                    tmp_path, 1, first_move, "g1f3", course_version
                )
        assert provider.created == 0
        opening_study_worker.run(db, "learner", tmp_path)
        assert json.loads(revision_slot.read_text())["state"] == "incomplete"
        intent = planning_dir / f"opening-study-{course_version}-intent.json"
        assert frozen.is_file() and frozen.stat().st_mode & 0o777 == 0o400
        assert intent.is_file() and provider.created == 1

        # A changed source cannot admit the old preview, but its uncertain create
        # can still be resolved without publishing any stale chapters.
        from chess_coach.opening_study_reconcile import reconcile_locked
        from chess_coach.tactical_study_intents import require_clear

        db.connection.execute(
            "UPDATE positions SET fen=? WHERE id=?", (original_fen + " ", first_move)
        )
        db.connection.commit()
        with pytest.raises(ValueError):
            opening_study_session.publish_locked(tmp_path, 1, first_move, "g1f3", course_version)
        other = planning_dir / ("tactical-study-" + "a" * 64 + "-intent.json")
        with pytest.raises(StudyError, match="unresolved"):
            require_clear(planning_dir, other)
        pending = intent.read_bytes()
        original_request = provider.request

        def read_only_request(method, url, **kwargs):
            assert method == "GET" or (method == "POST" and url.endswith("/api/token/test"))
            return original_request(method, url, **kwargs)

        patch.setattr(provider, "request", read_only_request)
        provider.scopes = "study:read"
        with pytest.raises(StudyError, match="scopes"):
            reconcile_locked(tmp_path, course_version)
        assert intent.read_bytes() == pending
        provider.scopes = "study:read,study:write"
        with monkeypatch.context() as cooldown:
            cooldown.setattr(study_session, "active_deadline", lambda *_args: "later")
            with pytest.raises(StudyError, match="retry delay"):
                reconcile_locked(tmp_path, course_version)
        for count in (0, 2):
            provider.inventory_count = count
            with pytest.raises(StudyError, match="unresolved"):
                reconcile_locked(tmp_path, course_version)
            assert intent.read_bytes() == pending
        provider.inventory_count = 1
        provider.private = False
        with pytest.raises(StudyError, match="privacy"):
            reconcile_locked(tmp_path, course_version)
        assert intent.read_bytes() == pending
        provider.private = True
        import sys

        from chess_coach import ops_opening_study_publish

        with monkeypatch.context() as cli:
            cli.setattr(
                sys,
                "argv",
                [
                    "publish",
                    "--project-root",
                    str(tmp_path),
                    "--preview-version",
                    course_version,
                    "--reconcile-only",
                ],
            )
            ops_opening_study_publish.main()
        assert json.loads(intent.read_text())["study"] == "abcd1234"
        assert provider.created == 1 and not provider.uploaded
        assert frozen.is_file() and require_clear(planning_dir, other)
        patch.setattr(provider, "request", original_request)
        db.connection.execute("UPDATE positions SET fen=? WHERE id=?", (original_fen, first_move))
        db.connection.commit()
        with pytest.raises(StudyError, match="unknown"):
            opening_study_session.publish_locked(tmp_path, 1, first_move, "g1f3", course_version)
        assert len(provider.uploaded) == 1
        result = opening_study_session.publish_locked(
            tmp_path, 1, first_move, "g1f3", course_version
        )
        assert result and provider.created == 1 and len(provider.uploaded) == 3
        assert all(
            item["mode"] == "conceal" and item["orientation"] == "white"
            for item in provider.uploaded
        )
        assert all("White" in item["name"] for item in provider.uploaded)
        assert provider.uploaded[0]["pgn"] == str(explanation_chapter)
        assert provider.uploaded[1]["pgn"] == str(owned_chapter)
        assert provider.uploaded[2]["pgn"] == str(public_chapter)
        receipt = json.loads(intent.read_text())
        assert all(
            receipt[flag]
            for flag in ("complete", "privacy_verified", "anonymous_verified", "ordered_verified")
        )
        assert receipt["chapters"] == ["done", "done", "done"] and len(receipt["chapter_ids"]) == 3
        assert receipt["empty_chapter"] == provider.empty_id
        assert len(engine_calls) == before_profile
        opening_study_worker.run(db, "learner", tmp_path)
        assert json.loads(revision_slot.read_text())["state"] == "complete"
        verified_revision = client.get(
            course_url, base_url="https://coach.invalid", headers=headers
        )
        assert b"Open verified private Study" in verified_revision.data
        assert threaded_post(client, revision_path, revision_form).status_code == 302
        assert provider.created == 1

        # Strict readback must retain both branches and the public attribution.
        original_owned = provider.uploaded[1]["pgn"]
        altered = chess.pgn.read_game(io.StringIO(original_owned))
        altered.variations.pop()
        provider.uploaded[1]["pgn"] = str(altered)
        with pytest.raises(StudyError, match="different content"):
            opening_study_session.publish_locked(tmp_path, 1, first_move, "g1f3", course_version)
        provider.uploaded[1]["pgn"] = original_owned
        original_public = provider.uploaded[2]["pgn"]
        altered = chess.pgn.read_game(io.StringIO(original_public))
        altered.comment = "Attribution removed."
        provider.uploaded[2]["pgn"] = str(altered)
        with pytest.raises(StudyError, match="different content"):
            opening_study_session.publish_locked(tmp_path, 1, first_move, "g1f3", course_version)
        provider.uploaded[2]["pgn"] = original_public
        unrelated = {**provider.uploaded[2], "name": "Unrelated chapter"}
        provider.uploaded.append(unrelated)
        with pytest.raises(StudyError):
            opening_study_session.publish_locked(tmp_path, 1, first_move, "g1f3", course_version)
        assert provider.uploaded[-1] == unrelated and provider.empty_id == receipt["empty_chapter"]
        assert provider.created == 1 and len(provider.uploaded) == 4
        provider.uploaded.pop()

    matching = reference_matches(tmp_path, "learner", branch_first["catalog"]["parent"])
    assert len(matching["items"]) == 2
    assert any(item["context"]["Date"] == "2026.01.02" for item in matching["items"])
    assert {item["san"] for item in matching["items"]} == {"c4", "g3"}
    ref_response = client.get(
        route + "/references", base_url="https://coach.invalid", headers=headers
    )
    assert ref_response.status_code == 200 and b"bounded convenience sample" in ref_response.data
    assert b"Public A" in ref_response.data and b"CC BY-SA 4.0" in ref_response.data
    assert b"https://lichess.org/broadcast/example/series/abcdefgh/ABCDEFGH" in ref_response.data
    assert client.get(route + "/references", base_url="https://coach.invalid").status_code == 403

    # The lazy branch uses pre-move identity and independently replayed games.
    import chess_coach.opening_explore_verify as explore_verify
    from chess_coach.opening_explore import explore

    before_explore = len(engine_calls)
    branch_url = "/repertoire/explore"
    assert client.get(branch_url, base_url="https://coach.invalid").status_code == 403
    branch_page = client.get(branch_url, base_url="https://coach.invalid", headers=headers)
    assert branch_page.status_code == 200
    assert b"2 distinct game identities verified" in branch_page.data
    assert b"Played c4" in branch_page.data and b"Played g3" in branch_page.data
    assert b"legal catalog alternative" in branch_page.data
    assert b"Public A" in branch_page.data and b"Public C" in branch_page.data
    # The score belongs to another decision even though it is from this game.
    assert b"120 cp" not in branch_page.data and len(engine_calls) == before_explore

    # Store two independently bound synthetic worker results for the actual
    # exemplar. The first is outside the threshold; the later one qualifies.
    from chess_coach.opening_queue_location import location as queue_location

    directory, database_key = queue_location(db, tmp_path, "learner")
    real_choices = branch_second["catalog"]["items"]
    assert len(real_choices) >= 2
    for index, candidate in enumerate(real_choices[:2]):
        _budget, binding, measured_config, owned = queue_binding.snapshot(
            db, database_key, "learner", 2, after_second, candidate["uci"]
        )
        item = queue_binding.request(database_key, binding, measured_config)
        board = owned["board"]
        roots = [chess.Move.from_uci(binding["played"]), chess.Move.from_uci(candidate["uci"])]
        raw = Engine().analyse(board, None, multipv=2, root_moves=roots)
        raw[1]["score"] = chess.engine.PovScore(
            chess.engine.Cp(-51 if index == 0 else 20), board.turn
        )
        measured_lines, problem = opening_grade.grade(
            board, owned["position"], [move.uci() for move in roots], raw, None
        )
        assert problem is None and measured_lines
        payload = {
            **artifact,
            "source": binding,
            "configuration": measured_config,
            "result": {**result_body, "lines": measured_lines},
        }
        envelope = {"measurement": payload, "sha256": digest(canonical(payload))}
        path_for_result = queue_artifact.path(directory, item)
        path_for_result.write_text(json.dumps(envelope))
        path_for_result.chmod(0o600)

    before_explore = len(engine_calls)
    actual_scored = client.get(branch_url, base_url="https://coach.invalid", headers=headers)
    assert actual_scored.status_code == 200
    assert b"more than 50 cp below the played move" in actual_scored.data
    assert f"/experiment/{real_choices[0]['uci']}".encode() not in actual_scored.data
    assert f"/experiment/{real_choices[1]['uci']}".encode() in actual_scored.data
    assert f"alternative={real_choices[1]['uci']}".encode() in actual_scored.data
    assert (
        client.get(
            f"/repertoire/games/2/openings/{after_second}/experiment/{real_choices[1]['uci']}",
            base_url="https://coach.invalid",
            headers=headers,
        ).status_code
        == 200
    )
    assert len(engine_calls) == before_explore

    import chess_coach.opening_explore_enrich as explore_enrich

    score_calls, offered = [], []

    def line_for(board, root, value):
        replay = board.copy()
        moves = [replay.parse_uci(root)]
        replay.push(moves[0])
        for _ in range(2):
            move = next(iter(replay.legal_moves))
            moves.append(move)
            replay.push(move)
        return {
            "root_move": root,
            "pv": " ".join(move.uci() for move in moves),
            "score_value": value,
            "depth": 12,
        }

    def exact_score(_db, _root, _learner, decision, *, deadline=None):
        assert deadline is not None
        score_calls.append((decision["game_id"], decision["position_id"]))
        choices = decision["catalog"]["items"]
        assert len(choices) >= 2
        offered[:] = choices
        board = chess.Board(decision["fen"])
        played = line_for(board, decision["played_uci"], 0)
        return {
            choice["uci"]: {
                "status": "complete",
                "lines": [played, line_for(board, choice["uci"], -51 if index == 0 else 20)],
            }
            for index, choice in enumerate(choices)
        }

    with monkeypatch.context() as patch:
        patch.setattr(explore_enrich, "statuses", exact_score)
        scored = client.get(branch_url, base_url="https://coach.invalid", headers=headers)
        assert b"played 0 cp; alternative -51 cp" in scored.data
        assert b"more than 50 cp below the played move" in scored.data
        assert f"/experiment/{offered[0]['uci']}".encode() not in scored.data
        assert f"/experiment/{offered[1]['uci']}".encode() in scored.data
        assert f"alternative={offered[1]['uci']}".encode() in scored.data
        assert score_calls == [(2, after_second)]

    def short_score(*args, **kwargs):
        states = exact_score(*args, **kwargs)
        first = states[offered[0]["uci"]]
        first["lines"][1]["score_value"] = 0
        first["lines"][1]["pv"] = " ".join(first["lines"][1]["pv"].split()[:2])
        return states

    with monkeypatch.context() as patch:
        patch.setattr(explore_enrich, "statuses", short_score)
        short = client.get(branch_url, base_url="https://coach.invalid", headers=headers)
    assert b"fewer than three plies" in short.data
    assert f"/experiment/{offered[0]['uci']}".encode() not in short.data
    assert f"/experiment/{offered[1]['uci']}".encode() in short.data
    assert len(engine_calls) == before_explore

    def queued_and_stale(_db, _root, _learner, decision, *, deadline=None):
        choices = decision["catalog"]["items"]
        return {choices[0]["uci"]: {"status": "queued"}, choices[1]["uci"]: {"status": "stale"}}

    with monkeypatch.context() as patch:
        patch.setattr(explore_enrich, "statuses", queued_and_stale)
        waiting = client.get(branch_url, base_url="https://coach.invalid", headers=headers)
    assert b"Comparison queued" in waiting.data and b"Comparison is stale" in waiting.data
    with monkeypatch.context() as patch:
        from chess_coach.tactical_course_budget import PreviewUnavailable

        patch.setattr(
            explore_enrich,
            "statuses",
            lambda *_args, **_kwargs: (_ for _ in ()).throw(PreviewUnavailable("deadline")),
        )
        deferred_page = client.get(branch_url, base_url="https://coach.invalid", headers=headers)
    assert (
        deferred_page.status_code == 200 and b"Comparison status is unknown" in deferred_page.data
    )
    assert b"Some nominations or checks were not completed" in deferred_page.data
    assert len(engine_calls) == before_explore
    assert f"/repertoire/games/1/openings/{after_first}".encode() in branch_page.data
    assert f"/repertoire/games/2/openings/{after_second}".encode() in branch_page.data

    actual_identities = explore_verify.decisions_for_game

    def duplicate_game(*args):
        identities = actual_identities(*args)
        assert identities is not None
        for item in identities.values():
            item["game_key"] = "same-game"
        return identities

    with monkeypatch.context() as patch:
        patch.setattr(explore_verify, "decisions_for_game", duplicate_game)
        duplicate = explore(db, "learner")
        assert duplicate["branch"] is None and duplicate["duplicates"] >= 1
    with monkeypatch.context() as patch:
        patch.setattr(
            explore_verify,
            "classification",
            lambda *args: (_ for _ in ()).throw(ValueError("stale")),
        )
        stale_branch = explore(db, "learner")
        assert stale_branch["branch"] is None and stale_branch["unavailable"] >= 1

    from chess_coach.opening_explore_nomination import _game as nominate_game
    from chess_coach.tactical_course_budget import PreviewUnavailable

    with monkeypatch.context() as patch:
        patch.setattr(
            explore_verify,
            "classification",
            lambda *args: (_ for _ in ()).throw(PreviewUnavailable("deferred")),
        )
        deferred = explore(db, "learner")
        assert deferred["branch"] is None and deferred["deferred"] >= 1 and deferred["partial"]

    # Different castling rights are distinct metadata positions.
    black_to_move = chess.Board()
    black_to_move.push_uci("e2e4")
    no_rights = black_to_move.copy()
    no_rights.castling_rights = 0
    next_position = {"id": 2, "ply": 4, "fen": black_to_move.fen()}
    first = {"id": 1, "ply": 3, "fen": black_to_move.fen()}
    other = {**first, "fen": no_rights.fen()}
    sample_game = {"id": 1, "projected_start": "2026-01-01"}
    assert (
        nominate_game(sample_game, "black", [first, next_position])[0][0]
        != nominate_game(sample_game, "black", [other, next_position])[0][0]
    )
    assert not nominate_game(sample_game, "white", [first, next_position])

    # Two real import records of the same synthetic game do not form a branch.
    duplicate_db = Database(tmp_path / "duplicate-fixture.sqlite")
    duplicate_db.initialize()
    duplicate_text = game("Learner", "Opponent", "1. d4 d5 2. Nf3 Nf6 3. c4", second=3)
    ingest_pgn(duplicate_db, duplicate_text, source="fixture-a")
    ingest_pgn(duplicate_db, duplicate_text, source="fixture-b")
    import_openings(duplicate_db, source, version="test", source_url="cc0://test")
    for game_id in (1, 2):
        run_opening(duplicate_db, game_id, game_input(duplicate_db, game_id), config)
    only_duplicate = explore(duplicate_db, "learner")
    assert only_duplicate["branch"] is None and only_duplicate["duplicates"] >= 1
    ingest_pgn(
        duplicate_db,
        game("Learner", "Opponent", "1. Nf3 Nf6 2. d4 d5 3. g3", "0-1", second=3),
        source="fixture-c",
    )
    run_opening(duplicate_db, 3, game_input(duplicate_db, 3), config)
    independent = explore(duplicate_db, "learner")
    assert len(independent["branch"]["games"]) == 2 and independent["duplicates"] >= 1

    # Oversized PGN text is excluded before reprojection or Python loading.
    oversized = duplicate_text.replace("1. d4", "{" + "\x00" + "x" * 1_000_001 + "} 1. d4")
    ingest_pgn(duplicate_db, oversized, source="fixture-oversized")
    from chess_coach.opening_explore_recent import recent as bounded_recent

    bounded_games, bounded_coverage = bounded_recent(duplicate_db, "learner")
    assert (
        duplicate_db.connection.execute(
            "SELECT instr(CAST(pgn AS BLOB),X'00') FROM games WHERE source='fixture-oversized'"
        ).fetchone()[0]
        > 0
    )
    assert len(bounded_games) == 3 and bounded_coverage["oversized_pgn"] == 1
    assert all(set(game) == {"id", "projected_start"} for game, _ in bounded_games)
    assert bounded_coverage["candidate_recheck_failed"] >= 1

    # A repeated position after the last named match is not nominated.
    short_source = tmp_path / "short-opening.tsv"
    short_source.write_text("eco\tname\tmoves\nD00\tEarlier\td4 d5 Nf3 Nf6\n")
    boundary_db = Database(tmp_path / "boundary-fixture.sqlite")
    boundary_db.initialize()
    ingest_pgn(boundary_db, duplicate_text, source="fixture-a")
    ingest_pgn(boundary_db, duplicate_text, source="fixture-b")
    ingest_pgn(
        boundary_db,
        game("Learner", "Opponent", "1. Nf3 Nf6 2. d4 d5 3. g3", "0-1", second=3),
        source="fixture-c",
    )
    import_openings(boundary_db, short_source, version="test", source_url="cc0://test")
    for game_id in (1, 2, 3):
        run_opening(boundary_db, game_id, game_input(boundary_db, game_id), config)
    short_graph = opening_graph(boundary_db, 1)
    with monkeypatch.context() as patch:
        patch.setattr(
            "chess_coach.opening_decision_budget.GRAPH_SHA256", digest(canonical(short_graph))
        )
        after_boundary = explore(boundary_db, "learner")
        assert after_boundary["branch"] is None and after_boundary["nominations"] == 0

        # Oversized stored FENs are SQL-truncated before any chess parser sees them.
        boundary_db.connection.execute(
            "UPDATE positions SET fen=fen || ? WHERE game_id=3 AND ply=3",
            ("\x00" + "x" * 1_000_001,),
        )
        boundary_db.connection.commit()
        import chess_coach.opening_explore_nomination as nomination
        from chess_coach.opening_queue_budget import BrowserBudget

        original_game = nomination._game
        inspected = []
        omitted = []

        def bounded_positions(game, color, positions):
            inspected.extend(len(row["fen"] or "") for row in positions)
            omitted.extend(row["fen"] is None for row in positions)
            return original_game(game, color, positions)

        patch.setattr(nomination, "_game", bounded_positions)
        rows, coverage_after = bounded_recent(boundary_db, "learner")
        assert rows, coverage_after
        nomination.candidates(boundary_db, rows, BrowserBudget(boundary_db))
        assert inspected and max(inspected) <= 200 and any(omitted)
        assert (
            boundary_db.connection.execute(
                "SELECT instr(CAST(fen AS BLOB),X'00') FROM positions WHERE game_id=3 AND ply=3"
            ).fetchone()[0]
            > 0
        )
        patch.setattr(explore_verify, "classification", lambda *_: pytest.fail("unbounded replay"))
        with pytest.raises(ValueError, match="input limits"):
            explore_verify.verify(
                boundary_db,
                "learner",
                ("white", "unused"),
                {"game_id": 3, "position_id": 1, "played_at": "unused"},
                BrowserBudget(boundary_db),
                {},
            )
    boundary_db.close()
    duplicate_db.close()

    def sample_comparison(_db, _learner, _context, _board, items):
        items[0]["analysis"] = {"played": 5, "alternative": 10, "depth": 8, "line": ["Nf3"]}
        return {
            "status": "available",
            "engine": "Fixture",
            "engine_version": "1",
            "run_id": 1,
            "limits": {"nodes": 1000},
        }

    with monkeypatch.context() as patch:
        patch.setattr("chess_coach.opening_decision.comparison", sample_comparison)
        compared = client.get(route, base_url="https://coach.invalid", headers=headers)
        assert compared.status_code == 200 and b"Played 5 cp; alternative 10 cp" in compared.data
        assert b"Recorded continuation: Nf3" in compared.data
    assert (
        client.get(
            f"/repertoire/games/4/openings/{first_move}",
            base_url="https://coach.invalid",
            headers=headers,
        ).status_code
        == 404
    )
    # Two additional independently replayed games share a later position.
    # The normal first repeated branch stays visible while the latest slot
    # nominates the exact later occurrence and its qualified alternative.
    for text in (
        game("Learner", "Opponent A", "1. d4 d5 2. Nf3 Nf6 3. c4 e6 4. Nc3", second=2),
        game("Learner", "Opponent B", "1. Nf3 Nf6 2. d4 d5 3. c4 e6 4. e3", second=1),
    ):
        ingest_pgn(db, text)
        added = db.connection.execute("SELECT MAX(id) FROM games").fetchone()[0]
        assert run_opening(db, added, game_input(db, added), config)["status"] == "complete"
    latest_game = added
    latest_position = db.connection.execute(
        "SELECT id FROM positions WHERE game_id=? AND ply=7", (latest_game,)
    ).fetchone()[0]
    later = inspect_opening(db, latest_game, latest_position, "learner")
    choice = later["catalog"]["items"][0]
    _budget, binding, measured_config, owned = queue_binding.snapshot(
        db, database_key, "learner", latest_game, latest_position, choice["uci"]
    )
    item = queue_binding.request(database_key, binding, measured_config)
    roots = [chess.Move.from_uci(binding["played"]), chess.Move.from_uci(choice["uci"])]
    raw = Engine().analyse(owned["board"], None, multipv=2, root_moves=roots)
    lines, problem = opening_grade.grade(
        owned["board"], owned["position"], [move.uci() for move in roots], raw, None
    )
    assert problem is None
    payload = {
        **artifact,
        "source": binding,
        "configuration": measured_config,
        "result": {**result_body, "lines": lines},
    }
    result_path = queue_artifact.path(directory, item)
    result_path.write_text(
        json.dumps({"measurement": payload, "sha256": digest(canonical(payload))})
    )
    result_path.chmod(0o600)
    slot_path = directory / "opening-comparison-slot.json"
    slot_path.write_text(json.dumps(item))
    slot_path.chmod(0o600)
    before_explore = len(engine_calls)
    latest_page = client.get(branch_url, base_url="https://coach.invalid", headers=headers)
    assert latest_page.status_code == 200
    assert b"Another verified repeated branch with a ready experiment" in latest_page.data
    assert b"White to move: verified repeated position" in latest_page.data
    exact = f"/repertoire/games/{latest_game}/openings/{latest_position}"
    assert exact.encode() in latest_page.data
    assert f"{exact}/experiment/{choice['uci']}".encode() in latest_page.data
    assert f"{exact}/experiment/{choice['uci']}/course".encode() in latest_page.data
    assert len(engine_calls) == before_explore
    # The normal shortlist stays ranked while an exact slot may nominate
    # one distinct group from the remaining scanned metadata.
    from chess_coach import opening_explore as explore_module
    from chess_coach import opening_explore_enrich as enrich_module

    original_ranked = explore_module.ranked
    slot_before, result_before = slot_path.read_bytes(), result_path.read_bytes()
    changes_before = db.connection.total_changes
    data_version = db.connection.execute("PRAGMA data_version").fetchone()[0]

    # A deliberately mismatched metadata group fails three source checks;
    # the ordinary group then uses three more before the slot ranks ninth.
    original_more = enrich_module.more
    counts = []

    def ninth_rank(groups):
        ranked = original_ranked(groups)
        first = ranked[0]
        selected = next(
            pair
            for pair in ranked[1:]
            if any(
                item["game_id"] == latest_game and item["position_id"] == latest_position
                for item in pair[1]
            )
        )
        mismatched = ((first[0][0], first[0][1] + " invalid"), first[1])
        return [mismatched, first, *([(None, [])] * 6), selected]

    def inspect_more(db, learner, nominations, slot, budget, cache, report, groups, limit):
        assert report["branch"]["alternatives"]
        counts.append((report["groups_checked"], report["occurrences_checked"]))
        original_more(db, learner, nominations, slot, budget, cache, report, groups, limit)
        counts.append((report["groups_checked"], report["occurrences_checked"]))

    with monkeypatch.context() as patch:
        patch.setattr(explore_module, "ranked", ninth_rank)
        patch.setattr(enrich_module, "more", inspect_more)
        ninth = client.get(branch_url, base_url="https://coach.invalid", headers=headers)
    assert counts == [(2, 6), (3, 8)]
    assert b"Another verified repeated branch with a ready experiment" in ninth.data
    assert b"White to move: verified repeated position" in ninth.data
    assert f"{exact}/experiment/{choice['uci']}/course".encode() in ninth.data
    assert b"checked 8 occurrences across 3 groups" in ninth.data

    # A slot for a group already checked cannot create a duplicate branch.
    checked = {}

    def record_rank(groups):
        ranked = original_ranked(groups)
        checked.update(ranked[0][1][0])
        return ranked

    def checked_slot(*_args):
        return {
            **item,
            "source": {
                **item["source"],
                **{"game_id": checked["game_id"], "position_id": checked["position_id"]},
            },
        }

    with monkeypatch.context() as patch:
        patch.setattr(explore_module, "ranked", record_rank)
        patch.setattr(enrich_module, "hint", checked_slot)
        same_group = client.get(branch_url, base_url="https://coach.invalid", headers=headers)
    assert b"Another verified repeated branch with a ready experiment" not in same_group.data
    assert b"White to move: verified repeated position" in same_group.data

    later_course_url = f"{exact}/experiment/{choice['uci']}/course"
    assert client.get(later_course_url, base_url="https://coach.invalid").status_code == 403
    later_course = client.get(later_course_url, base_url="https://coach.invalid", headers=headers)
    assert later_course.status_code == 200
    assert b"Your worked comparison" in later_course.data
    assert len(engine_calls) == before_explore

    def exhaust_after_normal(db, learner, nominations, slot, budget, cache, report, groups, limit):
        assert report["branch"]["alternatives"]
        budget.expires = 0
        original_more(db, learner, nominations, slot, budget, cache, report, groups, limit)

    with monkeypatch.context() as patch:
        patch.setattr(enrich_module, "more", exhaust_after_normal)
        exhausted = client.get(branch_url, base_url="https://coach.invalid", headers=headers)
    assert b"White to move: verified repeated position" in exhausted.data
    assert b"Another verified repeated branch with a ready experiment" not in exhausted.data
    assert slot_path.read_bytes() == slot_before and result_path.read_bytes() == result_before
    assert db.connection.total_changes == changes_before and len(engine_calls) == before_explore
    assert db.connection.execute("PRAGMA data_version").fetchone()[0] > data_version
    with monkeypatch.context() as patch:
        patch.setattr(
            queue_binding, "_config", lambda *args: ("engine", {"engine_path": "changed"})
        )
        stale_latest = client.get(branch_url, base_url="https://coach.invalid", headers=headers)
    assert b"Another verified repeated branch with a ready experiment" not in stale_latest.data
    assert b"White to move: verified repeated position" in stale_latest.data

    def measured_config(_db, _game, _engine, board=None, policy=V1):
        return real_measure_config(_db, _game, str(fake_engine), board, policy)

    with monkeypatch.context() as patch:
        patch.setattr(queue_binding, "_config", measured_config)
        patch.setattr(opening_measure, "_config", measured_config)
        patch.setattr(opening_search, "retained_search", all_roots)
        patch.setattr(
            opening_engine,
            "start_engine",
            lambda *args, **kwargs: (
                Engine(),
                SimpleNamespace(
                    id={}, options={"MultiPV": SimpleNamespace(type="spin", min=1, max=256)}
                ),
            ),
        )
        with client.session_transaction(base_url="https://coach.invalid") as browser_session:
            current_csrf = browser_session["csrf"]
        current_form = {"csrf": current_csrf, "alternative": "g1f3"}

        # A genuinely queued v1 slot stays runnable and cannot be overwritten
        # by the new request; its finished result remains available by identity.
        from chess_coach.opening_measure_source import selection as measurement_source
        from chess_coach.opening_queue_location import location as comparison_location
        from chess_coach.opening_queue_write import write as write_slot

        _, database_id = comparison_location(db, tmp_path, "learner")
        old_source, old_owned = measurement_source(db, 1, first_move, "learner", "g1f3")
        _, old_config = measured_config(db, 1, "engine", old_owned["board"], V1)
        old_slot = queue_binding.request(database_id, old_source, old_config)
        write_slot(planning_dir / "opening-comparison-slot.json", old_slot)
        assert (
            client.post(
                compare_route,
                data=current_form,
                base_url="https://coach.invalid",
                headers=post_headers,
            ).status_code
            == 409
        )
        queue_worker.run(db, config, tmp_path)
        assert (
            queue_artifact.load(planning_dir, old_slot)["version"]
            == "opening-catalog-measurement-v1"
        )
        historical = client.get(route, base_url="https://coach.invalid", headers=headers)
        assert b"earlier two-root comparison" in historical.data

        assert (
            client.post(
                compare_route,
                data=current_form,
                base_url="https://coach.invalid",
                headers=post_headers,
            ).status_code
            == 302
        )
        queue_worker.run(db, config, tmp_path)
        current_slot = json.loads((planning_dir / "opening-comparison-slot.json").read_text())
        reference_artifact = queue_artifact.load(planning_dir, current_slot)
        assert current_slot["configuration"]["multipv"] == 20
        assert (
            current_slot["configuration"]["engine_sha256"]
            == hashlib.sha256(fake_engine.read_bytes()).hexdigest()
        )
        from chess_coach.deep_execution_config import DeepOptions
        from chess_coach.deep_execution_limits import validate_options

        with pytest.raises(ValueError, match="integer limit"):
            validate_options(DeepOptions(multipv=20))
        reference_result = reference_artifact["result"]
        assert reference_artifact["version"] == "opening-catalog-measurement-v2"
        assert qualified(reference_result, current_slot["source"], chess.Board(), reference=True)
        bad_rank = copy.deepcopy(reference_result)
        bad_rank["lines"][0]["rank"] = 2
        assert not qualified(bad_rank, current_slot["source"], chess.Board(), reference=True)
        current_decision = inspect_opening(db, 1, first_move, "learner")
        local_choice = next(
            item for item in current_decision["catalog"]["items"] if item["uci"] == "g1f3"
        )
        assert experiment_qualified(current_decision, local_choice, reference_result)
        page = client.get(route, base_url="https://coach.invalid", headers=headers)
        assert b"best measured legal root" in page.data and b"50 cp below it" in page.data
        assert b"Rehearse this opening experiment" in page.data

        # Exercise the operator CLI's actual private artifact path too.
        scores["reference"] = 151
        reference_output = tmp_path / "opening-reference-v2.json"
        patch.setattr(opening_cli, "paths", lambda *_args: (path, reference_output))
        opening_cli.prepare(tmp_path, 1, first_move, "g1f3", reference_output, "engine")
        withheld = json.loads(reference_output.read_text())["measurement"]["result"]
        assert experiment_qualified(current_decision, local_choice, withheld) is None
        # Exercise the real CLI entry point and its readable withheld reason.
        import sys

        cli_output = tmp_path / "opening-reference-cli.json"
        messages = []
        with monkeypatch.context() as cli_patch:
            cli_patch.setattr(opening_cli, "paths", lambda *_args: (path, cli_output))
            cli_patch.setattr(
                sys,
                "argv",
                [
                    "ops_opening_measure",
                    "--project-root",
                    str(tmp_path),
                    "--game-id",
                    "1",
                    "--position-id",
                    str(first_move),
                    "--alternative",
                    "g1f3",
                    "--output",
                    str(cli_output),
                    "--engine",
                    "engine",
                ],
            )
            cli_patch.setattr(
                "builtins.print", lambda *values: messages.append(" ".join(map(str, values)))
            )
            opening_cli.main()
        assert any("51 cp" in message for message in messages)
        assert any("withheld: more than 50 cp below" in message for message in messages)
        patch.setattr(
            "chess_coach.web_repertoire.statuses", lambda *_args, **_kwargs: {"g1f3": withheld}
        )
        page = client.get(route, base_url="https://coach.invalid", headers=headers)
        assert b"more than 50 cp below the best measured root" in page.data

        # A discarded deeper partial update still contributes to actual work.
        scores.update(reference=150, extra_work=True, nodes=200001)
        over_nodes = tmp_path / "opening-reference-over-nodes.json"
        patch.setattr(opening_cli, "paths", lambda *_args: (path, over_nodes))
        opening_cli.prepare(tmp_path, 1, first_move, "g1f3", over_nodes, "engine")
        assert (
            json.loads(over_nodes.read_text())["measurement"]["result"]["reason"]
            == "node_limit_unverified"
        )
        scores.update(nodes=100000, time=1.501)
        over_time = tmp_path / "opening-reference-over-time.json"
        patch.setattr(opening_cli, "paths", lambda *_args: (path, over_time))
        opening_cli.prepare(tmp_path, 1, first_move, "g1f3", over_time, "engine")
        assert (
            json.loads(over_time.read_text())["measurement"]["result"]["reason"]
            == "work_limit_unverified"
        )

        # The same exact-root policy keeps the mover's perspective for Black.
        scores.update(extra_work=False, reference=0)
        black_output = tmp_path / "opening-reference-black.json"
        patch.setattr(opening_cli, "paths", lambda *_args: (path, black_output))
        opening_cli.prepare(tmp_path, 3, black_move, "g8f6", black_output, "engine")
        black_artifact = json.loads(black_output.read_text())["measurement"]
        black_result = black_artifact["result"]
        black_board = chess.Board(black_artifact["source"]["decision_fen"])
        assert qualified(black_result, black_artifact["source"], black_board, reference=True)
        assert all(line["score_pov"] == "black" for line in black_result["lines"])
        black_decision = inspect_opening(db, 3, black_move, "learner")
        black_choice = next(
            item for item in black_decision["catalog"]["items"] if item["uci"] == "g8f6"
        )
        assert experiment_qualified(black_decision, black_choice, black_result)

        # Unsupported native MultiPV capability is a disclosed refusal.
        with monkeypatch.context() as limited:
            limited.setattr(
                opening_engine,
                "start_engine",
                lambda *args, **kwargs: (
                    Engine(),
                    SimpleNamespace(
                        id={}, options={"MultiPV": SimpleNamespace(type="spin", min=1, max=2)}
                    ),
                ),
            )
            unavailable = opening_engine.measure(
                "engine",
                {"purpose_policy": V2, "multipv": 20},
                chess.Board(),
                {"id": first_move, "uci": "d2d4"},
                "g1f3",
                time.monotonic() + 10,
            )
        assert unavailable["reason"] == "multipv_unavailable"

        # Oversized v2 results become a bounded, explicit unavailable artifact.
        over_size = tmp_path / "opening-reference-oversized.json"
        patch.setattr(opening_cli, "paths", lambda *_args: (path, over_size))
        with monkeypatch.context() as oversized:
            oversized.setattr(
                opening_measure,
                "measure",
                lambda *_args: {"status": "complete", "payload": "x" * 131072},
            )
            opening_cli.prepare(tmp_path, 1, first_move, "g1f3", over_size, "engine")
        stored = json.loads(over_size.read_text())["measurement"]["result"]
        assert stored == {"status": "insufficient", "reason": "result_exceeds_limit"}
        assert over_size.stat().st_size <= 128 * 1024

    source.write_text("eco\tname\tmoves\nD00\tTest\td4 d5 Nf3 Nf6\nC20\tNew\te4 e5\n")
    import_openings(db, source, version="test", source_url="cc0://test")
    assert repertoire_report(db, "learner")["stale"] == 6
    assert run_opening(db, 5, game_input(db, 5), config)["status"] == "complete"
    assert game_detail(db, "learner", 5)["opening"]["name"] == "New"
    assert (
        db.connection.execute("SELECT COUNT(*) FROM opening_runs WHERE game_id=5").fetchone()[0]
        == 2
    )
    db.close()
    app = create_app(
        db_path=path,
        subject="learner",
        actor="reviewer",
        corpus="test",
        login="login",
        origin="https://coach.invalid",
    )
    client = app.test_client()
    assert client.get("/repertoire", base_url="https://coach.invalid").status_code == 403
    headers = {"Tailscale-User-Login": "login"}
    response = client.get("/repertoire", base_url="https://coach.invalid", headers=headers)
    assert response.status_code == 200
    assert b"New" in response.data and b"/repertoire/games/5" in response.data
    assert b"Structure coverage:" in response.data
    assert response.data.count(b"played 2026-01-01T00:00:01+00:00") >= 2
    assert b"Games with known ownership and no verified start time: at least 2" in response.data
    assert (
        client.get(
            "/repertoire/games/1", base_url="https://coach.invalid", headers=headers
        ).status_code
        == 200
    )
    assert (
        client.get(
            "/repertoire/games/4", base_url="https://coach.invalid", headers=headers
        ).status_code
        == 404
    )
    # Recompute the checked-in graph pin from the checksum-verified bundled data.
    from pathlib import Path

    from chess_coach import opening_snapshot
    from chess_coach.opening_snapshot import GRAPH_SHA256, import_snapshot

    reference = Database(":memory:")
    reference.initialize()
    snapshot_dir = Path(opening_snapshot.__file__).parent / "data" / "openings"
    files = [snapshot_dir / f"{letter}.tsv" for letter in "abcde"]
    reads = []
    original_open = Path.open

    def open_snapshot(path, mode="r", *args, **kwargs):
        if path in files:
            reads.append(path)
            # The last file changes immediately after its first real read.
            if path == files[-1] and reads.count(path) > 1:
                changed = "eco\tname\tpgn\nE00\tSubstituted\t1. e4\n"
                return io.BytesIO(changed.encode()) if "b" in mode else io.StringIO(changed)
        return original_open(path, mode, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "open", open_snapshot)
        assert import_snapshot(reference) == 3865
        assert reads == files
        statements = []
        reference.connection.set_trace_callback(statements.append)
        try:
            with pytest.raises(ValueError, match=r"opening snapshot checksum mismatch: e\.tsv"):
                import_snapshot(reference)
        finally:
            reference.connection.set_trace_callback(None)
        assert reads == files * 2
        assert not statements
    reference_id = reference.connection.execute("SELECT id FROM opening_datasets").fetchone()[0]
    assert digest(canonical(opening_graph(reference, reference_id))) == GRAPH_SHA256
    reference.close()


def _fixture_retained_search(engine, board, position, limit, roots, _deadline, *, bounds):
    from chess_coach.purpose_iteration import Iterations

    try:
        raw = engine.analyse(board, limit, multipv=2, root_moves=roots)
    except TimeoutError:
        return None, "engine_timeout"
    state = Iterations(board, position, roots, bounds)
    for rank, item in enumerate(raw, 1):
        state.add({**item, "multipv": rank})
    return state, None


def _reference_search(scores, retained):
    import chess.engine

    from chess_coach.opening_measure_reference import ReferenceIterations

    def all_roots(_engine, board, position, _limit, roots, _deadline, *, bounds, reference=False):
        if not reference:
            return retained(_engine, board, position, _limit, roots, _deadline, bounds=bounds)
        assert set(roots) == set(board.legal_moves)
        assert _limit.nodes == 180000 and _limit.time == 1.35
        state = ReferenceIterations(board, position, roots, bounds)
        ordered = sorted(
            roots,
            key=lambda move: (
                move.uci() != "e2e4",
                -scores.get(
                    move.uci(), 100 if move.uci() == "g1f3" else 90 if move.uci() == "d2d4" else 0
                ),
            ),
        )
        for rank, root in enumerate(ordered, 1):
            replay, pv = board.copy(), [root]
            replay.push(root)
            for _ in range(2):
                move = next(iter(replay.legal_moves))
                pv.append(move)
                replay.push(move)
            value = (
                scores["reference"]
                if root.uci() == "e2e4"
                else scores.get(
                    root.uci(), 100 if root.uci() == "g1f3" else 90 if root.uci() == "d2d4" else 0
                )
            )
            state.add(
                {
                    "multipv": rank,
                    "pv": pv,
                    "score": chess.engine.PovScore(chess.engine.Cp(value), board.turn),
                    "depth": 10,
                    "nodes": 100000,
                    "time": 1.0,
                }
            )
        if scores.get("extra_work"):
            state.add(
                {
                    "multipv": 1,
                    "pv": pv,
                    "score": chess.engine.PovScore(chess.engine.Cp(0), board.turn),
                    "depth": 11,
                    "nodes": scores.get("nodes", 100000),
                    "time": scores.get("time", 1.0),
                }
            )
        return state, None

    return all_roots


def _conditional_fit_workflow(
    tmp_path,
    monkeypatch,
    fake_engine,
    all_roots,
    scores,
    *,
    project_root=None,
    database_path=None,
    setup_only=False,
    subject="learner",
    reused_public=False,
):
    """A source-backed first-turn pair supports fit, then becomes excluded and stale."""
    import hashlib
    import io
    import json
    import sys
    import time
    from contextlib import nullcontext, redirect_stdout
    from copy import deepcopy
    from types import SimpleNamespace

    import chess
    import chess.engine
    import chess.pgn

    import chess_coach.opening_measure_engine as opening_engine
    import chess_coach.opening_measure_search as opening_search
    import chess_coach.opening_public_fork_candidate as public_fork_candidate
    import chess_coach.opening_reference_source as reference_source
    from chess_coach import cli, purpose_worker
    from chess_coach.deep_selection_source import learner_key
    from chess_coach.opening_context_choice import token
    from chess_coach.opening_context_inventory import inventory
    from chess_coach.opening_fit_context_index import build as build_context
    from chess_coach.opening_profile_index import build
    from chess_coach.opening_public_comparison_prepare import prepare
    from chess_coach.opening_snapshot import import_snapshot
    from chess_coach.purpose_lines import native
    from chess_coach.purpose_request import create

    root = project_root if project_root is not None else tmp_path / "fit-project"
    planning = root / ".runtime" / "planning"
    data = root / ".runtime" / "data"
    planning.mkdir(parents=True, mode=0o700, exist_ok=project_root is not None)
    data.mkdir(mode=0o700, exist_ok=project_root is not None)
    archive = planning / reference_source.SOURCE_NAME
    if reused_public:
        assert archive.is_file()
    else:
        assert not archive.exists()
        archive.write_bytes(b"anonymous source fixture")
    low = "1. e3 e6 2. Nf3 Nf6 3. Be2 Be7 4. O-O O-O 5. d3 d6 6. b3 b6 7. Bb2 Bb7 8. Nbd2 Nbd7 9. Re1 Re8 10. Bf1 Bf8"
    high = "1. Nf3 d5 2. e4 Nf6 3. d3 e6 4. Be2 Be7 5. O-O O-O 6. Nbd2 Nbd7 7. Re1 Re8 8. b3 b6 9. Bb2 Bb7 10. Bf1 Bf8"
    demand = (
        "1. e3 a6 2. e4 e5 3. Nf3 g5 4. Nxe5 d5 5. Bb5+ Qd7 6. exd5 Qxb5 "
        "7. Nxf7 Kxf7 8. h3 Qxd5 9. b3 Qxb3 10. axb3 Bxh3 11. d3 Nc6"
    )
    other_demand = (
        "1. Nf3 g5 2. e4 e5 3. Nxe5 d5 4. Bb5+ Qd7 5. exd5 Qxb5 "
        "6. Nxf7 Kxf7 7. h3 Qxd5 8. b3 Qxb3 9. axb3 Bxh3 10. d3 Nc6"
    )
    later_demand = (
        "1. e4 d5 2. Nf3 Nc6 3. Bc4 e5 4. Bf1 Nb8 5. Nxe5 g5 "
        "6. Bb5+ Qd7 7. exd5 Qxb5 8. Nxf7 Kxf7 9. h3 Qxd5 "
        "10. b3 Qxb3 11. axb3 Bxh3 12. d3 Nc6"
    )
    later_other = (
        "1. e4 d5 2. b3 Nf6 3. Bb2 e6 4. Nf3 Be7 5. Be2 O-O "
        "6. O-O c5 7. d3 Nc6 8. Nbd2 b6 9. Re1 Bb7 10. Bf1 Rc8"
    )
    source = (
        game("Later demand", "Other later demand", later_demand)
        + "\n"
        + game("Later alternative", "Other later alternative", later_other)
        + "\n"
        + game("Public demand", "Other demand", demand)
        + "\n"
        + game("Public second demand", "Other second demand", other_demand)
        + "\n"
        + "\n".join(
            game(
                f"Fixture {branch}-{i}",
                f"Other {branch}-{i}",
                "1. Nf3 Nf6 2. d4 d5 3. g3" if branch == 1 and i == 4 else moves,
            )
            for branch, moves in enumerate((low, high))
            for i in range(5)
        )
    )
    if not reused_public:
        with monkeypatch.context() as patch:
            patch.setattr(reference_source, "SOURCE_BYTES", len(archive.read_bytes()))
            patch.setattr(
                reference_source, "SOURCE_SHA256", hashlib.sha256(archive.read_bytes()).hexdigest()
            )
            patch.setattr(reference_source, "_decode", lambda file: (source.encode(), False))
            assert build(root, "learner")["accepted"] == 14
            assert build_context(root, "learner")["accepted"] == 14
    path = database_path if database_path is not None else data / "fit.sqlite"
    db = Database(path)
    if database_path is None:
        db.initialize()
    if not reused_public:
        import_snapshot(db)

    def execute(_db, snapshot, _config, _deadline):
        board, position = snapshot["board"], snapshot["position"]
        pvs = ("e4d5 d8d5 b1c3 d5e5", "g1f3 d5e4 f3g5 e4e3")
        raw = [
            {
                "pv": [chess.Move.from_uci(move) for move in line.split()],
                "score": chess.engine.PovScore(chess.engine.Cp(0), board.turn),
                "nodes": 500,
                "depth": 5,
                "time": 0.05,
            }
            for line in pvs
        ]
        lines, invalid = native(position, board, raw)
        assert not invalid
        return (
            "complete",
            "comparable",
            {
                "scout": {"lines": lines},
                "final": {"lines": lines, "roots": ["e4d5", "g1f3"]},
                "engine": {},
                "runtime_engine": {},
            },
        )

    with monkeypatch.context() as patch:
        patch.setattr(purpose_worker, "deep_lock", lambda *_: nullcontext())
        patch.setattr(purpose_worker, "execute", execute)
        for i in range(3):
            ingest_pgn(
                db,
                game(
                    "Learner" if subject == "learner" else subject,
                    f"Opponent {i}",
                    "1. e4 d5 2. exd5 Qxd5 3. Nc3 Qe5+",
                    "*",
                    second=i,
                ),
            )
            game_id = db.connection.execute("SELECT max(id) FROM games").fetchone()[0]
            position = db.connection.execute(
                "SELECT id FROM positions WHERE game_id=? AND ply=3", (game_id,)
            ).fetchone()[0]
            request = create(db, position, subject, engine_path=sys.executable)["request_id"]
            assert purpose_worker.run(db, request, subject)["status"] == "complete"
            cycle = db.connection.execute(
                "INSERT INTO style_schedule_cycles(learner_key,sequence,coverage_json) VALUES(?,?,?)",
                (
                    learner_key(subject),
                    1 + 4 * i,
                    json.dumps(
                        {"early_center_policy": "early-center-v1", "early_center_targeted": True}
                    ),
                ),
            ).lastrowid
            db.connection.execute(
                "INSERT INTO style_schedule_slots(cycle_id,kind,game_id,position_id,status,detail,request_id) VALUES(?,'control',?,?,'complete','fixture',?)",
                (cycle, game_id, position, request),
            )
            db.connection.commit()
        from chess_coach.evidence_review import review_evidence
        from chess_coach.fork_detector import process_decision
        from chess_coach.opening_classification import classify_game
        from chess_coach.opening_snapshot import SOURCE, VERSION
        from chess_coach.pipeline_config import PipelineConfig
        from chess_coach.pipeline_inputs import engine_identity, game_input
        from chess_coach.pipeline_work import run_analysis

        class NominationEngine:
            def __init__(self):
                self.id = {"name": "anonymous fork fixture"}
                self.options = {}

            def configure(self, _settings):
                pass

            def quit(self):
                pass

            def analyse(self, board, limit, multipv, root_moves=None):
                if len(board.move_stack) == 32:
                    pv = "g1f3 h8g8" if root_moves else "b5c7 e8f8 c7a8 h8g8"
                    score = 0 if root_moves else 300
                    moves = [chess.Move.from_uci(move) for move in pv.split()]
                else:
                    move = root_moves[0] if root_moves else next(iter(board.legal_moves))
                    replay = board.copy()
                    replay.push(move)
                    moves = [move]
                    if not replay.is_game_over():
                        moves.append(next(iter(replay.legal_moves)))
                    score = 0
                return [
                    {
                        "pv": moves,
                        "score": chess.engine.PovScore(chess.engine.Cp(score), board.turn),
                        "nodes": 100,
                        "depth": 5,
                    }
                ]

        evidence_ids = []
        own_line = (
            "c3 b6 g4 e6 Qb3 Bd6 Qxe6+ Be7 Qxb6 cxb6 b4 Bxb4 Na3 f5 "
            "cxb4 Qf6 gxf5 Qxf5 b5 Qf4 e4 Qxe4+ Be2 Qxe2+ Kxe2 Ba6 "
            "Bb2 Bxb5+ Nxb5 a5 Bc3 Ne7 Nf3 Rg8"
        )
        with patch.context() as own_engine:
            own_engine.setattr(
                chess.engine.SimpleEngine, "popen_uci", lambda *_args: NominationEngine()
            )
            for i in range(2):
                original = chess.pgn.Game()
                original.headers.update(
                    White=subject,
                    Black=f"fork opponent {i}",
                    Result="*",
                    TimeControl="600+0",
                    UTCDate="2026.01.01",
                    UTCTime=f"00:00:{10 + i:02}",
                )
                board, node = original.board(), original
                for san in own_line.split():
                    move = board.parse_san(san)
                    node = node.add_variation(move)
                    board.push(move)
                ingest_pgn(db, str(original))
                game_id = db.connection.execute("SELECT MAX(id) FROM games").fetchone()[0]
                classify_game(db, game_id, version=VERSION, source_url=SOURCE)
                config = PipelineConfig(
                    learner=subject, engine_path=sys.executable, nodes=100, deep_enabled=False
                )
                analysis = run_analysis(
                    db, game_id, game_input(db, game_id), config, engine_identity(sys.executable)
                )
                assert analysis["status"] == "complete"
                position = db.connection.execute(
                    "SELECT id FROM positions WHERE game_id=? AND ply=33", (game_id,)
                ).fetchone()[0]
                db.connection.commit()
                observed = process_decision(db, position, subject)
                assert observed["outcome"] == "failure"
                evidence_ids.append(observed["evidence_ids"][0])

        # The stored Standard label cannot make a different PGN ruleset standard.
        from chess_coach.learner_identity import normalize_identity
        from chess_coach.opening_context_game import game as checked_early_game
        from chess_coach.opening_queue_budget import BrowserBudget
        from chess_coach.style_time_projection import update_projection

        original_pgn = db.connection.execute(
            "SELECT pgn FROM games WHERE id=?", (game_id,)
        ).fetchone()[0]
        query = "SELECT version,status,started_at,white_identity,black_identity FROM style_game_times WHERE game_id=?"
        original_time = tuple(db.connection.execute(query, (game_id,)).fetchone())
        assert original_time[1] == "current" and original_time[2]
        assert original_time[3] == normalize_identity(subject) and original_time[4]
        try:
            db.connection.execute(
                "UPDATE games SET pgn=? WHERE id=?",
                ('[Variant "Atomic"]\n\n1. e4 e5 *', game_id),
            )
            db.connection.commit()
            with pytest.raises(ValueError):
                checked_early_game(
                    db,
                    subject,
                    {"id": game_id, "projected_start": None},
                    "white",
                    BrowserBudget(db),
                )
        finally:
            db.connection.execute("UPDATE games SET pgn=? WHERE id=?", (original_pgn, game_id))
            update_projection(db.connection, game_id)
            db.connection.commit()
        assert (
            db.connection.execute("SELECT pgn FROM games WHERE id=?", (game_id,)).fetchone()[0]
            == original_pgn
        )
        assert tuple(db.connection.execute(query, (game_id,)).fetchone()) == original_time

        initial = inventory(db, root, subject)
        # Both subjects use the genuine initial-parent fork-miss cohort.
        target_path = []
        target_move = "e2e3"
        parent = next(
            p for p in initial["contexts"]["white"]["parents"] if p["path"] == target_path
        )
        expected = {"e2e3", "g1f3"}
        assert {item["uci"] for item in parent["items"]} == expected
        assert parent["fit"]["reason"] == "fewer_than_two_admitted"
        patch.setattr(opening_search, "retained_search", all_roots)
        patch.setattr(
            opening_engine,
            "start_engine",
            lambda *args, **kwargs: (
                SimpleNamespace(),
                SimpleNamespace(
                    id={}, options={"MultiPV": SimpleNamespace(type="spin", min=1, max=256)}
                ),
            ),
        )
        scores["e2e3"] = 100
        for item in parent["items"]:
            assert (
                prepare(db, root, subject, token(item["selection"]), str(fake_engine))["status"]
                == "admitted"
            )
        from chess_coach.style_projection_prepare import prepare as prepare_style_projection
        from chess_coach.style_projection_read import read as read_style_projection

        prepared_style = prepare_style_projection(root, subject, database=path)
        assert prepared_style["profile"]["early_center"]["observations"]
        if not reused_public:
            from chess_coach.opening_queue_budget import BrowserBudget
            from chess_coach.style_projection_budget import Unavailable
            from chess_coach.style_projection_code_tree import candidates_for, filtered
            from chess_coach.style_projection_cpu import value as cpu_value
            from chess_coach.style_projection_files import _identity as source_identity
            from chess_coach.style_projection_tree_capture import collect as capture_tree
            from chess_coach.style_projection_watch import Watch

            source_budget = BrowserBudget(db)
            captured = []
            current = read_style_projection(
                root,
                subject,
                database=path,
                deadline=source_budget.expires,
                observe=captured.append,
            )
            assert current == prepared_style and len(captured) == 1
            captured[0].check(source_budget.check)
            slot = tmp_path / ("capture-slot-" + learner_key(subject))
            finish = captured[0].observe((slot,))
            slot.write_text("null")
            with pytest.raises(ValueError):
                finish()
            assert captured[0].poisoned
            with pytest.raises(ValueError):
                captured[0].check(source_budget.check)

            tree = tmp_path / ("capture-tree-" + learner_key(subject))
            empty = tree / "empty"
            empty.mkdir(parents=True)
            observed = tree / "source.py"
            observed.write_text("value = 1\n")
            captured_paths, directories = capture_tree((tree,), source_budget.check)
            ordinary_paths = filtered(candidates_for((tree,)), source_budget.check, 4000)
            assert captured_paths == sorted(
                ordinary_paths, key=lambda pair: (str(pair[0]), str(pair[1]))
            )
            watch = Watch()
            watch.tree(
                [(tree, tree.resolve())],
                directories,
                [(observed, source_identity(observed.lstat()))],
            )
            watch.cpu = cpu_value(source_budget.check)
            watch.check(source_budget.check)
            with patch.context() as changed_cpu:
                changed_cpu.setattr(
                    "chess_coach.style_projection_cpu.value", lambda _check: ("changed",)
                )
                with pytest.raises(Unavailable, match="CPU changed"):
                    watch.check(source_budget.check)
            from chess_coach.style_projection_engine import check_engines, engine_state

            engine_probe = tmp_path / ("capture-engine-" + learner_key(subject))
            engine_probe.write_text("temporary executable")
            engine_probe.chmod(0o700)
            original_engine = engine_state(str(engine_probe))
            engine_probe.chmod(0o600)
            with pytest.raises(Unavailable, match="engine changed"):
                check_engines([(str(engine_probe), original_engine)], source_budget.check)
            (empty / "added.py").write_text("value = 2\n")
            with pytest.raises(Unavailable):
                watch.check(source_budget.check)
            import chess_coach.style_projection_tree_capture as tree_capture

            with patch.context() as limits:
                limits.setattr(tree_capture, "MAX_DIRS", 1)
                with pytest.raises(Unavailable, match="directory limit"):
                    capture_tree((tree,), source_budget.check)
            # Only irrelevant bytecode entries may change in a captured cache directory.
            import chess_coach.style_projection_directory_check as directory_check
            from chess_coach.style_projection_environment import check_tree

            tree_budget = BrowserBudget(db)

            def cache_state(name, *, source=False):
                base = tmp_path / (name + learner_key(subject))
                cache_dir = base / "__pycache__"
                cache_dir.mkdir(parents=True)
                if source:
                    (cache_dir / "retained.py").write_text("value = 1\n")
                paths, dirs = capture_tree((base,), tree_budget.check)
                sources = [(item, source_identity(item.lstat())) for _, item in paths]
                return base, cache_dir, dirs, sources

            def checked_tree(base, dirs, sources):
                check_tree([(base, base.resolve())], dirs, sources, tree_budget.check)

            base, cache_dir, dirs, sources = cache_state("safe-cache-", source=True)
            (cache_dir / "compiled.pyc").write_bytes(b"bytecode")
            checked_tree(base, dirs, sources)
            (cache_dir / "retained.py").write_text("value = 2\n")
            with pytest.raises(Unavailable, match="projection source changed"):
                checked_tree(base, dirs, sources)

            for name, kind in (
                ("added.py", "file"),
                ("added.html", "file"),
                ("nested", "directory"),
                ("linked.py", "symlink"),
            ):
                base, cache_dir, dirs, sources = cache_state("member-" + name)
                entry = cache_dir / name
                if kind == "directory":
                    entry.mkdir()
                elif kind == "symlink":
                    entry.symlink_to("unavailable-target.py")
                else:
                    entry.write_text("new source")
                with pytest.raises(Unavailable, match="projection source changed"):
                    checked_tree(base, dirs, sources)

            base, cache_dir, dirs, sources = cache_state("replace-cache-")
            cache_entry = next(item for item in dirs if item[0] == cache_dir)
            cache_dir.rename(base / "previous-empty-cache")
            cache_dir.mkdir()
            with pytest.raises(Unavailable, match="projection source changed"):
                directory_check.check_directories([cache_entry], sources, tree_budget.check)

            base, cache_dir, dirs, sources = cache_state("race-cache-")
            cache_entry = next(item for item in dirs if item[0] == cache_dir)
            (cache_dir / "first.pyc").write_bytes(b"first")
            old_identity = tree_capture._identity
            mutated = []

            def changing_identity(info):
                if not mutated:
                    mutated.append(True)
                    (cache_dir / "during.pyc").write_bytes(b"second")
                return old_identity(info)

            with patch.context() as racing:
                racing.setattr(tree_capture, "_identity", changing_identity)
                with pytest.raises(Unavailable, match="source tree changed"):
                    directory_check.check_directories([cache_entry], sources, tree_budget.check)

            base, cache_dir, dirs, sources = cache_state("bounded-cache-")
            cache_entry = next(item for item in dirs if item[0] == cache_dir)
            (cache_dir / "first.pyc").write_bytes(b"first")
            (cache_dir / "second.pyc").write_bytes(b"second")
            with patch.context() as limits:
                limits.setattr(directory_check, "MAX_ENTRIES", 1)
                with pytest.raises(Unavailable, match="entry limit"):
                    directory_check.check_directories([cache_entry], sources, tree_budget.check)
            checks = []

            def expired_during_scan():
                checks.append(True)
                if len(checks) > 1:
                    raise TimeoutError("scan deadline")

            with pytest.raises(TimeoutError, match="scan deadline"):
                directory_check.check_directories([cache_entry], sources, expired_during_scan)
        supported = inventory(db, root, subject)
        parent = next(
            p for p in supported["contexts"]["white"]["parents"] if p["path"] == target_path
        )
        if not reused_public:
            assert parent["fit"]["status"] == "supported" and parent["fit"]["winner"] == "g1f3"
            assert parent["fit"]["owned"]["games"] == 3
            public_high = parent["fit"]["public"]["g1f3"]
            assert public_high["matched_control"] == 5
            assert public_high["short"] == 1 and public_high["sampled"] == 6
            assert public_high["unknown_control"] == 0
        assert set(parent["fit"]["choices"].values()) == {"admitted"}
        assert parent["items"][0]["distance"]["status"] == "checked"
        from chess_coach.opening_context_fork_prepare import prepare as prepare_fork

        low_item = next(item for item in parent["items"] if item["uci"] == target_move)
        public_fork = prepare_fork(db, root, subject, token(low_item["selection"]))
        assert public_fork["coverage"]["result"]["example"]["kind"] == "material"
        from chess_coach.opening_context_fork_binding import key, legacy_key, selected
        from chess_coach.opening_public_proof_files import _path, publish

        selection = low_item["selection"]
        other_selection = {**selection, "sample_identity": "other-owned-sample"}
        assert legacy_key(selection) == legacy_key(other_selection)
        assert key(selection) != key(other_selection)
        slots = tmp_path / ("selection-address-" + learner_key(subject))
        slots.mkdir(mode=0o700)
        publish(slots, legacy_key(selection), public_fork, lambda: None)
        assert selected(slots, key(selection), legacy_key(selection)) == public_fork
        invalid = _path(slots, key(other_selection), 0)
        invalid.write_text("null")
        invalid.chmod(0o400)
        with pytest.raises(ValueError, match="public preparation unavailable"):
            selected(slots, key(other_selection), legacy_key(other_selection))

        if setup_only:
            for evidence_id in evidence_ids:
                review_evidence(db, evidence_id, decision="accept", actor="anonymous reviewer")
            assert read_style_projection(root, subject, database=path) == prepared_style
            prepared = inventory(db, root, subject)
            parent = next(
                p for p in prepared["contexts"]["white"]["parents"] if p["path"] == target_path
            )
            assert parent["development"]["status"] == "provisional"
            assert parent["development"]["choice"] == low_item["uci"]
            choice = token(low_item["selection"])
            db.close()
            return choice
        later = next(
            p for p in supported["contexts"]["white"]["parents"] if p["path"] == ["e2e4", "d7d5"]
        )
        assert {item["uci"] for item in later["items"]} == {"g1f3", "b2b3"}
        scores["b2b3"] = 100
        for item in later["items"]:
            assert (
                prepare(db, root, "learner", token(item["selection"]), str(fake_engine))["status"]
                == "admitted"
            )
        later_fork = prepare_fork(
            db,
            root,
            "learner",
            token(next(item for item in later["items"] if item["uci"] == "g1f3")["selection"]),
        )
        assert later_fork["coverage"]["result"]["example"]["kind"] == "material"
        unreviewed = inventory(db, root, "learner")
        unreviewed_parent = next(
            p for p in unreviewed["contexts"]["white"]["parents"] if not p["path"]
        )
        unreviewed_development = unreviewed_parent["development"]
        assert unreviewed_development["status"] == "provisional"
        assert unreviewed_development["reason"] == "individual_target_only"
        assert unreviewed_development["comparative_value"] == "unknown"
        for evidence_id in evidence_ids:
            review_evidence(db, evidence_id, decision="accept", actor="anonymous reviewer")
        assert read_style_projection(root, subject, database=path) == prepared_style
        from chess_coach.opening_branch_targets_owned import Account

        original_pair = Account.pair
        calls = []

        def counted(account, pair):
            fresh = pair not in account.rows
            result = original_pair(account, pair)
            if fresh and result is not None:
                calls.append((account, pair, account.examined))
            return result

        with patch.context() as probe:
            probe.setattr(Account, "pair", counted)
            request_budget = BrowserBudget(db)
            original_expiry = request_budget.expires
            request_state = {}
            supported = inventory(
                db, root, "learner", budget=request_budget, request_state=request_state
            )
            first_expiry = request_budget.expires
            assert first_expiry < original_expiry and first_expiry <= time.monotonic() + 25
            repeated = inventory(db, root, "learner", budget=request_budget, annotation=False)
            assert repeated["status"] == "prepared" and request_budget.expires <= first_expiry
            assert supported["source_history_work"]["limit"] == 2000
            assert supported["source_history_work"]["used"] <= 2000
            first, second = supported["contexts"]["white"]["parents"]
            assert {tuple(first["path"]), tuple(second["path"])} == {(), ("e2e4", "d7d5")}
            initial_parent = next(p for p in (first, second) if not p["path"])
            later_parent = next(p for p in (first, second) if p["path"])
            assert initial_parent["development"]["status"] == "provisional"
            assert initial_parent["development"]["reason"] == "individual_target_only"
            assert later_parent["development"]["status"] == "withheld"
            assert calls and len({id(account) for account, _, _ in calls}) == 1
            assert len({pair for _, pair, _ in calls}) == len(calls)
            assert all(examined <= 300 for _, _, examined in calls)
            from chess_coach.opening_context_request_confirm import confirm as confirm_context
            from chess_coach.opening_integrated_database import _identity as database_identity

            artifact = _path(planning, key(selection), 0)
            assert artifact.is_file()
            original_artifact, original_mode = (
                artifact.read_bytes(),
                artifact.stat().st_mode & 0o777,
            )
            generation = db.connection.execute("PRAGMA data_version").fetchone()[0]
            try:
                artifact.chmod(0o600)
                artifact.write_bytes(b"{}")
                with pytest.raises(ValueError, match="opening comparison source changed"):
                    confirm_context(
                        db,
                        root,
                        subject,
                        request_state,
                        list(database_identity(db.path)[:3]),
                        generation,
                    )
            finally:
                artifact.write_bytes(original_artifact)
                artifact.chmod(original_mode)
            from chess_coach.opening_branch_scope_types import Scope
            from chess_coach.opening_branch_targets_owned import collect as collect_targets

            key = ("white", initial_parent["parent"], tuple(initial_parent["path"]))
            occurrences = tuple(request_state["occurrences"][key])
            scope = Scope(
                "early_parent_context", "white", initial_parent["parent"], "", occurrences, key[2]
            )
            with patch.context() as exhausted:
                exhausted.setattr(Account, "pair", lambda *_args: None)
                limited, _ = collect_targets(
                    db,
                    "learner",
                    scope,
                    initial_parent["development"]["owned"]["nominal_control"],
                    BrowserBudget(db),
                    account=request_state["account"],
                )
            assert limited["incomplete"] and limited["unvisited"][0] == ("fork", "execute")

            import chess_coach.opening_branch_target_account as target_account
            from chess_coach.recurrence_game_cache import source as cached_game
            from chess_coach.style_schedule_budget import CURRENT, BudgetExceeded, consume

            cohort_ids = {
                item.game_id for group in request_state["occurrences"].values() for item in group
            }
            with patch.context() as sentinel:
                sentinel.setattr(target_account, "MAX_EXAMINED", 2)
                account = Account(db, "learner", cohort_ids, BrowserBudget(db))
                first_packet = original_pair(account, ("fork", "execute"))
                assert first_packet is not None and len(first_packet[0]) == 1 and first_packet[1]
                assert (
                    account.examined == 2
                    and original_pair(account, ("fork", "execute")) is first_packet
                )
                assert original_pair(account, ("fork", "prevent")) is None and account.incomplete
            assert len(Account(db, "learner", range(1, 101), BrowserBudget(db)).games) == 100
            with pytest.raises(ValueError, match="cohort unavailable"):
                Account(db, "learner", range(1, 102), BrowserBudget(db))
            from collections import Counter

            excluded = Counter()
            cache = {number: None for number in range(1, 21)}
            with patch.context() as no_replay:
                no_replay.setattr(
                    "chess_coach.recurrence_game_cache.load_game",
                    lambda *_a, **_k: pytest.fail("replay beyond request limit"),
                )
                assert cached_game(db, "learner", {"game_id": 21}, {}, cache, excluded) is None
            assert excluded["game replay limit"] == 1 and len(cache) == 20
            token_budget = CURRENT.set({"used": 2000, "limit": 2000})
            try:
                with pytest.raises(BudgetExceeded):
                    consume()
            finally:
                CURRENT.reset(token_budget)
            review_evidence(db, evidence_ids[0], decision="revoke", actor="anonymous reviewer")
            stale_projection = inventory(db, root, "learner")
            stale_parent = next(
                p for p in stale_projection["contexts"]["white"]["parents"] if not p["path"]
            )
            assert stale_parent["fit"]["status"] == "supported"
            assert stale_parent["fit"]["winner"] == "g1f3"
            assert stale_parent["fit"]["reason"] == "conservative_separation"
            assert stale_parent["development"]["status"] == "withheld"
            assert stale_parent["development"]["reason"] == "candidate_target_unavailable"
            assert (
                stale_parent["development"]["owned"]["excluded"]["review rejected or revoked"] >= 1
            )
            assert read_style_projection(root, subject, database=path) == prepared_style
            review_evidence(db, evidence_ids[0], decision="accept", actor="anonymous reviewer")
            assert read_style_projection(root, subject, database=path) == prepared_style
        parent = next(p for p in supported["contexts"]["white"]["parents"] if not p["path"])
        development = parent["development"]
        assert development["status"] == "provisional" and development["choice"] == "e2e3"
        assert parent["fit"]["winner"] == "g1f3"
        assert development["owned"]["games"] == 2
        assert all(item["review"] == "accepted" for item in development["owned"]["observations"])
        assert {"move": "g1f3", "reason": "target_evidence_unavailable"} in development["unknown"]

        # Keep the selected public experiment distinct from the owned fork
        # task; opening selection and plan reads do not record learning.
        import html
        import re
        import sqlite3

        launch_path = data / "opening-launch-fixture.sqlite"
        target = sqlite3.connect(launch_path)
        db.connection.backup(target)
        target.close()
        launch_db = Database(launch_path)
        launch_app = create_app(
            db_path=launch_path,
            project_root=root,
            subject="learner",
            actor="fixture",
            corpus="test",
            login="login",
            origin="https://coach.invalid",
        )
        launch_client = launch_app.test_client()
        launch_headers = {"Tailscale-User-Login": "login", "Origin": "https://coach.invalid"}
        choice = token(next(item for item in parent["items"] if item["uci"] == "e2e3")["selection"])

        def opening_form(
            url=None, *, require_offer=True, client=launch_client, balanced=False, minutes=None
        ):
            query = (
                {"opening": choice, "goal": "balanced", "limit": "1"}
                if balanced
                else {"opening": choice, "goal": "fork", "minutes": "5"}
            )
            if balanced and minutes is not None:
                query["minutes"] = str(minutes)
            response = client.get(
                url or "/plan",
                query_string=None if url else query,
                base_url="https://coach.invalid",
                headers=launch_headers,
            )
            assert response.status_code == 200
            assert b"Selected opening experiment:" in response.data
            renewal = re.search(
                r'href="([^"]+)">Renew this plan window', response.get_data(as_text=True)
            )
            assert renewal is not None
            renewal_url = html.unescape(renewal.group(1))
            if not require_offer:
                assert (
                    b"A matching eligible fork task is unavailable on this page." in response.data
                )
                return None, renewal_url
            assert b"opening experiment itself is not graded" in response.data
            form = next(
                part.split("</form>", 1)[0]
                for part in response.get_data(as_text=True).split('<form method="post"')
                if 'name="opening_token"' in part.split("</form>", 1)[0]
                and 'name="source_type"' in part.split("</form>", 1)[0]
            )
            result = {}
            for name in (
                "csrf",
                "source_type",
                "version",
                "key",
                "training",
                "snapshot",
                "window_offer",
                "opening_token",
                "opening_window_cursor",
            ):
                match = re.search(r'name="' + name + r'" value="([^"]*)"', form)
                assert match is not None
                result[name] = html.unescape(match.group(1))
            return result, renewal_url

        # A separate real database keeps this goal-window start independent of the timed checks.
        goal_path = data / "opening-balanced-launch-fixture.sqlite"
        goal_target = sqlite3.connect(goal_path)
        launch_db.connection.backup(goal_target)
        goal_target.close()
        goal_db = Database(goal_path)
        goal_app = create_app(
            db_path=goal_path,
            project_root=root,
            subject="learner",
            actor="fixture",
            corpus="test",
            login="login",
            origin="https://coach.invalid",
        )
        goal_client = goal_app.test_client()
        timed_path = data / "opening-timed-balanced-launch-fixture.sqlite"
        timed_target = sqlite3.connect(timed_path)
        launch_db.connection.backup(timed_target)
        timed_target.close()
        timed_db = Database(timed_path)
        timed_app = create_app(
            db_path=timed_path,
            project_root=root,
            subject="learner",
            actor="fixture",
            corpus="test",
            login="login",
            origin="https://coach.invalid",
        )
        timed_client = timed_app.test_client()
        # A copied database has its own identity and needs its own current projection.
        for copied_path in (launch_path, goal_path, timed_path):
            copied_style = prepare_style_projection(root, subject, database=copied_path)
            assert copied_style["profile"]["early_center"]["observations"]
            assert read_style_projection(root, subject, database=copied_path) == copied_style
        goal_tables = (
            "unified_sessions",
            "unified_session_events",
            "objective_requests",
            "objective_results",
            "unified_training_enrollments",
            "unified_training_completions",
            "training_items",
            "training_attempts",
            "mastery_states",
            "mastery_events",
            "evidence_mappings",
            "evidence_review_events",
            "tactical_exposure_coverage",
            "tactical_exposures",
        )
        goal_observer = sqlite3.connect(goal_path.resolve().as_uri() + "?mode=ro", uri=True)
        goal_observer.execute("PRAGMA query_only=ON")
        goal_before = {
            name: goal_observer.execute(f"SELECT * FROM {name} ORDER BY rowid").fetchall()
            for name in goal_tables
        }

        def no_goal_solver(*_args, **_kwargs):
            pytest.fail("opening-bound common request ran a proof or engine")

        with patch.context() as goal_guard:
            goal_guard.setattr(opening_engine, "start_engine", no_goal_solver)
            goal_guard.setattr(opening_search, "retained_search", no_goal_solver)
            goal_guard.setattr(public_fork_candidate, "fork_proof", no_goal_solver)
            goal_guard.setattr("chess_coach.fork_observation.fork_proof", no_goal_solver)
            goal_guard.setattr("chess_coach.objective_fork_judge.fork_proof", no_goal_solver)
            goal_guard.setattr("chess_coach.objective_capture_snapshot.judge", no_goal_solver)
            goal_guard.setattr(chess.engine.SimpleEngine, "popen_uci", no_goal_solver)
            fit_item = next(item for item in parent["items"] if item["uci"] == "g1f3")
            fit_choice = token(fit_item["selection"])
            import chess_coach.plan_page as plan_page
            import chess_coach.web_views as web_views
            from tests.native_pair_probe import _trace

            plan_trace = {"stage": "unknown", "category": "unknown"}
            with patch.context() as diagnostic:
                diagnostic.setattr(
                    plan_page,
                    "selected_context",
                    _trace(plan_page.selected_context, "preflight", plan_trace),
                )
                diagnostic.setattr(
                    web_views, "daily_plan", _trace(web_views.daily_plan, "plan", plan_trace)
                )
                diagnostic.setattr(
                    plan_page,
                    "attach_context",
                    _trace(plan_page.attach_context, "attach", plan_trace),
                )
                fit_plan = goal_client.get(
                    "/plan",
                    query_string={"opening": fit_choice, "goal": "balanced", "limit": "1"},
                    base_url="https://coach.invalid",
                    headers=launch_headers,
                )
            assert fit_plan.status_code == 200, (
                "status={} stage={} category={} bytecode_disabled={}".format(
                    fit_plan.status_code,
                    plan_trace["stage"],
                    plan_trace["category"],
                    sys.dont_write_bytecode,
                )
            )
            assert b"Why this choice: it fits your observed play" in fit_plan.data
            assert b"Fit with your observed play: supported" in fit_plan.data
            assert b"Learning opportunity: provisional" in fit_plan.data
            assert b"for e3" in fit_plan.data
            assert b"A learning benefit for this choice has not been established." in fit_plan.data
            assert b"opening experiment itself is not graded" in fit_plan.data
            assert b"A matching eligible fork task is unavailable on this page." in fit_plan.data
            assert b'name="opening_window_cursor"' not in fit_plan.data
            assert b"Public source" in fit_plan.data and b"CC BY-SA 4.0" in fit_plan.data
            assert fit_item["distance"]["status"] == "checked"
            assert (
                f"distinct replies: {fit_item['distance']['counts']['responses']}".encode()
                in fit_plan.data
            )
            match = re.search(
                r'name="opening_token" value="([^"]+)"', fit_plan.get_data(as_text=True)
            )
            assert match is not None
            from chess_coach.opening_context_launch_token import context as opening_context_token

            fit_token = html.unescape(match.group(1))
            assert opening_context_token(goal_db, "learner", fit_token)[5] == "fit"
            changed_choice = goal_client.get(
                "/plan",
                query_string={"opening_token": fit_token, "opening": choice},
                base_url="https://coach.invalid",
                headers=launch_headers,
            )
            assert changed_choice.status_code == 400
            assert goal_before == {
                name: goal_observer.execute(f"SELECT * FROM {name} ORDER BY rowid").fetchall()
                for name in goal_tables
            }
            goal_form, _ = opening_form(client=goal_client, balanced=True)
            other_form, _ = opening_form(client=goal_client, balanced=True)
            from chess_coach.curriculum_capture_offer import COMMON_WINDOW_POLICY
            from chess_coach.curriculum_prerequisite_token import _decode
            from chess_coach.curriculum_window_cursor import decode as decode_window

            assert _decode(goal_db, goal_form["window_offer"])[0] == COMMON_WINDOW_POLICY
            first_window = decode_window(goal_db, goal_form["opening_window_cursor"])
            second_window = decode_window(goal_db, other_form["opening_window_cursor"])
            assert (
                first_window["expires_at"] is None
                and first_window["issued_at"] != second_window["issued_at"]
            )
            mismatched = {**goal_form, "window_offer": other_form["window_offer"]}
            refused = goal_client.post(
                "/unified/start",
                base_url="https://coach.invalid",
                headers=launch_headers,
                data=mismatched,
            )
            assert refused.status_code == 400
            assert (
                goal_db.connection.execute("SELECT count(*) FROM unified_sessions").fetchone()[0]
                == 0
            )

            # Publish a real changed sidecar after enrollment; both checks must share one task budget.
            from chess_coach import (
                opening_context_launch_prepare,
                unified_sessions,
                unified_training_enroll,
            )
            from chess_coach.fork_game_trend_paths import location as fork_trend_path

            trend = fork_trend_path(goal_db, root)
            assert trend is not None
            original_trend = trend.read_bytes() if trend.exists() else None
            assert original_trend is None
            original_enroll = unified_training_enroll.enroll_if_requested
            original_budget = unified_sessions._capture_budget
            original_begin = opening_context_launch_prepare.begin
            shared, starts = [], []

            def observe_begin(context):
                original_begin(context)
                starts.append((context["budget"], context["budget"].expires))

            def observe_budget(*args, opening=None):
                result = original_budget(*args, opening=opening)
                assert opening is not None and result is opening["budget"]
                shared.append((result, result.expires))
                return result

            def change_after_enroll(*args, **kwargs):
                result = original_enroll(*args, **kwargs)
                trend.write_bytes(b"{}")
                return result

            try:
                with patch.context() as race:
                    race.setattr(unified_sessions, "_capture_budget", observe_budget)
                    race.setattr(opening_context_launch_prepare, "begin", observe_begin)
                    race.setattr(
                        unified_training_enroll, "enroll_if_requested", change_after_enroll
                    )
                    changed_goal = goal_client.post(
                        "/unified/start",
                        base_url="https://coach.invalid",
                        headers=launch_headers,
                        data=goal_form,
                    )
                assert changed_goal.status_code == 400 and len(starts) == 2
                assert starts[0] == starts[1] == shared[0]
                assert (
                    goal_db.connection.execute("SELECT count(*) FROM unified_sessions").fetchone()[
                        0
                    ]
                    == 0
                )
                assert (
                    goal_db.connection.execute(
                        "SELECT count(*) FROM unified_training_enrollments"
                    ).fetchone()[0]
                    == 0
                )
            finally:
                if original_trend is None:
                    trend.unlink(missing_ok=True)
                else:
                    trend.write_bytes(original_trend)
            assert goal_before == {
                name: goal_observer.execute(f"SELECT * FROM {name} ORDER BY rowid").fetchall()
                for name in goal_tables
            }
            goal_observer.close()
            goal_form, _ = opening_form(client=goal_client, balanced=True)
            shared.clear()
            starts.clear()
            with patch.context() as guard:
                guard.setattr(unified_sessions, "_capture_budget", observe_budget)
                guard.setattr(opening_context_launch_prepare, "begin", observe_begin)
                goal_started = goal_client.post(
                    "/unified/start",
                    base_url="https://coach.invalid",
                    headers=launch_headers,
                    data=goal_form,
                )
            assert goal_started.status_code == 303 and len(starts) == 2
            assert starts[0] == starts[1] == shared[0]
            assert (
                goal_db.connection.execute("SELECT count(*) FROM unified_sessions").fetchone()[0]
                == 1
            )
            goal_db.close()

            timed_observer = sqlite3.connect(timed_path.resolve().as_uri() + "?mode=ro", uri=True)
            timed_observer.execute("PRAGMA query_only=ON")
            timed_before = {
                name: timed_observer.execute(f"SELECT * FROM {name} ORDER BY rowid").fetchall()
                for name in goal_tables
            }
            timed_form, _ = opening_form(client=timed_client, balanced=True, minutes=5)
            other_timed_form, _ = opening_form(client=timed_client, balanced=True, minutes=5)
            assert _decode(timed_db, timed_form["window_offer"])[0] == COMMON_WINDOW_POLICY
            timed_window = decode_window(timed_db, timed_form["opening_window_cursor"])
            assert timed_window["minutes"] == 5 and timed_window["expires_at"] is not None
            assert (
                timed_window["issued_at"]
                != decode_window(timed_db, other_timed_form["opening_window_cursor"])["issued_at"]
            )
            mismatched_timed = {**timed_form, "window_offer": other_timed_form["window_offer"]}
            refused_timed = timed_client.post(
                "/unified/start",
                base_url="https://coach.invalid",
                headers=launch_headers,
                data=mismatched_timed,
            )
            assert refused_timed.status_code == 400
            assert timed_before == {
                name: timed_observer.execute(f"SELECT * FROM {name} ORDER BY rowid").fetchall()
                for name in goal_tables
            }
            timed_observer.close()
            shared.clear()
            starts.clear()
            with patch.context() as timed_guard:
                timed_guard.setattr(unified_sessions, "_capture_budget", observe_budget)
                timed_guard.setattr(opening_context_launch_prepare, "begin", observe_begin)
                timed_started = timed_client.post(
                    "/unified/start",
                    base_url="https://coach.invalid",
                    headers=launch_headers,
                    data=timed_form,
                )
            assert timed_started.status_code == 303 and len(starts) == 2
            assert starts[0] == starts[1] == shared[0]
            assert (
                timed_db.connection.execute("SELECT count(*) FROM unified_sessions").fetchone()[0]
                == 1
            )
            timed_db.close()

        launch_form, _ = opening_form()
        assert (
            launch_db.connection.execute("SELECT count(*) FROM unified_sessions").fetchone()[0] == 0
        )
        review_evidence(launch_db, evidence_ids[0], decision="revoke", actor="fixture")
        stale_launch = launch_client.post(
            "/unified/start",
            base_url="https://coach.invalid",
            headers=launch_headers,
            data=launch_form,
        )
        assert stale_launch.status_code == 400
        assert (
            launch_db.connection.execute("SELECT count(*) FROM unified_sessions").fetchone()[0] == 0
        )
        review_evidence(launch_db, evidence_ids[0], decision="accept", actor="fixture")
        current_form, renewal_url = opening_form()
        from urllib.parse import parse_qs, urlsplit

        cursor = parse_qs(urlsplit(renewal_url).query)["cursor"][0]
        unbound = launch_client.get(
            "/plan",
            query_string={"cursor": cursor, "opening": choice},
            base_url="https://coach.invalid",
            headers=launch_headers,
        )
        assert unbound.status_code == 400
        opening_form(renewal_url, require_offer=False)
        from chess_coach import unified_sessions

        original_check = unified_sessions._opening_check
        checks = []

        def change_before_commit(*args):
            checks.append(True)
            if len(checks) == 2:
                (root / ".runtime" / "config.env").touch(mode=0o600, exist_ok=False)
            return original_check(*args)

        with patch.context() as race:
            race.setattr(unified_sessions, "_opening_check", change_before_commit)
            changed = launch_client.post(
                "/unified/start",
                base_url="https://coach.invalid",
                headers=launch_headers,
                data=current_form,
            )
        assert len(checks) == 2 and changed.status_code == 400
        assert (
            launch_db.connection.execute("SELECT count(*) FROM unified_sessions").fetchone()[0] == 0
        )
        assert (
            launch_db.connection.execute(
                "SELECT count(*) FROM unified_training_enrollments"
            ).fetchone()[0]
            == 0
        )
        current_form, _ = opening_form()
        from datetime import timedelta

        from chess_coach import curriculum_window_scope
        from chess_coach.curriculum_window_cursor import decode as decode_window
        from chess_coach.mastery_time import parse_utc

        deadline = parse_utc(
            decode_window(launch_db, current_form["opening_window_cursor"])["expires_at"]
        )
        assert deadline is not None
        wall = [deadline - timedelta(seconds=1)]
        expiry_checks = []

        def cross_deadline(*args):
            result = original_check(*args)
            expiry_checks.append(True)
            if len(expiry_checks) == 2:
                wall[0] = deadline
            return result

        with patch.context() as expiry:
            expiry.setattr(curriculum_window_scope, "clock", lambda: wall[0])
            expiry.setattr(unified_sessions, "_opening_check", cross_deadline)
            expired = launch_client.post(
                "/unified/start",
                base_url="https://coach.invalid",
                headers=launch_headers,
                data=current_form,
            )
        assert len(expiry_checks) == 2 and expired.status_code == 400
        assert (
            launch_db.connection.execute("SELECT count(*) FROM unified_sessions").fetchone()[0] == 0
        )
        assert (
            launch_db.connection.execute(
                "SELECT count(*) FROM unified_training_enrollments"
            ).fetchone()[0]
            == 0
        )
        current_form, _ = opening_form()
        launched = launch_client.post(
            "/unified/start",
            base_url="https://coach.invalid",
            headers=launch_headers,
            data=current_form,
        )
        assert launched.status_code == 303
        assert (
            launch_db.connection.execute("SELECT count(*) FROM unified_sessions").fetchone()[0] == 1
        )
        launch_db.close()

        database_hash = hashlib.sha256(path.read_bytes()).hexdigest()
        proof_impl = public_fork_candidate.fork_proof
        patch.setattr(
            public_fork_candidate, "fork_proof", lambda *_a, **_k: pytest.fail("fork proof on GET")
        )
        patch.setattr(
            "chess_coach.web_tactical_exposure.record",
            lambda *_a, **_k: pytest.fail("learning exposure on GET"),
        )
        app = create_app(
            db_path=path,
            project_root=root,
            subject="learner",
            actor="fixture",
            corpus="test",
            login="login",
            origin="https://coach.invalid",
        )
        page = app.test_client().get(
            "/repertoire/unfamiliar?contexts=1",
            base_url="https://coach.invalid",
            headers={"Tailscale-User-Login": "login"},
        )
        assert (
            page.status_code == 200
            and b"Conditional early-center opportunity fit favors g1f3" in page.data
        )
        with redirect_stdout(io.StringIO()) as out:
            patch.setattr(
                sys,
                "argv",
                [
                    "chess-coach",
                    "--db",
                    str(path),
                    "repertoire",
                    "--learner",
                    "learner",
                    "--unfamiliar-contexts",
                    "--project-root",
                    str(root),
                ],
            )
            cli.main()
        cli_report = json.loads(out.getvalue())
        cli_parent = next(p for p in cli_report["contexts"]["white"]["parents"] if not p["path"])
        assert cli_parent["fit"] == parent["fit"]
        assert cli_parent["development"] == parent["development"]
        assert b"Provisional learning experiment: e2e3" in page.data
        original_start_engine = opening_engine.start_engine
        patch.setattr(
            opening_engine, "start_engine", lambda *_a, **_k: pytest.fail("engine on course GET")
        )
        ranked_client = app.test_client()
        ranked_headers = {"Tailscale-User-Login": "login"}
        choices = (
            ("development", next(item for item in parent["items"] if item["uci"] == "e2e3")),
            ("fit", next(item for item in parent["items"] if item["uci"] == "g1f3")),
        )
        for admission, selected_item in choices:
            selected_choice = token(selected_item["selection"])
            patch.setattr(
                sys,
                "argv",
                [
                    "chess-coach",
                    "--db",
                    str(path),
                    "repertoire",
                    "--learner",
                    "learner",
                    "--context-course",
                    selected_choice,
                    "--project-root",
                    str(root),
                ],
            )
            with redirect_stdout(io.StringIO()) as out:
                cli.main()
            course = json.loads(out.getvalue())
            assert course["schema"] == "unfamiliar-opening-course-v4"
            assert course["admission"] == admission
            assert course["selection"] == selected_item["selection"]
            assert course["parent"]["fit"]["winner"] == "g1f3"
            assert course["parent"]["development"]["choice"] == "e2e3"
            assert len(course["parent"]["items"]) == 2
            assert "Recorded public branches:" in course["explanation"]
            assert "Rehearsal: replay" in course["explanation"]
            assert "outside the checked sample remains unknown" in course["explanation"]
            query = {"ranked": "1", "choice": selected_choice}
            ranked_page = ranked_client.get(
                "/repertoire/unfamiliar",
                query_string=query,
                base_url="https://coach.invalid",
                headers=ranked_headers,
            )
            assert ranked_page.status_code == 200
            assert course["version"].encode() in ranked_page.data
            assert b"ungraded rehearsal" in ranked_page.data
            exported = ranked_client.get(
                "/repertoire/unfamiliar",
                query_string={**query, "download": "1", "version": course["version"]},
                base_url="https://coach.invalid",
                headers=ranked_headers,
            )
            assert exported.status_code == 200
            assert exported.get_data(as_text=True) == course["chapters"][0]["pgn"] + "\n"
            stream = io.StringIO(exported.get_data(as_text=True))
            game_value = chess.pgn.read_game(stream)
            assert game_value is not None and not game_value.errors
            assert game_value.headers["White"] == "White" and game_value.headers["Black"] == "Black"
            assert len(list(game_value.mainline_moves())) == 4
            assert "ungraded" in game_value.comment
            assert chess.pgn.read_game(stream) is None
            if admission == "development":
                patch.setattr(sys, "argv", [*sys.argv, "--context-teaching"])
                with redirect_stdout(io.StringIO()) as out:
                    cli.main()
                teaching = json.loads(out.getvalue())
                teaching_choice = selected_choice
                assert teaching["schema"] == "unfamiliar-opening-course-v5"
                assert teaching["source_version"] == course["version"]
                assert teaching["public_status"] == "available"
                assert [chapter["kind"] for chapter in teaching["chapters"]] == [
                    "explanation",
                    "example",
                    "practice",
                ]
                example, practice = teaching["chapters"][1:]
                assert example["source"]["record"] != practice["source"]["record"]
                assert example["source_snapshot"]["lines"] != practice["source_snapshot"]["lines"]
                assert example["source"]["history"]["prefix_sha256"]
                assert practice["source"]["history"]["prefix_sha256"]
                assert (
                    practice["source"]["index_sha256"]
                    == teaching["scope"]["reference_index_sha256"]
                )
                teaching_query = {**query, "teaching": "1"}
                teaching_page = ranked_client.get(
                    "/repertoire/unfamiliar",
                    query_string=teaching_query,
                    base_url="https://coach.invalid",
                    headers=ranked_headers,
                )
                assert teaching_page.status_code == 200
                assert teaching["version"].encode() in teaching_page.data
                assert b"Practice another recorded line" in teaching_page.data
                assert b"Reveal the recorded line" in teaching_page.data
                assert b"Request private Study" not in teaching_page.data
                teaching_download = ranked_client.get(
                    "/repertoire/unfamiliar",
                    query_string={
                        **teaching_query,
                        "download": "1",
                        "version": teaching["version"],
                    },
                    base_url="https://coach.invalid",
                    headers=ranked_headers,
                )
                assert teaching_download.status_code == 200
                assert teaching_download.get_data(as_text=True) == (
                    "\n\n".join(chapter["pgn"] for chapter in teaching["chapters"]) + "\n"
                )
                stream = io.StringIO(teaching_download.get_data(as_text=True))
                for value in teaching["chapters"]:
                    parsed = chess.pgn.read_game(stream)
                    assert parsed is not None and not parsed.errors
                    assert parsed.headers["White"] == "White" and parsed.headers["Black"] == "Black"
                    assert [move.uci() for move in parsed.mainline_moves()] == (
                        value["source_snapshot"]["lines"][0].split()
                    )
                    assert parsed.board().fen() == value["source_snapshot"]["prompt_fen"]
                assert chess.pgn.read_game(stream) is None
                assert "ungraded" in practice["pgn"]
                import chess_coach.opening_ranked_teaching_source as ranked_teaching

                with patch.context() as limited:
                    limited.setattr(ranked_teaching, "MAX_GAMES", 1)
                    partial = ranked_client.get(
                        "/repertoire/unfamiliar",
                        query_string=teaching_query,
                        base_url="https://coach.invalid",
                        headers=ranked_headers,
                    )
                assert partial.status_code == 200
                assert b"course is incomplete" in partial.data
                partial_version = (
                    partial.get_data(as_text=True)
                    .split("Version: <code>", 1)[1]
                    .split("</code>", 1)[0]
                )
                assert len(partial_version) == 64
                assert b"Request private Study" not in partial.data

        from contextlib import contextmanager

        from chess_coach import (
            opening_study_request,
            opening_study_worker,
            study_anonymous,
            study_session,
        )
        from chess_coach.opening_study_reconcile import reconcile_locked
        from tests.test_private_study import Provider

        provider = Provider()
        patch.setenv("CHESS_SUBJECT", "learner")
        patch.setenv("CHESS_DB", str(path))
        patch.setenv("LICHESS_STUDY_TOKEN", "fixture-token")
        patch.setattr(study_anonymous, "request", provider.anonymous)
        patch.setattr(
            study_session.httpx,
            "Client",
            lambda **_kwargs: nullcontext(SimpleNamespace(request=provider.request)),
        )
        form_page = ranked_client.get(
            "/repertoire/unfamiliar",
            query_string={"ranked": "1", "choice": selected_choice},
            base_url="https://coach.invalid",
            headers=ranked_headers,
        )
        assert form_page.status_code == 200 and b"Request private Study" in form_page.data
        with ranked_client.session_transaction(base_url="https://coach.invalid") as session:
            csrf = session["csrf"]
        form = {"csrf": csrf, "context_choice": selected_choice, "version": course["version"]}
        submit_headers = {**ranked_headers, "Origin": "https://coach.invalid"}
        with patch.context() as limited:
            limited.setattr(ranked_teaching, "MAX_GAMES", 1)
            refused_teaching = ranked_client.post(
                "/repertoire/unfamiliar/course/study",
                data={"csrf": csrf, "context_choice": teaching_choice, "version": partial_version},
                base_url="https://coach.invalid",
                headers=submit_headers,
            )
        assert refused_teaching.status_code == 409 and provider.created == 0
        staged = opening_study_request.staged
        appeared = planning / ("opening-study-" + "f" * 64 + "-intent.json")

        @contextmanager
        def changed_before_queue(*args):
            with staged(*args) as temporary:
                appeared.write_text("{}")
                try:
                    yield temporary
                finally:
                    appeared.unlink()

        with patch.context() as changed:
            changed.setattr(opening_study_request, "staged", changed_before_queue)
            refused = ranked_client.post(
                "/repertoire/unfamiliar/course/study",
                data=form,
                base_url="https://coach.invalid",
                headers=submit_headers,
            )
        assert refused.status_code == 409 and provider.created == 0
        queued = ranked_client.post(
            "/repertoire/unfamiliar/course/study",
            data=form,
            base_url="https://coach.invalid",
            headers=submit_headers,
        )
        assert queued.status_code == 302
        slot = planning / opening_study_request.SLOT
        assert json.loads(slot.read_text())["selection"] == {"context_choice": selected_choice}
        fake_engine.write_text("#!/bin/sh\nexit 1\n")
        opening_study_worker.run(db, "learner", root)
        assert json.loads(slot.read_text())["state"] == "stale" and provider.created == 0
        fake_engine.write_text("#!/bin/sh\nexit 0\n")
        reissued = ranked_client.post(
            "/repertoire/unfamiliar/course/study",
            data=form,
            base_url="https://coach.invalid",
            headers=submit_headers,
        )
        assert reissued.status_code == 302
        opening_study_worker.run(db, "learner", root)
        assert json.loads(slot.read_text())["state"] == "incomplete" and provider.created == 1
        reconcile_locked(root, course["version"])
        assert provider.created == 1 and not provider.uploaded
        opening_study_worker.run(db, "learner", root)
        assert json.loads(slot.read_text())["state"] == "incomplete" and len(provider.uploaded) == 1
        opening_study_worker.run(db, "learner", root)
        assert json.loads(slot.read_text())["state"] == "complete" and provider.created == 1
        intent = planning / f"opening-study-{course['version']}-intent.json"
        receipt = json.loads(intent.read_text())
        assert (
            receipt["anonymous_verified"]
            and receipt["privacy_verified"]
            and receipt["ordered_verified"]
        )
        assert receipt["chapters"] == ["done"] and len(receipt["chapter_ids"]) == 1
        assert provider.uploaded[0]["pgn"] == course["chapters"][0]["pgn"]
        old_intent = intent.read_bytes()
        provider = Provider()
        provider_calls = []
        provider_request = provider.request

        def record_provider(*args, **kwargs):
            provider_calls.append(True)
            return provider_request(*args, **kwargs)

        patch.setattr(provider, "request", record_provider)
        patch.setattr(study_anonymous, "request", provider.anonymous)
        teaching_form = ranked_client.get(
            "/repertoire/unfamiliar",
            query_string={"ranked": "1", "choice": teaching_choice, "teaching": "1"},
            base_url="https://coach.invalid",
            headers=ranked_headers,
        )
        assert teaching_form.status_code == 200 and b"Request private Study" in teaching_form.data
        requested = ranked_client.post(
            "/repertoire/unfamiliar/course/study",
            data={
                "csrf": csrf,
                "context_choice": teaching_choice,
                "version": teaching["version"],
                "teaching": "1",
            },
            base_url="https://coach.invalid",
            headers=submit_headers,
        )
        assert requested.status_code == 302 and "teaching=1" in requested.location
        import stat

        from chess_coach.opening_profile_index import INDEX_NAME

        index_path = planning / INDEX_NAME
        original_index = index_path.read_bytes()
        original_mode = stat.S_IMODE(index_path.stat().st_mode)
        index_path.chmod(original_mode | stat.S_IWUSR)
        with sqlite3.connect(index_path) as public_index:
            public_index.execute("PRAGMA journal_mode=MEMORY")
            removed = public_index.execute(
                "DELETE FROM games WHERE id = ?", (practice["source"]["record"],)
            )
            assert removed.rowcount == 1
        public_index.close()
        index_path.chmod(original_mode)
        opening_study_worker.run(db, "learner", root)
        assert json.loads(slot.read_text())["state"] == "stale" and not provider_calls
        index_path.chmod(original_mode | stat.S_IWUSR)
        index_path.write_bytes(original_index)
        index_path.chmod(original_mode)
        assert (
            hashlib.sha256(index_path.read_bytes()).digest()
            == hashlib.sha256(original_index).digest()
        )
        assert stat.S_IMODE(index_path.stat().st_mode) == original_mode
        requested = ranked_client.post(
            "/repertoire/unfamiliar/course/study",
            data={
                "csrf": csrf,
                "context_choice": teaching_choice,
                "version": teaching["version"],
                "teaching": "1",
            },
            base_url="https://coach.invalid",
            headers=submit_headers,
        )
        assert requested.status_code == 302
        opening_study_worker.run(db, "learner", root)
        assert json.loads(slot.read_text())["state"] == "incomplete" and provider.created == 1
        reconcile_locked(root, teaching["version"])
        opening_study_worker.run(db, "learner", root)
        assert json.loads(slot.read_text())["state"] == "incomplete" and len(provider.uploaded) == 1
        opening_study_worker.run(db, "learner", root)
        assert json.loads(slot.read_text())["state"] == "complete" and provider.created == 1
        teaching_intent = planning / ("opening-study-" + teaching["version"] + "-intent.json")
        teaching_receipt = json.loads(teaching_intent.read_text())
        assert teaching_receipt["chapters"] == ["done"] * 3
        assert len(teaching_receipt["chapter_ids"]) == 3
        assert all(
            teaching_receipt[key]
            for key in ("anonymous_verified", "privacy_verified", "ordered_verified")
        )
        assert [item["pgn"] for item in provider.uploaded] == [
            value["pgn"] for value in teaching["chapters"]
        ]
        assert intent.read_bytes() == old_intent
        patch.setattr(opening_engine, "start_engine", original_start_engine)
        assert hashlib.sha256(path.read_bytes()).hexdigest() == database_hash
        patch.setattr(public_fork_candidate, "fork_proof", proof_impl)
        high_item = next(item for item in parent["items"] if item["uci"] == "g1f3")
        other_fork = prepare_fork(db, root, "learner", token(high_item["selection"]))
        assert other_fork["coverage"]["result"]["example"]["kind"] == "material"
        tied = inventory(db, root, "learner")
        tied_parent = next(p for p in tied["contexts"]["white"]["parents"] if not p["path"])
        assert tied_parent["development"]["status"] == "tie"
        assert set(tied_parent["development"]["tied"]) == {"e2e3", "g1f3"}
        assert tied_parent["fit"]["winner"] == "g1f3"
        before_preference = (
            db.connection.total_changes,
            hashlib.sha256(path.read_bytes()).hexdigest(),
        )
        with patch.context() as read_guard:
            read_guard.setattr(
                "chess_coach.opening_public_proof.evaluate",
                lambda *_a, **_k: pytest.fail("public proof on context read"),
            )
            read_guard.setattr(
                "chess_coach.opening_public_proof_window.evaluate",
                lambda *_a, **_k: pytest.fail("public proof on context read"),
            )
            read_guard.setattr(
                "chess_coach.opening_context_fork_prepare.evaluate",
                lambda *_a, **_k: pytest.fail("fork proof on context read"),
            )
            read_guard.setattr(
                "chess_coach.style_report.style_report",
                lambda *_a, **_k: pytest.fail("style computation on context read"),
            )
            preferred = inventory(db, root, "learner", preference="less_new_material")
        assert (
            db.connection.total_changes,
            hashlib.sha256(path.read_bytes()).hexdigest(),
        ) == before_preference
        preferred_parent = next(
            p for p in preferred["contexts"]["white"]["parents"] if not p["path"]
        )
        assert (
            preferred_parent["development"]["reason"]
            == "elected_less_new_material_after_target_tie"
        )
        assert preferred_parent["development"]["choice"] == "e2e3"
        totals = {
            item["uci"]: item["distance"]["counts"]["new_edges"]
            + item["distance"]["counts"]["revised_edges"]
            for item in preferred_parent["items"]
        }
        assert totals["e2e3"] < totals["g1f3"]
        assert preferred["decision_binding"] != tied["decision_binding"]

        # Only the selector metadata is varied here; the source witnesses remain the real fixture.
        from chess_coach.opening_context_development_decision import decide

        priority_case = deepcopy(preferred_parent["development"])
        priority_case["eligible"] = []
        for move, priority in (("e2e3", 0), ("g1f3", 1)):
            candidate = priority_case["candidates"][move]
            for index in candidate["selected_indices"]:
                candidate["targets"][index]["priority"] = priority
        priority_result = decide(priority_case, preferred_parent, None)
        assert priority_result["reason"] == "higher_qualified_target_priority"
        assert priority_result["choice"] == "e2e3"
        assert set(priority_result["eligible"]) == {"e2e3", "g1f3"}

        with patch.context() as actual_read:
            for target in (
                "chess_coach.opening_public_proof.evaluate",
                "chess_coach.opening_public_proof_window.evaluate",
                "chess_coach.opening_context_fork_prepare.evaluate",
                "chess_coach.style_report.style_report",
            ):
                actual_read.setattr(
                    target, lambda *_a, **_k: pytest.fail("proof or style work on read")
                )
            with redirect_stdout(io.StringIO()) as out:
                patch.setattr(
                    sys,
                    "argv",
                    [
                        "chess-coach",
                        "--db",
                        str(path),
                        "repertoire",
                        "--learner",
                        "learner",
                        "--unfamiliar-contexts",
                        "--prefer-less-new-material",
                        "--project-root",
                        str(root),
                    ],
                )
                cli.main()
            preferred_cli = json.loads(out.getvalue())
            cli_parent = next(
                p for p in preferred_cli["contexts"]["white"]["parents"] if not p["path"]
            )
            assert cli_parent["fit"]["winner"] == "g1f3"
            assert cli_parent["development"]["choice"] == "e2e3"
            assert (
                cli_parent["development"]["reason"] == "elected_less_new_material_after_target_tie"
            )
            assert set(cli_parent["development"]["tied"]) == {"e2e3", "g1f3"}
            preferred_page = ranked_client.get(
                "/repertoire/unfamiliar",
                query_string={"contexts": "1", "prefer_less_new_material": "1"},
                base_url="https://coach.invalid",
                headers=ranked_headers,
            )
            assert preferred_page.status_code == 200
            assert b"Conditional early-center opportunity fit favors g1f3" in preferred_page.data
            assert b"The checked opportunities tie on target priority" in preferred_page.data
            assert b"material favors e2e3" in preferred_page.data
            default_page = ranked_client.get(
                "/repertoire/unfamiliar",
                query_string={"contexts": "1"},
                base_url="https://coach.invalid",
                headers=ranked_headers,
            )
            assert (
                default_page.status_code == 200 and b"Open this ranked course" in default_page.data
            )
        assert (
            db.connection.total_changes,
            hashlib.sha256(path.read_bytes()).hexdigest(),
        ) == before_preference

        # Render incompatible metadata only to check that the old fork-course actions stay withheld.
        from flask import render_template

        from chess_coach.opening_context_display import decorate

        for reason, kind, games in (
            ("higher_qualified_target_priority", "fork", 2),
            ("individual_target_only", "referenced_public_example", 2),
            ("individual_target_only", "fork", 1),
        ):
            display = deepcopy(preferred)
            display["preference"] = None
            white = display["contexts"]["white"]
            visible = next(p for p in white["parents"] if not p["path"])
            white["parents"] = [visible]
            display["contexts"] = {"white": white}
            value = visible["development"]
            value["reason"], value["choice"] = reason, "e2e3"
            value["witnesses"]["e2e3"]["kind"] = kind
            value["owned"]["games"] = games
            decorate(display)
            with app.test_request_context("/repertoire/unfamiliar?contexts=1"):
                rendered = render_template("opening_contexts.html", report=display)
            assert "Ranked course and fork-practice actions are unavailable" in rendered
            assert "Open this ranked course" not in rendered
            assert "Consider related fork practice" not in rendered

        from chess_coach.opening_context_cli import report as context_report

        assert (
            context_report(root, "learner", path, choice=choice, preference="less_new_material")[
                "status"
            ]
            == "unavailable"
        )
        with patch.context() as no_proof:
            no_proof.setattr(
                public_fork_candidate, "fork_proof", lambda *_a, **_k: pytest.fail("proof on GET")
            )
            tie_page = ranked_client.get(
                "/repertoire/unfamiliar",
                query_string={"ranked": "1", "choice": token(high_item["selection"])},
                base_url="https://coach.invalid",
                headers=ranked_headers,
            )
        assert tie_page.status_code == 200
        assert b"developmental examples do not distinguish" in tie_page.data
        review_evidence(db, evidence_ids[0], decision="revoke", actor="anonymous reviewer")
        revoked = inventory(db, root, "learner")
        revoked_parent = next(p for p in revoked["contexts"]["white"]["parents"] if not p["path"])
        assert revoked_parent["development"]["reason"] == "candidate_target_unavailable"
        assert revoked_parent["development"]["owned"]["excluded"]["review rejected or revoked"] == 1
        stale_course = ranked_client.get(
            "/repertoire/unfamiliar",
            query_string={"ranked": "1", "choice": choice},
            base_url="https://coach.invalid",
            headers=ranked_headers,
        )
        assert stale_course.status_code == 409
        stale_teaching = ranked_client.get(
            "/repertoire/unfamiliar",
            query_string={"ranked": "1", "choice": choice, "teaching": "1"},
            base_url="https://coach.invalid",
            headers=ranked_headers,
        )
        assert stale_teaching.status_code == 409
        patch.setattr(
            sys,
            "argv",
            [
                "chess-coach",
                "--db",
                str(path),
                "repertoire",
                "--learner",
                "learner",
                "--context-course",
                choice,
                "--project-root",
                str(root),
            ],
        )
        with redirect_stdout(io.StringIO()) as out:
            cli.main()
        assert json.loads(out.getvalue())["status"] == "unavailable"
        review_evidence(db, evidence_ids[0], decision="accept", actor="anonymous reviewer")
        scores["e2e3"] = 99
        low_item = next(item for item in parent["items"] if item["uci"] == "e2e3")
        assert (
            prepare(db, root, "learner", token(low_item["selection"]), str(fake_engine))["status"]
            == "materially_worse"
        )
        excluded = inventory(db, root, "learner")
        parent = next(p for p in excluded["contexts"]["white"]["parents"] if not p["path"])
        assert parent["fit"]["reason"] == "fewer_than_two_admitted"
        assert parent["fit"]["choices"]["e2e3"] == "materially_worse"
        assert parent["fit"]["choices"]["g1f3"] == "admitted"
        assert parent["development"]["status"] == "withheld"
        assert not parent["development"]["eligible"]
        assert "e2e3" in parent["development"]["rejected"]
        assert {"move": "g1f3", "reason": "not_assessed"} in parent["development"]["unknown"]
        changed_course = ranked_client.get(
            "/repertoire/unfamiliar",
            query_string={"ranked": "1", "choice": choice},
            base_url="https://coach.invalid",
            headers=ranked_headers,
        )
        assert changed_course.status_code == 409
        fake_engine.write_text("#!/bin/sh\nexit 1\n")
        stale = inventory(db, root, "learner")
        parent = next(p for p in stale["contexts"]["white"]["parents"] if not p["path"])
        assert set(parent["fit"]["choices"].values()) == {"stale"}
        assert not parent["development"]["eligible"]
        assert {item["reason"] for item in parent["development"]["unknown"]} == {"stale"}
        fake_engine.write_text("#!/bin/sh\nexit 0\n")
        del scores["e2e3"]
        del scores["b2b3"]
    db.close()


def _unfamiliar_public_fork_workflow(tmp_path, monkeypatch):
    """One original public game yields a bounded material proof, then becomes stale."""
    import hashlib
    import io
    import json
    import sqlite3
    import sys
    from contextlib import redirect_stdout

    import chess.engine

    import chess_coach.opening_public_fork_candidate as fork_candidate
    import chess_coach.opening_reference_source as reference_source
    from chess_coach import cli
    from chess_coach.fact_fingerprint import canonical, digest
    from chess_coach.opening_context_choice import select, token
    from chess_coach.opening_context_fork_binding import key, legacy_key
    from chess_coach.opening_context_fork_read import lookup
    from chess_coach.opening_context_inventory import inventory
    from chess_coach.opening_profile_index import INDEX_NAME, build
    from chess_coach.opening_public_proof_files import ATTEMPTS, _path
    from chess_coach.opening_snapshot import import_snapshot
    from chess_coach.ops_opening_context_fork import main as prepare_cli

    root = tmp_path / "fork-project"
    planning = root / ".runtime" / "planning"
    data = root / ".runtime" / "data"
    planning.mkdir(parents=True, mode=0o700)
    data.mkdir(mode=0o700)
    archive = planning / reference_source.SOURCE_NAME
    archive.write_bytes(b"anonymous fork source")
    source = game(
        "Public Fixture",
        "Opponent Fixture",
        "1. e4 e5 2. Nf3 g5 3. Nxe5 d5 4. Bb5+ Qd7 5. exd5 Qxb5 "
        "6. Nxf7 Kxf7 7. h3 Qxd5 8. b3 Qxb3 9. axb3 Bxh3 10. d3 Nc6",
    )
    with monkeypatch.context() as patch:
        patch.setattr(reference_source, "SOURCE_BYTES", len(archive.read_bytes()))
        patch.setattr(
            reference_source, "SOURCE_SHA256", hashlib.sha256(archive.read_bytes()).hexdigest()
        )
        patch.setattr(reference_source, "_decode", lambda file: (source.encode(), False))
        assert build(root, "learner")["accepted"] == 1

    path = data / "fork.sqlite"
    db = Database(path)
    db.initialize()
    import_snapshot(db)
    ingest_pgn(db, game("Learner", "Other", "1. d4 d5 2. c4 e6", "*", second=1))
    db.connection.commit()
    report = inventory(db, root, "learner")
    parent = next(p for p in report["contexts"]["white"]["parents"] if not p["path"])
    item = next(item for item in parent["items"] if item["uci"] == "e2e4")
    assert item["public_fork"]["status"] == "unmeasured"
    choice = token(item["selection"])
    with monkeypatch.context() as patch:
        patch.setenv("CHESS_DB", str(path))
        patch.setenv("CHESS_SUBJECT", "learner")
        patch.delenv("CHESS_SCHEMA_COMPAT", raising=False)
        patch.setattr(
            sys,
            "argv",
            ["opening-context-fork", "--project-root", str(root), "--selection", choice],
        )
        before = db.connection.total_changes
        database_hash = hashlib.sha256(path.read_bytes()).hexdigest()
        with redirect_stdout(io.StringIO()) as out:
            prepare_cli()
        payload = json.loads(out.getvalue())
        coverage, identity = payload["coverage"], payload["binding"]
        result = coverage["result"]
        assert coverage["status"] == "checked" and coverage["selected"] == 1
        assert result["example"]["kind"] == "material"
        example = result["example"]
        assert example["ply"] == 19 and example["candidate_san"] == "Qh5+"
        assert example["proof"]["legal_replies"] == len(example["proof"]["branches"]) > 0
        assert all(branch["reply"] and branch["capture"] for branch in example["proof"]["branches"])
        assert coverage["proofs"] <= identity["policy"]["proofs_per_branch"]
        assert result["roots"] <= identity["policy"]["roots_per_game"]
        assert result["incomplete"] and result["limit"] == "roots"
        assert identity["source"]["history"] == item["source"]["source_history"]
        index = planning / INDEX_NAME
        assert identity["source"]["index_sha256"] == hashlib.sha256(index.read_bytes()).hexdigest()
        with sqlite3.connect(index.as_uri() + "?mode=ro&immutable=1", uri=True) as public:
            rows = public.execute(
                "SELECT ply,parent,uci,san FROM moves WHERE game_id=? AND ply<? ORDER BY ply",
                (identity["source"]["record"], example["ply"]),
            ).fetchall()
        assert example["history_sha256"] == digest(canonical(rows))
        artifact = next(planning.glob("opening-public-proof-*.json"))
        old_hash = hashlib.sha256(artifact.read_bytes()).hexdigest()
        assert artifact.stat().st_mode & 0o777 == 0o400

        patch.setattr(
            fork_candidate, "fork_proof", lambda *_a, **_k: pytest.fail("fork proof on GET")
        )
        patch.setattr(
            chess.engine.SimpleEngine, "popen_uci", lambda *_a, **_k: pytest.fail("engine on GET")
        )
        patch.setattr(
            "chess_coach.web_tactical_exposure.record",
            lambda *_a, **_k: pytest.fail("learning exposure on GET"),
        )
        current = inventory(db, root, "learner")
        shown = next(
            x
            for group in current["contexts"].values()
            for p in group["parents"]
            for x in p["items"]
            if x["selection"] == item["selection"]
        )
        assert shown["public_fork"]["binding"] == identity
        assert shown["public_fork"]["coverage"] == coverage
        mismatch = {
            **item,
            "source": {
                **item["source"],
                "profile": {**item["source"]["profile"], "license": "synthetic mismatch"},
            },
        }
        assert key(mismatch["selection"]) == key(item["selection"])
        assert lookup(root, "learner", item)["status"] == "prepared"
        assert lookup(root, "learner", mismatch)["status"] == "stale"
        with redirect_stdout(io.StringIO()) as out:
            patch.setattr(
                sys,
                "argv",
                [
                    "chess-coach",
                    "--db",
                    str(path),
                    "repertoire",
                    "--learner",
                    "learner",
                    "--unfamiliar-contexts",
                    "--project-root",
                    str(root),
                ],
            )
            cli.main()
        cli_report = json.loads(out.getvalue())
        cli_item = next(
            x
            for group in cli_report["contexts"].values()
            for p in group["parents"]
            for x in p["items"]
            if x["selection"] == item["selection"]
        )
        assert cli_item["public_fork"]["binding"] == identity
        assert cli_item["public_fork"]["binding_sha256"] == payload["binding_sha256"]
        assert cli_item["public_fork"]["coverage"] == coverage
        app = create_app(
            db_path=path,
            project_root=root,
            subject="learner",
            actor="fixture",
            corpus="test",
            login="login",
            origin="https://coach.invalid",
        )
        client = app.test_client()
        response = client.get(
            "/repertoire/unfamiliar?contexts=1&choice=" + choice,
            base_url="https://coach.invalid",
            headers={"Tailscale-User-Login": "login"},
        )
        assert response.status_code == 200 and b"Qh5+" in response.data
        assert payload["binding_sha256"].encode() in response.data
        assert identity["source"]["index_sha256"].encode() in response.data
        assert example["history_sha256"].encode() in response.data
        assert db.connection.total_changes == before
        assert hashlib.sha256(path.read_bytes()).hexdigest() == database_hash

        ingest_pgn(db, game("Learner", "Another", "1. d4 Nf6 2. c4 e6", "*", second=2))
        db.connection.commit()
        changed = inventory(db, root, "learner")
        changed_parent = next(p for p in changed["contexts"]["white"]["parents"] if not p["path"])
        changed_item = next(x for x in changed_parent["items"] if x["uci"] == "e2e4")
        old_selection, new_selection = item["selection"], changed_item["selection"]
        assert old_selection["sample_identity"] != new_selection["sample_identity"]
        assert token(new_selection) != choice
        assert key(old_selection) != key(new_selection)
        with pytest.raises(ValueError, match="opening selection changed"):
            select(changed, choice)
        for binding in (key(new_selection), legacy_key(new_selection)):
            for attempt in range(ATTEMPTS):
                slot = _path(planning, binding, attempt)
                assert not slot.exists() and not slot.is_symlink()
        assert changed_item["public_fork"]["status"] == "unmeasured"
        assert hashlib.sha256(artifact.read_bytes()).hexdigest() == old_hash
        retained = json.loads(artifact.read_text())
        assert retained["binding"] == key(old_selection)
        assert retained["payload"]["binding"] == identity
        assert retained["payload"]["binding_sha256"] == payload["binding_sha256"]
        assert retained["payload"]["coverage"] == coverage
    db.close()
