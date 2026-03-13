"""
Proper OSCAL Catalog & Profile parser for IM8 Reform.

Handles:
- Nested parts (statement with sub-items)
- Parameter resolution ({{ insert: param, id }})
- Markdown reference resolution ([text](#uuid) -> title + URL)
- Back-matter resource lookup
- Profile inheritance and resolution
"""

from __future__ import annotations

import json
import os
import re


def _load_json(path: str) -> dict:
    with open(path) as f:
        return json.load(f)


# ---------------------------------------------------------------------------
# Back-matter resource resolution
# ---------------------------------------------------------------------------

def _build_resource_lookup(catalog: dict) -> dict[str, dict]:
    """Build UUID -> {title, url, citation} lookup from back-matter."""
    resources = catalog.get("back-matter", {}).get("resources", [])
    lookup: dict[str, dict] = {}
    for r in resources:
        url = ""
        rlinks = r.get("rlinks", [])
        if rlinks:
            url = rlinks[0].get("href", "")
        lookup[r["uuid"]] = {
            "title": r.get("title", ""),
            "url": url,
            "citation": r.get("citation", {}).get("text", ""),
        }
    return lookup


def _resolve_markdown_refs(prose: str, resources: dict[str, dict]) -> str:
    """Resolve OSCAL markdown references [text](#uuid) to plain text with title."""
    def _replacer(match: re.Match) -> str:
        text = match.group(1)
        uuid = match.group(2)
        res = resources.get(uuid, {})
        title = res.get("title", "")
        if title and title != text:
            return f"{text} ({title})"
        return text
    return re.sub(r"\[([^\]]+)\]\(#([a-f0-9-]+)\)", _replacer, prose)


# ---------------------------------------------------------------------------
# Parameter resolution
# ---------------------------------------------------------------------------

def _resolve_params(prose: str, params: dict[str, dict]) -> str:
    """Resolve {{ insert: param, <id> }} to human-readable labels."""
    def _replacer(match: re.Match) -> str:
        param_id = match.group(1).strip()
        p = params.get(param_id, {})
        label = p.get("label", param_id)
        select = p.get("select", {})
        choices = select.get("choice", [])
        if choices:
            return f"[{' / '.join(choices)}]"
        return f"[{label}]"
    return re.sub(r"\{\{\s*insert:\s*param,\s*([^}]+)\s*\}\}", _replacer, prose)


# ---------------------------------------------------------------------------
# Parts flattening (handles nested items)
# ---------------------------------------------------------------------------

def _flatten_parts(parts: list[dict], params: dict[str, dict], resources: dict[str, dict], indent: int = 0) -> str:
    """Recursively flatten parts into a single string with sub-items."""
    lines = []
    for part in parts:
        prose = part.get("prose", "")
        if prose:
            prose = _resolve_params(prose, params)
            prose = _resolve_markdown_refs(prose, resources)
            name = part.get("name", "")
            if name == "item":
                prefix = "  " * indent + "- "
                lines.append(f"{prefix}{prose}")
            else:
                lines.append(prose)
        # Recurse into nested parts
        nested = part.get("parts", [])
        if nested:
            lines.append(_flatten_parts(nested, params, resources, indent + 1))
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Main catalog parser
# ---------------------------------------------------------------------------

