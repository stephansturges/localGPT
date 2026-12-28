# Offline Blender asset exporter

Build a 3D asset from a JSON plan, then reopen the exported scene to measure its geometry. A second export groups parts by material family and role so a simulator can assign one profile to every part in a group.

This is a standalone command-line tool. It runs locally and makes no requests to a chat server. For a model-assisted workflow, give your local model the [plan instructions](plan.txt), any relevant [modeling guides](guides.md) and your brief. Inspect the returned JSON before running the exporter. Use only trusted inputs. Blender runs with the permissions of the current user.

## First export

Use Python 3.11 with Pydantic 2 and a separate Blender installation. The exporter was tested with Blender 5.1.2. Run these commands from the repository root in an activated Python environment.

```sh
cd assets
python -m pip install -r requirements.txt
python -B export.py --example --render --output out/first
```

If Blender is outside your executable search path, pass its executable with `--blender`. Each run requires a new output directory. Keep that directory private. It contains the supplied plan, settings, a copy of any reference GLB and the generated scenes.

Open `out/first/studio.png` to see a metal post seated on a wooden base. The first run should pass with `needs_review` set because no material profiles were assigned.

## Bind materials and check dimensions

Save the following as `out/settings.json`. These example identifiers illustrate how to reference external simulator profiles. Replace them with identifiers from your own material library before using the result in a simulation.

```json
{
  "strict": true,
  "required_groups": ["metal.post", "wood.base"],
  "bindings": {"metal.post": "demo.steel", "wood": "demo.timber"},
  "dimensions": [{"part": "*", "axis": "X", "size_mm": 160, "tolerance_mm": 0.1}],
  "touches": [["post", "base"]],
  "mesh": {"visual_lod_ratio": 0.5}
}
```

```sh
python -B export.py out/first/plan.json --options out/settings.json --output out/checked
```

Strict mode checks every used material group for a binding before launching Blender. An exact role takes precedence over its family. Unused selectors are errors. Profile identifiers are labels. The exporter cannot verify their physical values or a radar response.

Plans use millimetres and Z up. The exported Blender scene uses metres with Z up, while glTF uses metres with Y up. Set `width_m` to rescale the overall X extent. A dimension check measures the final mesh. Use `*` for the whole asset or supply a named part. See [settings.py](settings.py) for all options and [constraints.py](constraints.py) for the placement, mate and motion rules.

## Correct a plan

Use the reported gap vectors, size errors and contact failures to revise specific parts. Save this change as `out/change.json` to increase the post diameter while preserving the original seating rule.

```json
{"change": {"post": {"size": [40, 40, 120]}}}
```

```sh
python -B export.py out/checked/plan.json --options out/checked/options.json \
  --patch out/change.json --output out/revised
```

Use the original `options.json` for repeated runs. The expanded `resolved.json` records what the worker actually used. Pass the original reference again if one is needed.

## Optional reference mesh

Add `--reference reference.glb` to measure a trusted, self-contained binary glTF 2 scene. A mesh from a separate image-to-3D pipeline such as `voyager-so/TRELLIS.2-Turbo` can serve as the reference. Supply embedded geometry and textures. The exporter rejects external buffer and image URIs. It includes no model weights or image reconstruction service.

The default mode compares the built geometry with the reference and writes `features.json` and `fidelity.json`. Set `quality.reference_fidelity` to `high` to fail the run when the silhouette or distance thresholds are missed. Review `features.json` before requesting a more precise plan from your model.

For a single solid that has one outer surface in each direction from its center, set `quality.reference_fit` to `radial`. Provide `width_m`, one required group and one unconstrained part with shape `radial` and that group. Inspect `radial.json` for coverage and warnings. Radial fitting can fill gaps or lose cavities on complex objects.

## Interpret results

| File | What to inspect |
| --- | --- |
| `asset.blend`, `asset.glb` | Visual materials and named parts |
| `radar.blend`, `radar.glb` | Family, role and part hierarchy with one shared material per role |
| `radar.json` | Profile references, group coverage, surface metadata and triangle verification for both exported scenes |
| `geometry.json`, `construction.json` | Topology, contacts, overlap volumes, disconnected components, placement checks and mesh operations |
| `quality.json` | Overall status, review flag and findings |
| `joints.json` | Mate and sampled motion checks when configured |
| `visual-lod.glb` | Optional decimated preview for viewing only |
| `studio.png`, `front.png`, `side.png`, `rear.png`, `top.png` | Optional render and orthographic views from `--render` |

Exit codes are 0 for a passed export, 1 for a failed build or audit, and 2 for an invalid invocation or rejected input. The tool retains partial outputs on failure. Review the terminal output if Blender stops before it writes a report.

A passing geometry check can still require review. Visibility rays treat materials as opaque. Motion checks cover listed pairs at discrete poses. Thin wire and pane metadata require a compatible simulator. Every run records `simulation_validated: false`.

## Tests

```sh
python -B -m unittest -v test_export
blender --background --factory-startup --disable-autoexec --python-exit-code 1 --python check_shapes.py
```

The Python tests cover plan expansion, patches, material bindings, constraints and input validation. The Blender suite exercises lofts, swept paths, solid modeling operations, curved patches and reimported mesh quality. The first two exports above exercise the complete pipeline.
