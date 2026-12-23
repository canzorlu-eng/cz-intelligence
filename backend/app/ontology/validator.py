"""Check that does not rely on the LLM: do plans and relations fit the ontology?"""
from pathlib import Path

import yaml
from ..i18n import tr

ONTOLOGY = yaml.safe_load(Path(__file__).with_name("ontology.yaml").read_text())
TOOLS = ONTOLOGY["tools"]
MAX_STEPS = 8
MAX_ARG = 300
_TYPES = {"str": str, "int": int, "bool": bool}


def check_relation(rel: str, src_type: str, dst_type: str) -> str | None:
    """None if the relation is valid, otherwise the reason."""
    spec = ONTOLOGY["relations"].get(rel)
    if spec is None:
        return tr("Undefined relation: {rel}", rel=rel)
    if src_type not in spec["from"] or dst_type not in spec["to"]:
        return f"{rel}: {src_type} → {dst_type} ontolojiye uymuyor"
    return None


def needs_approval(tool: str) -> bool:
    """The profile decides on approval, not the LLM: any effect beyond internal reads needs it."""
    return set(TOOLS[tool]["effects"]) != {"read_internal"}


def _arg_error(name: str, spec, value) -> str | None:
    if isinstance(spec, list):
        return None if value in spec else tr("{name} must be one of: {options}", name=name, options=", ".join(spec))
    # bool is a subclass of int, so compare with type()
    if type(value) is not _TYPES[spec]:
        return tr("{name} must be of type {type}", name=name, type=spec)
    if spec == "str" and len(value) > MAX_ARG:
        return tr("{name} can be at most {n} characters", name=name, n=MAX_ARG)
    return None


def _step_errors(step: dict, goal: dict, prior: list[str], state: dict) -> list[str]:
    tool, args = step.get("tool"), step.get("args") or {}
    profile = TOOLS.get(tool)
    if profile is None:
        return [tr("Undefined tool: {tool}", tool=tool)]
    errors = []
    if set(args) != set(profile["args"]):
        errors.append(tr("expected arguments: {args}", args=", ".join(profile["args"])))
    else:
        errors += filter(None, (_arg_error(n, s, args[n]) for n, s in profile["args"].items()))
    for effect in profile["effects"]:
        if effect in goal["prohibited_effects"]:
            errors.append(tr("{effect} is prohibited by the goal", effect=effect))
        elif effect not in goal["permitted_effects"]:
            errors.append(tr("{effect} is not permitted by the goal", effect=effect))
    errors += [tr("{tool} must run first", tool=need) for need in profile.get("requires_prior", []) if need not in prior]
    if "search_in_case" in profile.get("preconditions", []) and args.get("search_id") not in state["face_searches"]:
        errors.append(tr("this case has no such face search, or it has expired"))
    return errors


def validate_plan(goal: dict, steps: list[dict], state: dict) -> list[str]:
    """Empty list = valid plan."""
    if not steps:
        return [tr("The plan is empty")]
    errors = [tr("A plan can have at most {n} steps", n=MAX_STEPS)] if len(steps) > MAX_STEPS else []
    unknown = (set(goal["permitted_effects"]) | set(goal["prohibited_effects"])) - set(ONTOLOGY["effects"])
    errors += [tr("Undefined effect: {effect}", effect=e) for e in sorted(unknown)]
    for i, step in enumerate(steps):
        prior = [s.get("tool") for s in steps[:i]]
        errors += [tr("Step {n} ({tool}): {error}", n=i + 1, tool=step.get("tool"), error=e) for e in _step_errors(step, goal, prior, state)]
    return errors
