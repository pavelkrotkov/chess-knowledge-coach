"""The CLI and private browser share one truthful capability snapshot."""

import html
import json
import sys

from chess_coach.capabilities import capability_report
from chess_coach.cli import main
from chess_coach.web import create_app


def test_cli_and_private_browser_report_the_same_registry(tmp_path, monkeypatch, capsys):
    db_path = tmp_path / "unused.sqlite"
    monkeypatch.setattr(sys, "argv", ["chess-coach", "--db", str(db_path), "capabilities"])
    main()
    report = json.loads(capsys.readouterr().out)
    assert report == capability_report()
    assert report["version"] == "1.109.0"
    _scope(report["capabilities"])
    assert not db_path.exists()

    # Rendering must stay read-only even when the configured DB is absent.
    _parity(report, _page(db_path))
    assert not db_path.exists()


def _page(db_path):
    app = create_app(
        db_path=db_path,
        subject="learner",
        actor="operator",
        corpus="fixture-v1",
        login="fixture-login",
        origin="https://coach.invalid",
    )
    app.testing = True
    client = app.test_client()
    assert client.get("/capabilities", base_url="https://coach.invalid").status_code == 403
    response = client.get(
        "/capabilities",
        base_url="https://coach.invalid",
        headers={"Tailscale-User-Login": "fixture-login"},
    )
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    return response.get_data(as_text=True)


def _parity(report, page):
    assert report["version"] in page
    # Match each description to its own heading and status. A phrase
    # elsewhere on the page cannot satisfy a missing capability.
    sections = page.split("<section>")[1:]
    for item, section in zip(report["capabilities"], sections, strict=True):
        section = section.split("</section>", 1)[0]
        assert html.escape(item["name"]) in section
        assert html.escape(item["details"]) in section
        assert f"<strong>{item['status']}</strong>" in section


def _scope(items):
    entries = {item["id"]: item for item in items}
    assert len(entries) == len(items)

    def expect(key, status, *phrases):
        entry = entries[key]
        assert entry["status"] == status
        for phrase in phrases:
            assert phrase in entry["details"], (key, phrase)

    # Older observation-only exercises must keep their existing status.
    expect("related_backrank_attack", "observation-only")
    expect("related_pin_execution", "observation-only")
    expect(
        "fork_defense",
        "observation-only",
        "noncapturing knight forks may qualify for mastery after review and current source checks",
        "from your own game",
        "practice a quiet defense against the anchored knight fork",
        "Unreviewed evidence is provisional",
        "supplied lines illustrate possible defenses",
        "Later play remains unknown",
        "unresolved counterplay stay ungraded",
    )
    expect(
        "adaptive_curriculum",
        "planned",
        "Playing a missed fork and preventing a pre-existing knight fork are separate exercises",
        "schedule an anchored knight-fork defense",
        "rechecking a qualifying position from your own game",
        "Resume an open attempt or check pending verification",
        "verified, unassisted defense earns one grade per scheduled attempt",
        "daily plan offers the review when due",
        "Assisted attempts receive no grade",
        "does not establish mastery",
        "difficulty adaptation remain planned",
    )
    expect(
        "related_fork_execution",
        "supported",
        "This exercise excludes prevention and later forks",
        "Supplied lines do not prove every defense",
    )
    expect(
        "private_course_publication",
        "supported",
        "operator can prepare five annotated chapters",
        "separately versioned tactical course has a variable chapter count",
        "its own publication receipt to verify",
    )
    for item in items:
        assert "fork-defense practice is unsupported" not in item["details"].lower()
        assert (
            "fork prevention and later-timing forks remain unsupported"
            not in item["details"].lower()
        )
