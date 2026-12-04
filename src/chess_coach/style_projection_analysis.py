"""Fingerprint source selections, current jobs and bounded analysis inputs."""


def _selection(source, game, key):
    current = source.query(
        "selection-current",
        "SELECT selection_id FROM deep_selection_current WHERE game_id=? AND learner_key=?",
        (game, key),
    )
    source.query(
        "selection-history",
        """SELECT id,created_at FROM deep_selection_runs
        WHERE game_id=? AND learner_key=? ORDER BY id DESC LIMIT 100""",
        (game, key),
    )
    if not current:
        return set()
    selection = current[0][0]
    source.query(
        "selection-run",
        """SELECT id,game_id,learner_key,cheap_run_id,selector_version,input_fingerprint,
        selection_fingerprint,config_json,coverage_json,created_at
        FROM deep_selection_runs WHERE id=? AND game_id=? AND learner_key=?""",
        (selection, game, key),
    )
    rows = source.query(
        "selection-items",
        """SELECT i.selection_id,i.position_id,i.rank,i.allocation,i.reasons_json,p.ply,
        c.job_id,j.status FROM deep_selection_items i JOIN positions p ON p.id=i.position_id
        LEFT JOIN deep_analysis_current c ON c.selection_id=i.selection_id
        AND c.position_id=i.position_id LEFT JOIN deep_analysis_jobs j ON j.id=c.job_id
        WHERE i.selection_id=? ORDER BY i.rank LIMIT 50001""",
        (selection,),
    )
    return {row[1] for row in rows}


def _stage(source, game):
    rows = source.query(
        "analysis-stage",
        """SELECT game_id,stage,input_hash,status,detail,output_id,output_hash,generation,updated_at
        FROM pipeline_stages WHERE game_id=? AND stage='analysis'""",
        (game,),
    )
    return {rows[0][5]} if rows and rows[0][5] is not None else set()


def _job(source, position, key):
    rows = source.query(
        "deep-current",
        """SELECT j.id,j.selection_id,j.position_id,j.config_fingerprint,j.config_json,j.status,
        j.created_at,j.updated_at,s.game_id FROM deep_analysis_current c
        JOIN deep_analysis_jobs j ON j.id=c.job_id JOIN deep_selection_runs s ON s.id=j.selection_id
        JOIN deep_selection_current sc ON sc.selection_id=s.id
        WHERE c.position_id=? AND s.learner_key=? ORDER BY j.id DESC LIMIT 1""",
        (position, key),
    )
    if not rows:
        return set()
    attempts = source.query(
        "deep-attempt",
        """SELECT id,job_id,attempt_number,status,detail,comparison,analysis_run_id,
        best_work_json,played_work_json,started_at,finished_at
        FROM deep_analysis_attempts WHERE job_id=? ORDER BY attempt_number DESC LIMIT 1""",
        (rows[0][0],),
    )
    if not attempts:
        return set()
    source.query(
        "deep-alternatives",
        """SELECT attempt_id,rank,line_json FROM deep_analysis_alternatives
        WHERE attempt_id=? ORDER BY rank LIMIT 50001""",
        (attempts[0][0],),
    )
    return {attempts[0][6]} if attempts[0][6] is not None else set()


def _run(source, run):
    source.query("analysis-existence", "SELECT id,game_id FROM analysis_runs WHERE id=?", (run,))
    links = source.query(
        "analysis-provenance-link",
        "SELECT run_id,provenance_id FROM analysis_run_provenance WHERE run_id=?",
        (run,),
    )
    if links:
        source.query(
            "analysis-provenance",
            """SELECT id,fingerprint,config_json,nnue,compatibility_json
            FROM analysis_provenance WHERE id=?""",
            (links[0][1],),
        )
    source.query(
        "analysis-run",
        """SELECT id,game_id,engine,engine_version,config_json,binary_path,binary_version,nnue,
        compatibility_json,created_at FROM analysis_runs_read WHERE id=?""",
        (run,),
    )
    source.query(
        "analysis-lines",
        """SELECT id,run_id,position_id,role,semantics,decision_fen,score_pov,root_move,
        score_kind,score_value,score_bound,wdl_json,pv,nodes,depth,seldepth,time_seconds
        FROM decision_analysis_lines WHERE run_id=? ORDER BY position_id,role LIMIT 50001""",
        (run,),
    )
    source.query(
        "engine-outputs",
        """SELECT id,run_id,position_id,score_cp,wdl_json,best_move,played_move,multipv,pv,
        nodes,depth,decision_fen,score_pov FROM engine_outputs
        WHERE run_id=? ORDER BY position_id,id LIMIT 50001""",
        (run,),
    )


def analysis(source, games, key, extra_positions):
    positions = set(extra_positions)
    runs = set()
    for game in games:
        positions.update(_selection(source, game, key))
        runs.update(_stage(source, game))
    for position in sorted(positions):
        runs.update(_job(source, position, key))
    for run in sorted(runs):
        _run(source, run)
    return positions, runs
