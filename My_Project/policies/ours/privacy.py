"""Cold-start reference policy; no benchmark solutions or research hints."""
import hashlib
import json
import shutil
from pathlib import Path


def reject_prior_artifacts(config):
    if config['ours'].get('bootstrap_fix') or config.get('initial_skills'):
        raise ValueError('Ours cold start forbids preloaded Fix code and external initial skills; '
                         'only skills earned within this campaign may be reused')


def register_training_files(workspace, source, execution_tmp):
    """Expose only exact public API media from a published training trial.

    Generative /tmp stays separate from simulator /tmp. No directory mount is
    granted for simulator programs, calibration outputs or evaluator files.
    """
    from robolab.benchmark.readonly_evidence import register_public_files
    workspace, source, execution_tmp = Path(workspace), Path(source), Path(execution_tmp).resolve()
    refs_path = workspace / '.readonly-evidence.json'
    refs = json.loads(refs_path.read_text()) if refs_path.exists() else {}
    def collect(value, native):
        if isinstance(value, dict):
            record = value.get('public_file')
            if isinstance(record, dict) and isinstance(record.get('source_path'), str):
                visible = native / record['source_path']
                if visible.is_absolute() and visible.is_relative_to('/tmp'):
                    host = execution_tmp / visible.relative_to('/tmp')
                else:
                    host = visible
                resolved = host.resolve()
                if (host.is_file() and not host.is_symlink() and
                    (resolved.is_relative_to(execution_tmp) or resolved.is_relative_to(source.resolve())) and
                    host.suffix.lower() in {'.png', '.jpg', '.jpeg', '.npy', '.npz', '.mp4', '.pcd', '.ply'}):
                    refs[str(visible)] = str(resolved)
            for child in value.values():
                collect(child, native)
        elif isinstance(value, list):
            for child in value:
                collect(child, native)
    for path in source.rglob('agent_evidence/operations/*/manifest.json'):
        collect(json.loads(path.read_text()), path.parents[3])
    # Publish an exact-file mapping, never bind the private execution directory.
    temporary = refs_path.with_suffix('.ours-tmp')
    temporary.write_text(json.dumps(refs, sort_keys=True))
    temporary.chmod(0o444)
    temporary.replace(refs_path)


def restrict_initial_references(workspace):
    inputs = Path(workspace) / 'inputs'
    for name in ('research', 'analyze_evosearch_traces.py'):
        path = inputs / name
        if path.is_dir():
            for child in path.rglob('*'):
                if child.is_dir():
                    child.chmod(0o755)
            path.chmod(0o755)
            shutil.rmtree(path)
        elif path.exists():
            path.unlink()
    manifest = inputs / 'workspace-manifest.json'
    if manifest.exists():
        value = json.loads(manifest.read_text())
        files = {}
        for name in ('task.md', 'api-reference.md', 'agent-rules.md', 'public-source'):
            path = inputs / name
            for child in path.rglob('*') if path.is_dir() else [path]:
                if child.is_file():
                    files[str(child.relative_to(inputs))] = hashlib.sha256(child.read_bytes()).hexdigest()
        value['static_files_sha256'] = files
        value['reference_policy'] = 'public instruction, API contracts and generic robot API source only; no research hints or prior solutions'
        manifest.chmod(0o644)
        manifest.write_text(json.dumps(value, indent=2))
        manifest.chmod(0o444)

