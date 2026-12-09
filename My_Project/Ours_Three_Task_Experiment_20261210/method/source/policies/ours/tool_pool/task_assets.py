"""Publish each task's standalone object models into agent reasoning workspaces."""

import json
import os
from pathlib import Path
import subprocess
import sys

from .storage import encode, locked, publish, read_json
from .views import link_object, store_object


def task_asset_files(task_id):
    catalog = read_json(Path(__file__).with_suffix(".json"))
    return sorted({name for entry in catalog["tasks"][task_id].values()
                   for name in catalog["models"][entry["model"]]})


def asset_spec(task_id, checksums):
    catalog = read_json(Path(__file__).with_suffix(".json"))
    entities = catalog["tasks"][task_id]
    names = {name for entry in entities.values() for name in catalog["models"][entry["model"]]}
    return {"entities": entities, "files": {name: checksums["assets/" + name] for name in sorted(names)}}


def prepare_assets(spec, store, python):
    """One immutable raw file per digest; USDA text copies are shared by crate digest."""
    from robolab.benchmark.unified import ROOT

    object_roots = [(ROOT / "assets" / folder).resolve() for folder in ("extwin", "materials")]
    material, crates, text_layers = {}, {}, {}
    for name, digest in spec["files"].items():
        source = (ROOT / "assets" / name).resolve(strict=True)
        if not any(source.is_relative_to(root) for root in object_roots):
            raise ValueError("asset dependency outside the object library: " + name)
        obj = store / digest
        if not obj.exists() and store_object(store, source.read_bytes()) != obj:
            raise ValueError("asset changed since task freeze: " + name)
        material["assets/" + name] = obj
        with obj.open("rb") as stream:
            if stream.read(8) == b"PXR-USDC":
                crates[name] = digest
                text_layers[name] = name + ".usda"

    cache = store.parent / "usd_text"
    missing = sorted({digest for digest in crates.values() if not (cache / (digest + ".json")).exists()})
    if missing:
        # Start OpenUSD with the deployment interpreter; the model sandbox needs only a text reader.
        prefix = Path(python).resolve().parents[1]
        sdk, = {p.resolve() for p in prefix.glob("lib/python*/site-packages/isaacsim/extscache/omni.usd.libs-*")}
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1",
                   PYTHONPATH=os.pathsep.join([str(ROOT), str(sdk)]),
                   LD_LIBRARY_PATH=os.pathsep.join([str(sdk / "bin"), str(sdk / "bin/deps"),
                                                    str(prefix / "lib"), os.environ.get("LD_LIBRARY_PATH", "")]))
        subprocess.run([str(python), "-B", "-m", __name__, str(store)], env=env, cwd=ROOT,
                       input=json.dumps(missing), text=True, check=True)
    for name, digest in crates.items():
        material["assets/" + text_layers[name]] = store / read_json(cache / (digest + ".json"))
    material["assets/index.json"] = store_object(store, encode({
        "entities": spec["entities"], "files": sorted(spec["files"]), "text_layers": text_layers,
    }))
    return material


def export_crates(store, digests):
    from pxr import Sdf

    cache = store.parent / "usd_text"
    for digest in digests:
        receipt = cache / (digest + ".json")
        with locked(cache / (digest + ".lock")):
            if receipt.exists():
                continue
            # The Sdf file-format plugin selects its reader by suffix.
            layer_file = cache / (digest + ".usd")
            link_object(store, layer_file, store / digest)
            layer = Sdf.Layer.FindOrOpen(str(layer_file))
            if not layer:
                raise ValueError("unreadable frozen USD layer " + digest)
            text_object = store_object(store, layer.ExportToString().encode())
            publish(receipt, text_object.name)


if __name__ == "__main__":
    export_crates(Path(sys.argv[1]), json.load(sys.stdin))
