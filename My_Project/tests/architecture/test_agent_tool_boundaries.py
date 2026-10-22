from __future__ import annotations

import ast
from pathlib import Path

from robolab.agent_tools import create_default_registry


ROOT = Path(__file__).resolve().parents[2]


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
    return found


def test_robolab_never_imports_capx_or_capx_family():
    violations = []
    for path in (ROOT / "robolab").rglob("*.py"):
        for module in _imports(path):
            if module == "capx" or module.startswith("capx.") or module.startswith(
                "policies.capx_family"
            ):
                violations.append(f"{path.relative_to(ROOT)}: {module}")
    assert violations == []


def test_project_tool_identity_is_lift2_only():
    registry_root = ROOT / "robolab" / "agent_tools"
    task_root = ROOT / "robolab" / "tasks"
    violations = []
    for root in (registry_root, task_root):
        for path in root.rglob("*.py"):
            source = path.read_text(encoding="utf-8")
            if "r1pro." in source:
                violations.append(str(path.relative_to(ROOT)))
    assert violations == []


def test_lift2_adapter_has_no_r1pro_identity_alias():
    roots = (
        ROOT / "policies" / "capx_family",
        ROOT / "policies" / "cap-x" / "capx" / "integrations" / "lift2",
        ROOT / "policies" / "aspire_family",
        ROOT / "policies" / "ASPIRE" / "aspire" / "sim" / "cap" / "integrations" / "lift2",
    )
    violations = []
    for root in roots:
        for path in root.rglob("*.py"):
            source = path.read_text(encoding="utf-8")
            if "R1ProToolPoolApi" in source:
                violations.append(str(path.relative_to(ROOT)))
    assert violations == []


def test_agent_tools_and_scripted_skills_do_not_import_each_other():
    violations = []
    for path in (ROOT / "robolab" / "agent_tools").rglob("*.py"):
        for module in _imports(path):
            if module.startswith("robolab.core.task.skills") or module.startswith(
                "robolab.core.execution.scripted_skill"
            ):
                violations.append(f"{path.relative_to(ROOT)}: {module}")
    for relative in (
        Path("robolab/core/task/skills.py"),
        Path("robolab/core/execution/scripted_skill.py"),
    ):
        for module in _imports(ROOT / relative):
            if module.startswith("robolab.agent_tools"):
                violations.append(f"{relative}: {module}")
    assert violations == []


def test_apple_plate_declares_exact_canonical_tool_ids():
    source = ROOT / "robolab/tasks/apple_plate.py"
    tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
    classes = [node for node in tree.body if isinstance(node, ast.ClassDef)]
    task = next(node for node in classes if node.name == "ApplePlateTask")
    assignments = {
        target.id: ast.literal_eval(node.value)
        for node in task.body
        if isinstance(node, ast.Assign)
        for target in node.targets
        if isinstance(target, ast.Name)
        and target.id in {"agent_tools", "capx_apis"}
    }
    assert "capx_apis" not in assignments
    assert len(assignments["agent_tools"]) == 30
    assert all("@" in item for item in assignments["agent_tools"])
    assert set(assignments["agent_tools"]) == set(create_default_registry().ids)


def test_capx_profile_is_an_unaliased_support_bound():
    source = (ROOT / "policies/capx_family/tool_profile.py").read_text(
        encoding="utf-8"
    )
    assert "alias" not in source.lower()
    assert "public_name" not in source


def test_capx_lift2_control_is_transport_only():
    path = ROOT / "policies/cap-x/capx/integrations/lift2/control.py"
    source = path.read_text(encoding="utf-8")
    assert "import BoundToolPool" not in source
    assert "env.step" not in source
    assert "numpy" not in source
    assert "curobo" not in source.lower()
    assert "render_bound_tool_docs" in source
    assert "validate_profile_support" in source


def test_capx_config_does_not_own_project_model_servers():
    source = (ROOT / "policies/capx_family/lift2_capx.yaml").read_text(
        encoding="utf-8"
    )
    assert "api_servers" not in source
    assert "capx.serving" not in source
    assert "expose_backend_globals: false" in source


def test_project_runtime_and_service_config_do_not_reference_policies():
    # Benchmark orchestration records policy source hashes; shared runtime,
    # tools and services must remain independent of those policy packages.
    paths = [
        *(ROOT / "robolab" / "core").rglob("*.py"),
        *(ROOT / "robolab" / "agent_tools").rglob("*.py"),
        *(ROOT / "robolab" / "services").rglob("*.py"),
        *(ROOT / "robolab" / "eval").rglob("*.py"),
        *(ROOT / "configs").rglob("*.yaml"),
    ]
    violations = []
    for path in paths:
        source = path.read_text(encoding="utf-8")
        if "policies/" in source or "policies." in source:
            violations.append(str(path.relative_to(ROOT)))
    assert violations == []


def test_contact_graspnet_vendor_is_project_owned():
    vendor = ROOT / "third_party/contact_graspnet_pytorch"
    assert (vendor / "License.pdf").is_file()
    assert (
        vendor
        / "checkpoints/contact_graspnet/checkpoints/model.pt"
    ).is_file()
    assert not (
        ROOT
        / "policies/cap-x/capx/third_party/contact_graspnet_pytorch"
    ).exists()


def test_direct_tool_pool_example_has_no_agent_framework_dependency():
    path = ROOT / "examples/lift2_tool_pool_direct.py"
    source = path.read_text(encoding="utf-8")
    imports = _imports(path)
    assert "policies" not in source
    assert "capx" not in source.lower()
    assert all(not module.startswith("policies.") for module in imports)
    assert all(not module.startswith("capx.") for module in imports)
