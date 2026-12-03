"""Keep forcing-response witnesses on their actual shared source context."""

from .opening_integrated_forcing_context import context


def _key(value):
    if isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value):
        return value
    return None


def _links(categories):
    return {
        name: {"context": _key(item.get("context")), "uci": item.get("uci")}
        for name, item in categories.items()
        if isinstance(item, dict) and _key(item.get("context")) is not None
    }


def contexts(value):
    categories, source = value.get("categories", {}), value.get("contexts", {})
    if not isinstance(categories, dict) or not isinstance(source, dict):
        return {}
    links = _links(categories)
    selected = {name: _key(value.get(name)) for name in ("single", "example")}
    keys = {item["context"] for item in links.values()}
    for key in selected.values():
        if key is not None:
            keys.add(key)
    return {
        "categories": links,
        "contexts": _summaries(source, keys),
        "single": selected["single"],
        "example": selected["example"],
    }


def _summaries(source, keys):
    result = {}
    for key in keys:
        item = context(source.get(key))
        if item is not None:
            result[key] = item
    return result
