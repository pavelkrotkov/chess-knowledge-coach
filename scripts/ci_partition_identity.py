"""Validate native JUnit cases against the complete CI collection."""

import json
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

PROPERTY = "ci_exact_nodeid"


def check_collection(expected):
    if (
        not isinstance(expected, list)
        or not 1 <= len(expected) <= 200
        or len(set(expected)) != len(expected)
    ):
        raise ValueError("Invalid collection manifest")
    return expected


def _identity(case):
    (prop,) = case.findall("./properties/property[@name='ci_exact_nodeid']")
    value = prop.attrib["value"]
    if not value:
        raise ValueError("Empty CI node identity")
    return value


def validate(expected, xml):
    check_collection(expected)
    root = ET.fromstring(xml)
    if root.find(".//failure") is not None or root.find(".//error") is not None:
        raise ValueError("JUnit contains a failure or error")
    cases = list(root.iter("testcase"))
    if Counter(map(_identity, cases)) != Counter(expected):
        raise ValueError("Completed case identities differ from collection")
    skipped = sum(case.find("skipped") is not None for case in cases)
    return len(expected), len(cases) - skipped, skipped


if __name__ == "__main__":
    expected = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    collected, passed, skipped = validate(expected, Path(sys.argv[2]).read_bytes())
    print(f"CI_XDIST_COUNTS_V1 collected={collected} passed={passed} skipped={skipped}")
