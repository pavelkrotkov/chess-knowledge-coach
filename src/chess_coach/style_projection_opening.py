"""Fingerprint each relevant current opening classification and its full graph."""


def opening(source, games):
    datasets = set()
    for game in games:
        rows = source.query(
            "opening-current",
            """SELECT o.id,o.game_id,o.dataset_id,o.opening_node_id,o.confidence,o.run_id,
            o.produced_at,r.classifier_version,r.input_hash,r.output_hash,r.pipeline_generation,
            r.status,r.produced_at,r.supersedes_run_id,d.version,d.source_url,d.content_revision,
            d.imported_at,n.id,n.position_key,n.eco,n.name,n.ply
            FROM current_game_openings o JOIN opening_runs r ON r.id=o.run_id
            JOIN opening_datasets d ON d.id=o.dataset_id
            LEFT JOIN opening_nodes n ON n.id=o.opening_node_id WHERE o.game_id=?""",
            (game,),
        )
        datasets.update(row[2] for row in rows)
    graphs = {}
    for dataset in sorted(datasets):
        nodes = source.query(
            "opening-nodes",
            """SELECT id,dataset_id,position_key,eco,name,ply FROM opening_nodes
            WHERE dataset_id=? ORDER BY position_key,eco,name,ply,id LIMIT 50001""",
            (dataset,),
        )
        edges = source.query(
            "opening-edges",
            """SELECT dataset_id,parent_key,child_key,uci FROM opening_edges
            WHERE dataset_id=? ORDER BY parent_key,child_key,uci LIMIT 50001""",
            (dataset,),
        )

        graphs[dataset] = {
            "nodes": [list(row[2:]) for row in nodes],
            "edges": [list(row[1:]) for row in edges],
        }
    return graphs
