"""Code that runs INSIDE Blender (architecture §8): the AnimationIR -> Blender scene compiler.

``forge_servers.blender`` launches ``blender --background --factory-startup --python run.py -- job.json``;
everything here executes in Blender's bundled Python (3.13 for Blender 5.2), so it may import ``bpy`` and the
standard library only — never our application packages, pydantic or numpy.

Layout
* ``rig``, ``motion``, ``face``, ``colors`` — pure Python (no ``bpy``): skeleton layout, the animation
  model (walk/wave/jump/talk/think/celebrate, breathing, blinks, gaze), visemes and emotions. Unit-tested
  in the normal test suite without Blender.
* ``build``, ``characters``, ``environments``, ``styles``, ``animate``, ``camera``, ``jobs`` — ``bpy`` code,
  exercised by the integration tests against the pinned Blender.
"""

RUNTIME_VERSION = "0.1.0"
