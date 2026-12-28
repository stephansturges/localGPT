"""Host-side validation tests. Blender is unnecessary for this suite."""

import json
import struct
import tempfile
import unittest
from pathlib import Path

import constraints
import planner
from export import example, prepare, reference_bytes


class PlanTests(unittest.TestCase):
    def test_strict_bindings_use_used_families_or_specific_roles(self):
        with self.assertRaisesRegex(ValueError, "metal, wood"):
            prepare(example(), {"strict": True})
        options = {"strict": True, "bindings": {"wood": "demo.base", "metal.post": "demo.post"}}
        plan, resolved = prepare(example(), options)
        self.assertEqual(len(plan["parts"]), 2)
        self.assertEqual(resolved["resolved_relations"][0]["mm"], 0.01)
        options["bindings"]["metal"] = "demo.unused"
        with self.assertRaisesRegex(ValueError, "Unused bindings"):
            prepare(example(), options)

    def test_bad_material_or_missing_group(self):
        with self.assertRaisesRegex(ValueError, "Missing required groups"):
            prepare(example(), {"required_groups": ["glass.pane"]})
        bad = example()
        bad["rows"][0][2] = "missing"
        with self.assertRaisesRegex(ValueError, "Unknown material"):
            prepare(bad, {})

    def test_patch_preserves_source_and_unchanged_parts(self):
        plan, _ = prepare(example(), {})
        updated = planner.patch(plan, {"change": {"base": {"size": [185, 90, 20]}}})
        self.assertEqual(plan["parts"][0]["size"], [160, 100, 20])
        self.assertEqual(updated["parts"][0]["size"], [185, 90, 20])
        self.assertEqual(updated["parts"][1], plan["parts"][1])
        self.assertEqual(updated["relations"], plan["relations"])
        with self.assertRaisesRegex(ValueError, "patch object"):
            planner.patch(plan, example())

    def test_instances_are_named_and_offset(self):
        data = example()
        data["instances"] = [{"name": "second", "sources": ["post"], "offset": [50, 0, 0]}]
        plan, _ = prepare(data, {})
        self.assertEqual(plan["parts"][2]["name"], "second_post")
        self.assertEqual(plan["parts"][2]["center"], [50, 0, 80])

    def test_relation_order_and_conflicts(self):
        rules = [
            {"kind": "seat", "part": "cap", "target": "post", "axis": "Z"},
            {"kind": "seat", "part": "post", "target": "base", "axis": "Z"},
        ]
        ordered = constraints.ordered_relations([], rules)
        self.assertEqual([r["part"] for r in ordered], ["post", "cap"])
        with self.assertRaisesRegex(ValueError, "Cyclic"):
            constraints.ordered_relations([], [*rules, dict(rules[0], part="base")])
        with self.assertRaisesRegex(ValueError, "conflict"):
            constraints.ordered_relations(
                [], [*rules, {"kind": "no_contact", "part": "base", "target": "post"}]
            )

    def test_seating_checks_actual_mesh_contacts(self):
        _, opt = prepare(example(), {})
        report = {
            "parts": [
                {"name": "base", "template": "base", "bounds_mm": [[0, 0, 0], [160, 100, 20]]},
                {
                    "name": "post",
                    "template": "post",
                    "bounds_mm": [[65, 35, 19.99], [95, 65, 139.99]],
                },
            ],
            "contact_pairs": [],
        }

        def seat_passes():
            return planner.check_relations(report, opt["resolved_relations"])[0]["passed"]

        self.assertFalse(seat_passes())
        report["contact_pairs"] = [["post", "base", 4]]
        self.assertTrue(seat_passes())
        report["parts"][1]["bounds_mm"][0][2] = 18
        self.assertFalse(seat_passes())

    def test_motion_checks_disallow_self_collision(self):
        motion = {
            "kind": "slider",
            "axis": [1, 0, 0],
            "end": 1,
            "parts": ["post"],
            "against": ["post"],
        }
        with self.assertRaisesRegex(ValueError, "only once"):
            prepare(example(), {"motions": [motion]})

    def test_controlled_mesh_and_reference_options(self):
        with self.assertRaisesRegex(ValueError, "incompatible"):
            prepare(example(), {"mesh": {"max_edge_mm": 0.1, "min_triangle_height_mm": 1}})
        with self.assertRaisesRegex(ValueError, "reference"):
            prepare(example(), {"quality": {"reference_fidelity": "high"}})
        with self.assertRaisesRegex(ValueError, "one required group"):
            prepare(example(), {"quality": {"reference_fit": "radial"}}, has_reference=True)

    def test_external_reference_uri_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "reference.glb"
            doc = json.dumps({"buffers": [{"uri": "external.bin"}]}).encode()
            file.write_bytes(
                struct.pack("<4sIII4s", b"glTF", 2, len(doc) + 20, len(doc), b"JSON") + doc
            )
            with self.assertRaisesRegex(ValueError, "embedded buffers"):
                reference_bytes(file)


if __name__ == "__main__":
    unittest.main()
