"""Fingerprint requested purpose work and its configured engines."""

import json


def requests_for(source, key, requests):
    engines = set()
    for request in sorted(requests):
        rows = source.query(
            "purpose-request",
            """SELECT id,game_id,position_id,learner_key,purpose,policy_version,source_fingerprint,
            config_json,request_fingerprint,status,attempt_count,created_at
            FROM purpose_analysis_requests WHERE id=? AND learner_key=?""",
            (request, key),
        )
        if rows:
            try:
                config = json.loads(rows[0][7])
                if isinstance(config, dict) and isinstance(config.get("engine_path"), str):
                    engines.add(config["engine_path"])
            except (TypeError, ValueError):
                pass
        source.query(
            "purpose-attempts",
            """SELECT id,request_id,attempt_number,status,detail,result_json,created_at
            FROM purpose_analysis_attempts WHERE request_id=? ORDER BY attempt_number LIMIT 3""",
            (request,),
        )
    return engines
