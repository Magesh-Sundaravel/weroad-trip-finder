"""Turn an args model into the wire schema and its errors into tool errors."""

from typing import Any

from pydantic import BaseModel, ValidationError

_NULL = {"type": "null"}
_DROPPED = ("title", "default")
# Singular names for the "Unknown <noun>: <value>" reason.
_NOUNS = {
    "destinations": "destination",
    "destination": "destination",
    "continents": "continent",
    "travel_types": "travel type",
}
# Fields whose unknown value gets this hint instead of a list of options.
_HINTS = {"trip_id": "Use an id from a search result"}


def _inline(node: Any, defs: dict[str, Any]) -> Any:
    if isinstance(node, list):
        return [_inline(n, defs) for n in node]
    if not isinstance(node, dict):
        return node
    if "$ref" in node:
        target = defs[node["$ref"].rsplit("/", 1)[-1]]
        node = {**target, **{k: v for k, v in node.items() if k != "$ref"}}
    any_of = node.get("anyOf")
    if isinstance(any_of, list) and len(any_of) == 2 and _NULL in any_of:
        inner = _inline(next(x for x in any_of if x != _NULL), defs)
        node = {**inner, **{k: v for k, v in node.items() if k != "anyOf"}}
        node["type"] = [inner["type"], "null"]
        if "enum" in node:
            node["enum"] = [*node["enum"], None]
    out: dict[str, Any] = {}
    for key, value in node.items():
        if key in _DROPPED:
            continue
        if key == "properties":
            out[key] = {name: _inline(sub, defs) for name, sub in value.items()}
        else:
            out[key] = _inline(value, defs)
    return out


def wire_schema(model: type[BaseModel]) -> tuple[str, dict[str, Any]]:
    """Return the tool description and input schema for an args model.

    The class docstring is the description. The schema has `$defs` inlined,
    no `title` or `default`, `anyOf[X, null]` collapsed to `type: [X, "null"]`
    and no root description (it is sent as the tool description).

    Args:
        model: The args model.

    Returns:
        The description and the JSON schema for the API's `input_schema`.
    """
    raw = model.model_json_schema()
    defs = raw.pop("$defs", {})
    # A wrapped docstring is one paragraph; its line breaks are not content.
    description = " ".join(raw.pop("description", "").split())
    return description, _inline(raw, defs)


def _node(schema: dict[str, Any], path: list[str]) -> dict[str, Any]:
    node = schema
    for part in path:
        node = node["properties"][part]
    return node


def _path(schema: dict[str, Any], loc: tuple[Any, ...]) -> list[str]:
    """Return the schema fields in an error location.

    Drops list indexes and the labels Pydantic adds for union members.
    """
    names: list[str] = []
    node = schema
    for part in loc:
        if isinstance(part, str) and part in node.get("properties", {}):
            names.append(part)
            node = node["properties"][part]
    return names


def _options(node: dict[str, Any]) -> str:
    values = node.get("items", node)["enum"]
    return ", ".join(str(v) for v in values if v is not None)


def _clause(err: Any, schema: dict[str, Any]) -> tuple[str, bool]:
    """Return one problem's text and whether it names the field itself.

    A clause that names the field is a generic one: `describe_errors` marks
    the message `Invalid arguments.` if there is any. The others are
    self-explanatory, with the options listed.
    """
    kind = err["type"]
    if kind == "extra_forbidden":
        parent = _path(schema, err["loc"][:-1])
        names = [*parent, err["loc"][-1]]
        options = ", ".join(sorted(_node(schema, parent)["properties"]))
        if parent and parent[-1] == "moods":
            return f"Unknown mood: {names[-1]}. Valid: {options}", False
        if parent:
            where = "Unknown field in " + ".".join(parent)
            return f"{where}: {names[-1]}. Valid: {options}", False
        return f"Unknown field: {names[-1]}. Valid: {options}", False
    names = _path(schema, err["loc"])
    if kind == "literal_error":
        field = names[-1]
        if field in _HINTS:
            return f"Unknown {field}: {err['input']}. {_HINTS[field]}.", False
        options = _options(_node(schema, names))
        if field == "clear":
            return f"Unknown field in clear: {err['input']}. Valid: {options}", False
        if "moods" in names:
            return f"Unknown mood level: {err['input']}. Valid: {options}", False
        if field in _NOUNS:
            return f"Unknown {_NOUNS[field]}: {err['input']}. Valid: {options}", False
    if kind == "model_type" and names[-1] == "moods":
        any_mood = next(iter(_node(schema, names)["properties"].values()))
        levels = _options(any_mood)
        return f"set.moods must map a mood to a level. Valid: {levels}", False
    reason = "Input should be an object" if kind == "model_type" else err["msg"]
    return f"{'.'.join(names) or 'arguments'}: {reason}", True


def describe_errors(exc: ValidationError, schema: dict[str, Any]) -> str:
    """Return the problems of a failed validation as a short tool error.

    Unknown values read as `Unknown <noun>: <value>. Valid: <options>`; other
    problems as `Invalid arguments. <field>: <reason>`.

    Args:
        exc: The failed validation.
        schema: The tool's wire schema, which lists the fields of each object.

    Returns:
        A short message for the model; one clause per problem.
    """
    # A field that also accepts an unlisted null reports "should be None" too.
    errors = [e for e in exc.errors() if e["type"] != "none_required"]
    clauses = [_clause(err, schema) for err in errors]
    text = "; ".join(clause for clause, _ in clauses)
    return "Invalid arguments. " + text if any(g for _, g in clauses) else text
