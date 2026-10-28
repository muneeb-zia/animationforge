# Phase 4 guide — how characters got real movement

Read this after `GUIDE_PHASE_3.md`. Phase 4 replaces hand-written "procedural" movement with **motion capture**: real
movement recorded from people, adapted to our characters. Along the way you meet the ideas every animation system
deals with: **retargeting**, **blending**, **foot skating**, and **measuring quality instead of hoping for it**.

---

## 1. What the user sees

The story can now say what characters *do* with 22 words — `walk_in`, `run_in`, `talk`, `nod`, `shake_head`,
`fold_arms`, `phone_call`, `pick_up`, `drink`, `throw`, `dance`, `crouch`, `repair`, … — and the characters perform them
with captured motion. Walk-ins arrive at the right speed, from a side where nobody stands, turn towards the person
they are meeting, and stop on their mark. Every shot gets a **foot-sliding check** in its QC report.

## 2. Concepts

**Motion capture clip.** A recording of joint rotations over time ("frame 12: left knee bent 34°…"). We use two free
CC0 libraries by Quaternius (≈ 90 clips; we take 36).

**Retargeting.** Their skeleton is not ours: different bone names, proportions, and a different *rest pose* (theirs
stands in a T-pose, arms out; ours lets the arms hang). Copying rotations would leave our arms sticking out. So:
* **torso and head** copy the rotation *relative to the rest pose* ("the chest leaned 10°");
* **arms and legs** copy the *direction the segment points* ("the forearm points forward-down").
The test that proves it: pose our own skeleton randomly, pretend it is a "source", retarget it — every joint lands in
exactly the same place (`test_retargeting_a_pose_onto_the_same_skeleton…`).

**Ground lock.** Different leg lengths make retargeted feet float or sink. After retargeting, the hips are raised or
lowered every frame so the lowest foot is exactly as high above the floor as the source's was.

**Stride speed and foot skating.** Most walk clips are recorded *in place* (on a treadmill, in effect). To move the
character forward we must move it at exactly the speed its planted foot slides backwards, or the foot visibly slides
along the floor — "moonwalking", the artefact audiences notice first. We *measure* that speed from the clip.

**Blending.** One clip per shot is not enough: "pick up" must grow out of standing and settle back; a walk-in must
stop. Clips cross-fade (weights that always sum to 1). Three tricks make blends look right, all used by game engines:
1. the body moves at the **blended speed** of the clips playing (run 4.2 m/s → walk 0.85 → stand 0);
2. hand-overs happen at the **moment whose foot positions best match** the next clip, with both feet down;
3. a run **brakes through a few walking steps** instead of stopping dead.

**Foot lock (inverse kinematics).** Even then, halfway between two poses a foot can drift. So, over the whole shot, we
find every moment a foot is planted and solve the leg backwards (two-bone IK: given where the ankle must be, find the
thigh and shin angles) so it stays put. A correct clip needs no correction and is left alone.

**Measuring quality — and calibrating the measure.** The foot QC computes, frame by frame, where the heel and toe of
each shoe are and how fast they move while on the floor. The important lesson: we did not tune the limits until our
clips passed. We built *controls* — the same motion with the body 25 % and 100 % too fast — and chose rules that pass
every correct case and fail every control. And we checked that our maths puts every bone where **Blender** does (to
0.1 mm), so the QC measures the film, not a model of it.

**Video-to-motion.** MediaPipe (Google, Apache-2.0) finds 33 body points in each video frame. We smooth them and run
them through the *same* retargeting. Tested by filming a mannequin in Blender (so we know the truth): 15° average limb
error — normal for one camera, which cannot see depth well.

**Why no "text-to-motion" AI.** Every open model we found was either trained on data whose licence forbids commercial
use (AMASS → MoMask, MDM) or excludes the EU, UK and South Korea (HY-Motion). A product sold globally cannot use them,
so "make him water the plants" is answered by *searching the library* — and the answer says so.

## 3. What looking found that tests did not

* A walk-in **through** the other character (fixed: choose a free side).
* The **dance** looked static in a sparse contact sheet; a dense close-up showed it does move (sampling, not a bug).
* The Phase-2 **procedural walk skates** — it was claimed not to. Measuring things you believe is the point.

## 4. Things you can run

| Try this | You will see |
|---|---|
| `python scripts/build_motion_library.py --list` | the 36 clips, loop/once/travel, length, stride speed |
| `python -m pytest tests/integration/test_motion_library.py -v` | the QC calibration on real clips, and our FK vs Blender's |
| `python -m pytest tests/unit/test_motion_vocabulary.py -v` | the "every word maps to a motion" acceptance, incl. "sips her coffee" → `drink` |
| `python scripts/verify_providers.py` | `forge-motion` healthy, library fingerprint |

Experiments: in `services/motion/planner.py` set `FADE = 0.0` and run the integration tests — watch the QC catch the
pops. Change `TRAVEL_YAW` in `motion.py` to 90 (full profile) and render a walk-in: physically fine, but you lose the face.

## 5. Where to read the code (in this order)

1. `services/motion/vocabulary.py` — the words and what they map to
2. `forge_blender_runtime/kinematics.py` → `retarget.py` → `ingest.py` — from a Quaternius file to our clip
3. `forge_blender_runtime/clips.py` → `services/motion/planner.py` — playing and planning
4. `forge_blender_runtime/motion.py` (`_library_pose`, `travel_path`) → `footlock.py` → `footqc.py`
5. `forge_servers/motion/server.py`, `video.py`, and `_plan_motion` in `services/orchestrator/graph.py`
