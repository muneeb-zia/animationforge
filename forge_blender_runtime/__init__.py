"""Code that runs INSIDE Blender (architecture §8): the AnimationIR -> Blender scene compiler.

``forge_servers.blender`` launches ``blender --background --factory-startup --python run.py -- job.json``;
everything here executes in Blender's bundled Python (3.13 for Blender 5.2), so it may import ``bpy`` and the
standard library only — never our application packages, pydantic or numpy.

Layout
* ``rig``, ``motion``, ``face``, ``colors`` — pure Python (no ``bpy``): skeleton layout, the animation
  model (walk/wave/jump/talk/think/celebrate, breathing, blinks, gaze), visemes and emotions. Unit-tested
  in the normal test suite without Blender.
* ``kinematics``, ``retarget``, ``clips``, ``footlock``, ``footqc`` (Phase 4) — pure Python too: rotation maths and
  forward kinematics, retargeting other rigs' motion onto ours, clip playback and blending, foot locking and the
  foot-sliding QC. ``forge-motion`` imports the same modules, so the QC measures exactly what is rendered.
* ``ingest`` (Phase 4, ``bpy``) — imports an animation pack and samples its actions for ``retarget``.
* ``build``, ``characters``, ``environments``, ``styles``, ``animate``, ``camera``, ``jobs`` — ``bpy`` code,
  exercised by the integration tests against the pinned Blender.
"""

# Part of every render's cache key: bump whenever baked motion or pixels may change.
# 0.2.0 (Phase 4): library clips, foot lock, procedural stand-ins for the extended vocabulary.
# 0.3.0 (demo sprint): kitchen set, story-prop library (food, kitchenware, boxes), feature props avoid the dressing.
# 0.4.0 (demo sprint): vehicle shots (procedural car, mountain road, drift, smoke, cameras).
# 0.5.0: slow-motion speed ramp, orbit/wheel cameras, film look, held props and a hero prep table.
# 0.6.0: story objects as real CC0 library models (open vocabulary), park bushes split, more floor spots.
# 0.6.1: the story's main object centre stage; characters carry the story's own small objects; car locations.
# 0.6.2: rooms at night are lamp-lit (warm key/fill, practical over the story objects, cool rim).
# 0.9.0: toy characters with painted faces (toon profile), cartoon key poses, whole-body squash and stretch.
# 0.10.0: composed sets (compose), comedy moves (dash, spin, flip, tip), child's-eye camera.
# 0.16.2: a reach that bending cannot make is not bent for, and solver passes no longer add their bends together.
RUNTIME_VERSION = "0.28.0"  # 3D eyes, lids, irises and brows (face: rig); 0.27.1: the toon look works on the toy cast (cel bands x colour, ink outlines); 0.27.0: flat parts (ponds, aprons, cap brims) reach their full width; foxes; 0.26.0: contact shadows under the feet indoors; 0.25.0: outdoors by day the sun is the key and the cast has a shadow; 0.24.1: a give holds the object up until the hand-over; 0.24.0: standing turns keep the feet planted and step them round; 0.23.1: eye darts (glances in two modes); 0.23.0: window daylight and lamp bulbs in rooms, set colours no brighter than paint; 0.22.0: CC0 textured set surfaces (wood grain, plaster); 0.21.3: blinks; 0.21.2: arms kept out of other people's heads; 0.21.1: stronger jaw and cheeks; 0.21.0: faces with mass (jaw, cheeks, head eye-pop); 0.20.0: cartoon takes; 0.19.x: overlap, idle arms
