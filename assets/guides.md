# Planning guides for Blender

## Apertures

Define the cut, surround and insert from a single center in the parent plane. Keep rectangular, polygonal or circular interiors open through every relevant layer. In the JSON builder an opening uses local XZ through Y. A hollow box opens on local +Z, so orient the mouth deliberately before adding a separate fascia. A cut reaching an edge needs an outlined notch or supported side pieces.

Fit inserts within a bore or recess. Place one pane on the physical middle plane with thickness and layers in local order. Check that adjacent solids contact the frame without burying the pane. Measure actual clearance, including the rear of a recess. A projected cover margin cannot prove the opening is clear. Use independent material roles for interfaces whose physical response differs.

## Assemblies

Read the brief and reference as design evidence. Establish units, dominant axes, overall envelope, support path and empty spaces first. Derive a small set of primary volumes. Identify fixed connections, moving interfaces, visible cutouts and symmetry. Place dependent parts relative to those volumes. Keep independent surfaces and material roles editable.

Preserve a clear path between connected solids. Connect moving parts at the intended support. Do not fill an intentional void to force connectivity. Check measured contact and the full volume occupied by each part. Correct the smallest responsible feature, then repeat export checks. Preserve counterparts and symmetry when updating a support.

On the asset JSON route use the supplied output schema. On free-form Blender tasks apply the same principles in bpy. Dimensions, declared constraints and explicitly named parts take precedence over inferred proportions.

## Constraint solver

Prefer mates for non-axial references. Constrain orientation before seating and avoid driving the same degree of freedom twice. Specify a reference axis that survives rotation. Check the exported pose after all downstream placements and scaling.

## Construction

Plan load paths from the foundation outwards. Follow the envelope with a shell if warranted, leaving a physically meaningful cavity. Keep end caps, interfaces and inner supports editable. Record inferred thicknesses as assumptions.

## CSG

Order operations deliberately. Extend through-cut tools past both faces, avoid tangential or coplanar coincidences and verify one positive-volume manifold remains. Keep different material roles separate.

## Deformation

Choose local Z along the feature. Retain enough longitudinal resolution to represent a bend and keep the inside radius positive. Recheck end contacts, clearances and self-intersection after deformation.

## Instancing

Define a complete source assembly once. Duplicate all dependent members about a common pivot, with a unique prefix. Check handedness, support contact and edge clearances at the first and last occurrence.

## Joints

Select an independent reference for each world axis. Compute dependent centers from the actual supporting faces. Use relations to encode a shallow seat, a clear gap, a straight span between supports or alignment in the required axes. For coaxial parts align the two axes perpendicular to the rotation axis. Retain the axial clearance separately. Support nested parts through the intended bearing or guide. Avoid intersecting the swept space in the chosen pose.

The common volume of two flat faces in cm³ is approximately contact area in mm² times penetration in mm divided by 1000. Keep it below both limits. Curved interfaces require actual mesh contact, even when the bounds meet. Check required contacts on the reimport. A static pose does not establish full motion clearance.

## Kinematics

Specify the moving set, static obstacles, travel limits, physical world axis and pivot explicitly. Exclude intended bearings from obstacle tests. Sample at both limits and across the travel. Discrete samples can miss collisions between poses.

## Patterns

Calculate pitch and endpoints from the clear span. For N features of width d across L with equal margins, gap = (L − N × d) / (N + 1). Place the first center gap + d / 2 from the inner face and step by gap + d. Use one array definition. Do not count margins twice. In a radial pattern use the common axis and pitch 360 / N. Mirror about a world origin plane only where the intended pair is symmetric.

Keep array ends on real supports. Each occurrence of a repeated child in a seat must make contact. To translate a pattern by its bounds, constrain the template as a unit. Check every end instance for penetration, disconnection and accidental duplication. Preserve the pitch when correcting the common support.

## Sections

Fit the silhouette in two orthogonal projections before adding details. For bodywork, vary both widths and offsets along a loft through taper, maximum section and shoulders. Use round_power near 2 for an oval and 3 to 4 for a rounded rectangle. Preserve mounting flats. For a changing circular diameter revolve a meridian. Keep an annulus open through its center and derive mating inner and outer diameters from the same reference. Use arcs for partial wraps. Give tubular and bent features a continuous path with no reversals or radii smaller than their cross section. Use hollow features when the interior matters.

Estimate the chord of each small circle before picking segment counts. Avoid decorative bevels below the requested triangle floor. Keep the reference envelope and avoid adding hidden nested material.

## Shape fitting

Scale normalized dimensions together. Treat symmetry scores and cylinder fits as hypotheses. Compare several cuts, preserve asymmetric features and use the registered silhouette and distance residuals to identify which proportion needs correction. Do not copy reconstruction noise.

## Surface modeling

Match curvature in two views. Use smooth controls across shoulders and preserve deliberate creases. Keep patch rows ordered, adjacent tangents consistent, thickness smaller than bend radius and end sections clear of self-intersection.

## Topology

Budget the shortest chord and section spacing against triangle altitude. Prefer fewer samples on small radii. Refine long edges within the triangle budget. Preserve sharp boundaries and material seams. Check the exported triangulation independently after scale.

## Visibility

Check exterior exposure on all principal views. For an intentionally hidden insert, declare its internal role. Do not remove internal dielectric interfaces merely because a camera cannot see them. Sampled visibility is uncertain in deep recesses.
