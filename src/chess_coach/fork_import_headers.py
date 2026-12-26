"""Keep every provider claim seen by the same PGN parser as ingestion."""

import io
import re
from urllib.parse import urlsplit

import chess.pgn

# Lichess player links append four characters to the case-sensitive game ID.
# An incomplete token is never a new identity or a prefix match.
TOKEN = re.compile(r"([a-zA-Z0-9]{8})(?:[a-zA-Z0-9]{4})?")
PATH = re.compile(r"/([^/]+)(?:/(?:white|black))?/?")
AUTHORITY = re.compile(r"(?:www\.)?lichess\.org\.?(?::[0-9]+)?", re.ASCII | re.IGNORECASE)
CONTROL = re.compile(r"[\x00-\x1f\x7f]")
HEADER_LIMIT = 16384


def token(value):
    match = TOKEN.fullmatch(value)
    if not match:
        raise ValueError("uncertain game ID")
    return match[1]


def _link(value):
    url = urlsplit(value.strip())
    if not AUTHORITY.fullmatch(url.netloc):
        if "lichess.org" in url.netloc.lower() or "lichess.org" in value.lower():
            raise ValueError("ambiguous game link")
        return None
    # Checking hostname alone ignores userinfo and malformed ports. The
    # port property validates the numeric range, but accepts an empty port.
    if url.port == 0 or CONTROL.search(value):
        raise ValueError("invalid game authority")
    match = PATH.fullmatch(url.path)
    if not match or url.scheme not in {"https", "http"}:
        raise ValueError("unsupported game link")
    return token(match[1])


def _claim(tagname, tagvalue):
    name = tagname.lower()
    if name == "gameid":
        return token(tagvalue)
    if name in {"site", "link"}:
        return _link(tagvalue)
    return None


class _HeaderInput(io.StringIO):
    complete = False

    def readline(self, size=-1):
        # The parser accepts blank lines between tags. Reject a request
        # past the prefix while still reading headers, but allow a long
        # movetext line to run to the end of the prefix.
        if not self.complete and self.tell() > HEADER_LIMIT:
            raise ValueError("game headers exceed limit")
        return super().readline(size)


class _Reader(chess.pgn.HeadersBuilder):
    def __init__(self, raw):
        super().__init__()
        self.stream = _HeaderInput(raw)
        self.ids = set()

    def visit_header(self, tagname, tagvalue):
        # HeadersBuilder retains only the last value. Collect each claim
        # before that assignment, including duplicates separated by comments.
        if game := _claim(tagname, tagvalue):
            self.ids.add(game)
        super().visit_header(tagname, tagvalue)

    def end_headers(self):
        self.stream.complete = True
        return super().end_headers()


def headers(raw):
    reader = _Reader(raw)
    tags = chess.pgn.read_game(reader.stream, Visitor=lambda: reader)
    if tags is None:
        raise ValueError("invalid game headers")
    return tags, reader.ids


def local_override(record: str) -> str | None:
    """Preserve evidence that last-value serialization could erase."""
    try:
        tags, ids = headers(record[: HEADER_LIMIT + 1])
        # The final values are a subset of the claims already checked.
        # A sole ID can survive under another tag even if Site was replaced.
        if len(ids) == 1 and not any(_claim(name, value) for name, value in tags.items()):
            return record
    except ValueError:
        # Malformed claims and incomplete headers cannot establish agreement.
        # Keep the original so later bounded reads reach the same conclusion.
        return record
    return record if len(ids) > 1 else None
