"""Turn an args model into the wire schema and its errors into tool errors."""

from typing import Any

from pydantic import BaseModel, ValidationError, WrapValidator


def _pass_none(value: Any, handler: Any) -> Any:
    return None if value is None else handler(value)


# Accepts an explicit null without showing it in the schema or in errors.
NULL_OK = WrapValidator(_pass_none)

_NULL = {"type": "null"}
_DROPPED = ("title", "default")
# Singular names for the "Unknown <noun>: <value>" reason.
_NOUNS = {
    "destinations": "destination",
    "continents": "continent",
    "travel_types": "travel type",
    "clear": "field to clear",
}


def _clean(node: Any, defs: dict[str, Any]) -> Any:
    if isinstance(node, list):
        return [_clean(n, defs) for n in node]
    if not isinstance(node, dict):
        return node
    if "$ref" in node:
        target = defs[node["$ref"].rsplit("/", 1)[-1]]
        node = {**target, **{k: v for k, v in node.items() if k != "$ref"}}
    any_of = node.get("anyOf")
    if isinstance(any_of, list) and len(any_of) == 2 and _NULL in any_of:
        inner = _clean(next(x for x in any_of if x != _NULL), defs)
        node = {**inner, **{k: v for k, v in node.items() if k != "anyOf"}}
        node["type"] = [inner["type"], "null"]
        if "enum" in node:
            node["enum"] = [*node["enum"], None]
    out: dict[str, Any] = {}
    for key, value in node.items():
        if key in _DROPPED:
            continue
        if key == "properties":
            out[key] = {name: _clean(sub, defs) for name, sub in value.items()}
        else:
            out[key] = _clean(value, defs)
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
    return description, _clean(raw, defs)


def _node(schema: dict[str, Any], path: list[str]) -> dict[str, Any]:
    node = schema
    for part in path:
        node = node["properties"][part]
    return node


def describe_errors(exc: ValidationError, schema: dict[str, Any]) -> str:
    """Return `Invalid arguments. <field>: <reason>. Valid: <options>`.

    Args:
        exc: The failed validation.
        schema: The tool's wire schema, which lists the fields of each object.

    Returns:
        A short message for the model; one clause per problem.
    """
    parts = []
    for err in exc.errors():
        loc = err["loc"]
        names = [p for p in loc if isinstance(p, str)]
        field = ".".join(names) or "arguments"
        valid = None
        if err["type"] == "extra_forbidden":
            parent = names[:-1]
            if parent and parent[-1] == "moods":
                reason = f"Unknown mood: {names[-1]}"
            elif parent:
                reason = f"Unknown field in {'.'.join(parent)}: {names[-1]}"
            else:
                reason = f"Unknown field: {names[-1]}"
            valid = ", ".join(sorted(_node(schema, parent)["properties"]))
        elif err["type"] == "literal_error":
            noun = (
                "mood level" if "moods" in names else _NOUNS.get(names[-1], names[-1])
            )
            reason = f"Unknown {noun}: {err['input']}"
            valid = err["ctx"]["expected"]
        else:
            reason = err["msg"]
        parts.append(f"{field}: {reason}" + (f". Valid: {valid}" if valid else ""))
    return "Invalid arguments. " + "; ".join(parts)