def parse_catalog(catalog_path: str) -> list[dict]:
    """Parse OSCAL catalog into flat list of control dicts with all fields resolved."""
    data = _load_json(catalog_path)
    catalog = data.get("catalog", data)
    resources = _build_resource_lookup(catalog)

    controls: list[dict] = []
    for group in catalog.get("groups", []):
        group_id = group["id"]
        group_title = group["title"]
        group_overview = ""
        for part in group.get("parts", []):
            if part.get("name") == "overview":
                group_overview = part.get("prose", "")

        for ctrl in group.get("controls", []):
            # Build param lookup
            params: dict[str, dict] = {p["id"]: p for p in ctrl.get("params", [])}

            # Extract props
            risk_statement = published = last_modified = ""
            for prop in ctrl.get("props", []):
                if prop["name"] == "risk-statement":
                    risk_statement = prop["value"]
                elif prop["name"] == "published":
                    published = prop["value"]
                elif prop["name"] == "last-modified":
                    last_modified = prop["value"]

            # Extract and flatten parts
            statement = ""
            guidance = ""
            for part in ctrl.get("parts", []):
                if part.get("name") == "statement":
                    # Flatten top-level prose + nested items
                    top_prose = part.get("prose", "")
                    top_prose = _resolve_params(top_prose, params)
                    top_prose = _resolve_markdown_refs(top_prose, resources)
                    nested = part.get("parts", [])
                    if nested:
                        items = _flatten_parts(nested, params, resources, indent=0)
                        statement = f"{top_prose}\n{items}" if top_prose else items
                    else:
                        statement = top_prose
                elif part.get("name") == "guidance":
                    top_prose = part.get("prose", "")
                    top_prose = _resolve_params(top_prose, params)
                    top_prose = _resolve_markdown_refs(top_prose, resources)
                    nested = part.get("parts", [])
                    if nested:
                        items = _flatten_parts(nested, params, resources, indent=0)
                        guidance = f"{top_prose}\n{items}" if top_prose else items
                    else:
                        guidance = top_prose

            # Extract references with resolved back-matter
            references: list[dict] = []
            for link in ctrl.get("links", []):
                uuid = link.get("href", "").lstrip("#")
                res = resources.get(uuid, {})
                references.append({
                    "text": link.get("text", ""),
                    "resource_title": res.get("title", ""),
                    "resource_url": res.get("url", ""),
                })

            controls.append({
                "control_id": ctrl["id"],
                "control_title": ctrl["title"],
                "group_id": group_id,
                "group_title": group_title,
                "group_overview": group_overview,
                "statement": statement.strip(),
                "guidance": guidance.strip(),
                "risk_statement": risk_statement,
                "published": published,
                "last_modified": last_modified,
                "references": json.dumps(references),
            })

    return controls


# ---------------------------------------------------------------------------
# Profile resolver
# ---------------------------------------------------------------------------

def resolve_profiles(profiles_dir: str) -> dict[str, set[str]]:
    """Resolve all profiles with inheritance. Returns {label: set_of_control_ids}."""
    files = [
        "low-risk-level-0.json", "low-risk-level-1.json", "low-risk-level-2.json",
        "medium-risk-level-0.json", "medium-risk-level-1.json", "medium-risk-level-2.json",
    ]
    raw: dict[str, dict] = {}
    for pf in files:
        path = os.path.join(profiles_dir, pf)
        if not os.path.exists(path):
            continue
        data = _load_json(path)
        profile = data.get("profile", data)
        meta = profile.get("metadata", {})
        label = next((p["value"] for p in meta.get("props", []) if p["name"] == "label"), pf)
        ids: set[str] = set()
        imports_profiles: list[str] = []
        for imp in profile.get("imports", []):
            if "include-all" in imp:
                imports_profiles.append(imp["href"])
            for ic in imp.get("include-controls", []):
                ids.update(ic.get("with-ids", []))
        raw[pf] = {"label": label, "control_ids": ids, "imports_profiles": imports_profiles}

    resolved: dict[str, set[str]] = {}

    def _resolve(filename: str) -> set[str]:
        if filename in resolved:
            return resolved[filename]
        p = raw.get(filename, {})
        ids = set(p.get("control_ids", set()))
        for href in p.get("imports_profiles", []):
            ids |= _resolve(href.split("/")[-1])
        resolved[filename] = ids
        return ids

    result: dict[str, set[str]] = {}
    for pf in files:
        if pf in raw:
            _resolve(pf)
            result[raw[pf]["label"]] = resolved[pf]
    return result
