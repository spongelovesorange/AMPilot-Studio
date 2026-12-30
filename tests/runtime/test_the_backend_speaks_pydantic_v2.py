"""No part of this backend is still written against pydantic v1.

Half the science layer was: class-based Config, @validator, @root_validator, .dict(),
.json() -- the v1 API, running on v2's compatibility shims, which are removed in v3. The
project has pinned pydantic 2 the whole time, so a v1/v2 compatibility branch in
formulation/schemas.py was a branch that could not run.

Nothing surfaced it, because four filters in runtime/logging_config.py silenced exactly
these four deprecations, plus one that ignored the whole PydanticDeprecatedSince20 category.
A silenced deprecation is a migration nobody is going to notice is overdue. The filters are
gone and this is what keeps them gone.
"""
import ast
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]

SOURCES = sorted(path for directory in ("backend", "packages")
                 for path in (ROOT / directory).rglob("*.py")
                 if "__pycache__" not in path.parts and "tests" not in path.parts)

# The v1 names, with what v2 calls them. Mentioned in a comment or a docstring is fine --
# this reads the syntax tree, so the sentence explaining the migration does not fail it.
RENAMED = {"validator": "field_validator", "root_validator": "model_validator",
           "dict": "model_dump", "json": "model_dump_json", "parse_obj": "model_validate",
           "update_forward_refs": "model_rebuild"}


def models_in(tree):
    """Classes that inherit from something ending in BaseModel or BaseSettings."""
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        bases = {ast.unparse(base).rsplit(".", 1)[-1] for base in node.bases}
        if bases & {"BaseModel", "BaseSettings"} or any(b.endswith("BaseModel") for b in bases):
            yield node


def parsed():
    for path in SOURCES:
        try:
            yield path, ast.parse(path.read_text())
        except SyntaxError:                         # not ours to parse; not ours to check
            continue


def test_no_model_declares_a_class_based_config():
    """`class Config:` inside a model. v2 wants model_config = ConfigDict(...)."""
    found = [f"{path.relative_to(ROOT)}:{node.lineno}"
             for path, tree in parsed() for model in models_in(tree)
             for node in model.body
             if isinstance(node, ast.ClassDef) and node.name == "Config"]
    assert found == [], "class-based Config: " + ", ".join(found)


def test_no_v1_validator_decorators():
    found = []
    for path, tree in parsed():
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef):
                continue
            for decorator in node.decorator_list:
                name = ast.unparse(decorator).split("(")[0].rsplit(".", 1)[-1]
                if name in ("validator", "root_validator"):
                    found.append(f"{path.relative_to(ROOT)}:{node.lineno} @{name} "
                                 f"(v2: @{RENAMED[name]})")
    assert found == [], "; ".join(found)


def test_nothing_imports_the_v1_names_from_pydantic():
    found = []
    for path, tree in parsed():
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("pydantic"):
                for alias in node.names:
                    if alias.name in ("validator", "root_validator", "parse_obj_as"):
                        found.append(f"{path.relative_to(ROOT)}:{node.lineno} {alias.name}")
    assert found == [], "; ".join(found)


@pytest.mark.parametrize("gone", ["Support for class-based `config` is deprecated",
                                  "V1 style `@validator` validators are deprecated",
                                  "V1 style `@root_validator` validators are deprecated",
                                  "PydanticDeprecatedSince20"])
def test_the_filters_that_hid_all_of_this_are_gone(gone):
    """Each of these was a live filterwarnings call. Re-adding one is how the next overdue
    migration goes quiet again."""
    logging_config = (ROOT / "backend" / "runtime" / "logging_config.py").read_text()
    assert gone not in logging_config, f"a filter for {gone!r} is back in logging_config.py"


def test_a_model_can_still_be_built_and_dumped():
    """The migration is not only textual: the models it rewrote still validate and still
    refuse what they refused."""
    from amp.formulation.schemas import FormulationContext

    context = FormulationContext(context_id="c1", environment_context="wound_fluid")
    assert context.environment_context == ["wound_fluid"], "the before-validator still turns one into a list"
    assert FormulationContext(context_id="c1", environment_context=None).environment_context == ["unknown"]
    assert context.as_dict()["context_id"] == "c1"
    with pytest.raises(Exception):
        FormulationContext(context_id="")
