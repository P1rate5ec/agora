"""A plausible body for any route, from the API's own schema, so a call is refused for who asks and not for its form."""
from __future__ import annotations

from typing import Any


def _value(schema: dict[str, Any], defs: dict[str, Any], name: str, world: Any, depth: int = 0) -> Any:
    if ref := schema.get("$ref"):
        schema = defs[ref.rsplit("/", 1)[-1]]
    for many in ("anyOf", "oneOf", "allOf"):
        if options := [s for s in schema.get(many, []) if s.get("type") != "null"]:
            return _value({**options[0], **{k: v for k, v in schema.items() if k != many}} if many == "allOf" else options[0],
                          defs, name, world, depth)
    if "enum" in schema or "const" in schema:
        return schema["const"] if "const" in schema else schema["enum"][0]
    if schema.get("type") == "object" or "properties" in schema:
        props = schema.get("properties", {})
        # Everything that is asked for, and the ids of people and groups also when they are optional.
        return {k: _value(s, defs, k, world, depth + 1) for k, s in props.items() if depth < 5
                and (k in schema.get("required", []) or k.endswith(("group_id", "user_id")))}
    kind = schema.get("type", "string")
    if kind == "array":
        return [_value(schema.get("items", {}), defs, name, world, depth + 1) for _ in range(schema.get("minItems", 0) or 1)]
    if kind in ("integer", "number"):
        low = schema.get("minimum", schema.get("exclusiveMinimum", 0) + (1 if "exclusiveMinimum" in schema else 0))
        return int(max(low, min(1, schema.get("maximum", 1))))
    if kind == "boolean":
        return True
    if name.endswith("group_id") or name == "group_ids":
        return world.group
    if name.endswith(("user_id", "member_id", "seller_id", "buyer_id")) or name == "user_ids":
        return world.owner
    given = {"date": "2030-01-02", "date-time": "2030-01-02T10:00:00+00:00", "email": "x@example.org", "uri": "https://example.org/x"}
    text = given.get(schema.get("format", ""), "A plain sentence about kelp in a tank.")
    return (text.ljust(schema.get("minLength", 0), "a"))[: schema.get("maxLength") or None]


def body_maker(app: Any):
    """(method, path template, world) -> json body, or None for routes without one or with an upload."""
    api = app.openapi()
    defs = api.get("components", {}).get("schemas", {})

    def make(method: str, path: str, world: Any) -> Any:
        op = api["paths"].get(path, {}).get(method.lower(), {})
        content = op.get("requestBody", {}).get("content", {})
        return _value(content["application/json"]["schema"], defs, "", world) if "application/json" in content else None

    return make
