import json
from datetime import timedelta

from fastapi import APIRouter, Request

from app.deps import Booking
from app.errors import ERROR_STATUS
from app.web.routes import page

router = APIRouter(include_in_schema=False)

METHOD_ORDER = {"get": 0, "post": 1, "patch": 2, "put": 3, "delete": 4}
TAG_TITLES = {"doctors": "Doctors", "appointments": "Appointments", "patients": "Patients", "health": "Health"}


def ref_name(ref: str) -> str:
    return ref.rsplit("/", 1)[-1]


def type_of(schema: dict) -> str:
    if "$ref" in schema:
        return ref_name(schema["$ref"])
    if "anyOf" in schema:
        options = [o for o in schema["anyOf"] if o.get("type") != "null"]
        nullable = len(options) < len(schema["anyOf"])
        text = " or ".join(type_of(o) for o in options)
        return f"{text} or null" if nullable else text
    if schema.get("type") == "array":
        return f"list of {type_of(schema.get('items', {}))}"
    fmt = schema.get("format")
    if fmt in ("date-time", "date", "time", "email"):
        return {"date-time": "datetime"}.get(fmt, fmt)
    return schema.get("type", "any")


def limits(schema: dict) -> str:
    for option in schema.get("anyOf", []):
        if option.get("type") != "null":
            schema = {**option, **schema}
    parts = []
    if "minLength" in schema and "maxLength" in schema:
        parts.append(f"{schema['minLength']}–{schema['maxLength']} characters")
    elif "maxLength" in schema:
        parts.append(f"up to {schema['maxLength']} characters")
    if "exclusiveMinimum" in schema:
        floor = schema["exclusiveMinimum"]
        parts.append(f"greater than {int(floor) if float(floor).is_integer() else floor}")
    if "pattern" in schema:
        parts.append(f"matches {schema['pattern']}")
    return ", ".join(parts)


def fields(schema: dict, components: dict) -> tuple[str, list[dict]]:
    if schema.get("type") == "array":
        name, rows = fields(schema.get("items", {}), components)
        return f"list of {name}", rows
    if "$ref" not in schema:
        return type_of(schema), []
    name = ref_name(schema["$ref"])
    model = components.get(name, {})
    required = set(model.get("required", []))
    rows = [
        {
            "name": key,
            "type": type_of(prop),
            "required": key in required,
            "limits": limits(prop),
            "about": prop.get("description", ""),
        }
        for key, prop in model.get("properties", {}).items()
    ]
    return name, rows


def next_weekday(service) -> str:
    day = service.to_local(service.now).date() + timedelta(days=2)
    while day.weekday() > 4:
        day += timedelta(days=1)
    return day.isoformat()


def body_examples(day: str) -> dict:
    return {
        ("post", "/appointments"): {
            "doctor_id": 1,
            "patient_id": 1,
            "start_at": f"{day}T09:00:00+03:00",
            "reason": "Check-up",
        },
        ("patch", "/appointments/{appointment_id}/cancel"): {"reason": "Feeling better"},
        ("patch", "/appointments/{appointment_id}/reschedule"): {"start_at": f"{day}T10:30:00+03:00"},
        ("post", "/patients"): {"name": "Wanjiru Kamau", "phone": "+254712345678"},
    }


def anchor(method: str, path: str) -> str:
    return (method + path).replace("/", "-").replace("{", "").replace("}", "").strip("-")


def operations(spec: dict, base: str, day: str) -> list[dict]:
    components = spec.get("components", {}).get("schemas", {})
    examples = body_examples(day)
    groups: dict[str, list[dict]] = {}
    for path, methods in spec["paths"].items():
        for method, op in methods.items():
            params = [
                {
                    "name": p["name"],
                    "where": p["in"],
                    "type": type_of(p.get("schema", {})),
                    "required": p.get("required", False),
                    "about": p.get("description", ""),
                }
                for p in op.get("parameters", [])
            ]
            sample_path = path
            query = ""
            for p in op.get("parameters", []):
                if p["in"] == "path":
                    sample_path = sample_path.replace("{" + p["name"] + "}", "1")
                elif p["in"] == "query" and p.get("required"):
                    query = f"?{p['name']}={day}"
            url = f"{base}{sample_path}{query}"
            body_name, body_rows = "", []
            body_schema = op.get("requestBody", {}).get("content", {}).get("application/json", {}).get("schema")
            if body_schema:
                body_name, body_rows = fields(body_schema, components)
            ok_code = next(c for c in op["responses"] if c.startswith("2"))
            ok_schema = op["responses"][ok_code].get("content", {}).get("application/json", {}).get("schema", {})
            ok_name, ok_rows = fields(ok_schema, components) if ok_schema else ("", [])
            errors = [
                {"status": code, "codes": resp.get("description", "").split(", ")}
                for code, resp in op["responses"].items()
                if not code.startswith("2")
            ]
            example = examples.get((method, path))
            curl = f"curl -X {method.upper()} '{url}'"
            if example:
                curl += " \\\n  -H 'Content-Type: application/json' \\\n  -d '" + json.dumps(example) + "'"
            groups.setdefault(op.get("tags", ["health"])[0], []).append(
                {
                    "id": anchor(method, path),
                    "method": method,
                    "path": path,
                    "summary": op.get("summary", ""),
                    "description": op.get("description", ""),
                    "params": params,
                    "body_name": body_name,
                    "body": body_rows,
                    "ok_code": ok_code,
                    "ok_name": ok_name,
                    "ok": ok_rows,
                    "errors": errors,
                    "curl": curl,
                    "open": url if method == "get" else None,
                }
            )
    ordered = []
    for tag in TAG_TITLES:
        if tag in groups:
            ops = sorted(groups[tag], key=lambda o: (o["path"].count("/"), METHOD_ORDER.get(o["method"], 9)))
            ordered.append({"tag": tag, "title": TAG_TITLES[tag], "ops": ops})
    return ordered


@router.get("/docs")
def reference(request: Request, service: Booking):
    spec = request.app.openapi()
    base = str(request.base_url).rstrip("/")
    codes = sorted(ERROR_STATUS.items(), key=lambda item: (item[1], item[0]))
    return page(
        request,
        service,
        "reference.html",
        groups=operations(spec, base, next_weekday(service)),
        base=base,
        version=spec["info"]["version"],
        codes=codes,
    )
