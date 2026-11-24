# Code the craft, not the compute

In the eleven working days from 24 November to 8 December 2026, the biggest step our engine can take toward Tom and Jerry and Stand By Me Doraemon comes from rules we write ourselves on Blender's built-in tools, not from new AI models. Five upgrades fit the window, the RTX 3050's 4 GB of graphics memory (VRAM) and the licence allowlist (CC0, MIT, Apache-2.0, BSD, CC-BY). The first is a grip-and-contact pass, so hands close around props and nothing passes through anything. The second is a cartoon timing layer: springs, anticipation, held poses and squash that keeps volume. The third locks sound effects and music stings to the exact frame of every hit. The fourth is a hybrid face that keeps our decals but adds about a dozen sculpted "mass" shapes and blinks timed from research. The fifth swaps the voice engine to Chatterbox-Turbo with designed, animated child voices. Both benchmarks turn out to be rule systems. Bill Hanna timed every Tom and Jerry short on musical bar sheets around a reading time of about five frames. Shirogumi built Doraemon's faces from sculpted shapes matched to drawings, then made the world feel like a lit, finely textured miniature. Commercial AI tools such as Cascadeur, DeepMotion and NVIDIA's Kimodo beat us mainly by adding a correction layer on top of raw motion. Every one of their tricks except joint audio-and-video generation has a free reproduction. The licence gate shapes the whole plan. All the well-known grasp datasets and nearly all text-to-motion models are non-commercial or built on the AMASS research collection, so hands and motion must come from hand-made pose libraries and code. A few useful models (Kimodo, Audio2Face-3D, Stable Audio 3, Mixamo) carry custom licences that need a full licence read before use. Two weeks cannot buy Doraemon's asset weight: Nobita alone was about 850,000 polygons. Our "feature look" must therefore come from materials, bounce light and colour management. The realistic deliverable for 8 December is one re-rendered demo episode, measured against today's baseline. In it, props are gripped, actions wind up and settle, hits are heard on their frame, and the hero face squashes and blinks.

## Both benchmarks run on written rules, and rules port to code

The Tom and Jerry half of the target is mostly timing, and that timing was written down before anything was drawn. Hanna said he did all the timing of the shorts himself, much of it on bar sheets that carried the actual musical notes ([IMDb, Scott Bradley trivia](https://www.imdb.com/name/nm0005973/trivia)). Joseph Barbera described Hanna timing each short onto "sheets" before calling in the animator ([newspapers.com clipping](https://www.newspapers.com/newspage/147698685/)). The key number came from Tex Avery, whose wild takes Hanna and Barbera soon matched. The eye registers an action in about **five frames**, so Avery started a falling anvil only four to five frames before impact to make the hit seem to come from nowhere ([Cartoon Brew](https://www.cartoonbrew.com/classic/a-thrilling-tour-through-the-history-of-wild-takes-in-animation-243744.html)). A *take* is a character's exaggerated reaction to something it sees. It has four poses: start, anticipation, accent and settle. The animator eases slowly into the anticipation, then "pops" into the accent ([School of Motion](https://www.schoolofmotion.com/blog/how-to-animate-character-takes)). Irv Spence animated many of the wildest Tom and Jerry moments. He turned whole bodies to "putty" and switched between soft eases and hard, knee-jerk shifts ([Classic Cartoon Corner](https://classiccartooncorner.substack.com/p/the-animators-who-defined-tom-and-1fd)). Barbera taught that a wild take needs an equally wild sound effect ([Cartoon Brew](https://www.cartoonbrew.com/classic/a-thrilling-tour-through-the-history-of-wild-takes-in-animation-243744.html)). The comedy rests on two devices. *Squash and stretch* deforms a body to show speed and impact while keeping its volume. *Holds* freeze a pose long enough for the audience to read it. A program can set both as numbers.

The music was composed to that timing. Scott Bradley wrote original scores for a small orchestra of about **19 to 25 players** and treated woodwinds and piano as solo voices ([Wikipedia: Scott Bradley](https://en.wikipedia.org/wiki/Scott_Bradley_%28composer%29); [Tralfaz](https://tralfaz.blogspot.com/2017/01/cartoon-composer-scott-bradley.html)). He argued that a score which captures the feeling of a sequence does not need to match every movement ([Tralfaz](https://tralfaz.blogspot.com/2017/01/cartoon-composer-scott-bradley.html)). A review of Daniel Goldmark's *Tunes for 'Toons* says Bradley usually began a musical anticipation one to two seconds before an impact, so the audience heard the hit coming. That claim rests on a search excerpt; we could not open the page ([Current Musicology](https://journals.library.columbia.edu/index.php/currentmusicology/article/download/5075/2334/8805)). Bruce Broughton, who scored TV animation, describes the style as real melody and harmony with a great many hits, and transitions sometimes only a few frames long ([Bear McCreary](https://bearmccreary.com/?p=484)). The working unit was frames per beat. At 24 frames per second (fps), a 12-frame beat is 120 beats per minute (BPM). The general rule is **BPM = 60 × fps ÷ frames per beat** ([Mayerson](https://mayersononanimation.blogspot.com/2006/08/bar-sheets-and-metronomes.html)). The lesson for automation is to time first and compose to the timing. Our beat list already plays the role of the bar sheet. One honest gap remains: we found no reliable primary source on how MGM's effects department recorded its sounds.

Modern 3D features get back the drawn "snap" by *stepping* their motion. Sony Imageworks animated Spider-Verse loosely *on twos*, meaning each pose is held for two frames, which gives 12 poses a second ([VFX Voice](https://vfxvoice.com/?p=5908138)). In the sequel they gave one character different step rates for different body parts: jacket on fours, body mostly on threes, guitar sometimes on sixes. Their StepSets tool kept the master animation at every frame and let each department apply its own stepping, so cloth simulation still saw smooth motion ([befores & afters](https://beforesandafters.com/2023/06/17/the-across-the-spider-verse-spider-punk-character-hobie-was-animated-with-different-frame-rates-for-different-parts-of-his-own-body-and-accessories/)). In Puss in Boots: The Last Wish the wolf moves *on ones* (a new pose every frame) and Puss on twos, which makes their fight feel fantastical ([TheWrap](https://www.thewrap.com/puss-in-boots-the-last-wish-director-joel-crawford/)). Into the Spider-Verse also built *smears*, stretched in-between frames for very fast moves, from squash and stretch plus 2D overlays ([Wikipedia: Smear frame](https://en.wikipedia.org/wiki/Smear_frame)).

The Doraemon half is surface, light and designed face shapes. Shirogumi made the 2014 film in 3ds Max 2012. The 2020 sequel used 3ds Max 2017 with V-Ray rendering, Nuke compositing, and the ACES colour system with a look transform built for the film ([CGWORLD 2014](https://cgworld.jp/interview/1408-sbmd.html); [CGWORLD 2021](https://cgworld.jp/feature/202101-cgw269t2dora.html)). Faces moved through "facial targets": sculpted shapes made to match the art director's sketches and checked one at a time. Nobita has no eyelashes, so a linked material darkens his lids as they close. Doraemon's bulging mouth corner switches sides depending on the camera angle ([CGWORLD 2014](https://cgworld.jp/interview/1408-sbmd.html)). The team made the characters taller than the four-heads-tall manga proportions, because a shaded four-head Nobita looked like a gag cartoon and could not carry drama. They gave skin *subsurface scattering* (SSS), meaning light soaks into the surface and glows back out. They described Doraemon's materials as "future rubber" and "future plastic", and his rubber even shows Nobita's fingerprints ([CGWORLD 2014](https://cgworld.jp/interview/1408-sbmd.html)). The directors said the backgrounds were real miniature models, with Nobita's house at about 1/6 scale and the town at about 1/24. Because they were handmade, the sets felt real without looking like everyday reality ([AV Watch](https://av.watch.impress.co.jp/docs/series/avt/678330.html)). Other coverage says most of the film was built in 3D, and no source explains how the work was split between miniatures and CG ([ITmedia p.3](https://www.itmedia.co.jp/pcuser/articles/1408/14/news030_3.html)).

The scale is far beyond us, and that shapes the plan. Nobita was about **850,000 polygons with 61 textures**, painted at 4K for a 2K film ([ITmedia p.2](https://www.itmedia.co.jp/pcuser/articles/1408/14/news030_2.html)). Frames took one to three hours each on about 250 render servers, and roughly 1.2 million frames were rendered including retakes. Those figures come from a garbled page, so read them as approximate ([ITmedia p.3](https://www.itmedia.co.jp/pcuser/articles/1408/14/news030_3.html)). No published source describes Shirogumi's hand or finger rigs. The lessons we can transfer are cheap:

- design face shapes against drawings;
- keep graphic tricks in materials;
- make proportions long enough to act;
- make the world look like a well-lit, finely textured miniature.

A face that combines 3D mass shapes with 2D graphic decals is therefore a proven feature-film pattern, not a compromise.

## The market's edge is a correction layer we can rebuild for free

Across the commercial tools, the advantage usually lies in a layer added after the core motion, not in the core motion itself.

- **Cascadeur** forces an airborne character's centre of mass onto a parabola, keeps its spin constant, and corrects position and rotation on every frame ([Cascadeur AutoPhysics](https://cascadeur.com/help/tools/physics_tools/autophysics); [Physics Corrector](https://cascadeur.com/help/category/200)).
- **DeepMotion** ships four foot-locking modes, so feet stick, glide or stay on the ground as needed ([DeepMotion](https://deepmotion.com/article/foot-locking)).
- **Uthana**'s older text-to-motion model exposed a foot *IK* pass beside its diffusion settings ([Scenario](https://help.scenario.com/articles/6720109441-uthana-motion-the-essentials)). IK, or inverse kinematics, means you place the hand or foot and a solver bends the limb to reach it.
- **NVIDIA's Kimodo** accepts hand and foot targets as hard constraints ([Kimodo](https://research.nvidia.com/labs/sil/projects/kimodo)).
- **PhysDiff**, a research system, ends with a physics step: it runs generated motion through a simulator and reports large gains in physical plausibility ([PhysDiff](https://arxiv.org/abs/2212.02500)).

The video tools keep a *performance signal* (the timing of a pose, a face or a voice) and generate the look around it. Wan-Animate drives generation from a skeleton plus implicit face features, then relights the inserted character ([Wan-Animate](https://arxiv.org/html/2509.14055v1)). Luma's Ray3 Modify restyles footage while keeping the actor's timing and eye line ([Luma](https://lumalabs.ai/news/ray3-modify)). That correction step is exactly what our scripted pipeline lacks, and it needs no machine learning.

Every licence verdict in this report uses one of three labels.

- **Clean** means the item is on the allowlist, or is our own code built on Blender built-ins.
- **Sign-off** means commercial use looks allowed, but the licence is custom, revenue-capped or unverified, so it needs a decision first.
- **Excluded** means non-commercial, CC-BY-SA, AGPL, territory-restricted, or derived from SMPL/AMASS. (SMPL is an academic body model and AMASS an academic motion collection, both licensed for non-commercial research.)

GPL tools such as Blender itself are treated as *tool-only*: we run them as separate programs and never copy their code into ours.

| Tool | What it does better than us | How it works (C = confirmed by vendor or paper, I = inferred) | Free reproduction for us | Licence / fit |
|---|---|---|---|---|
| Cascadeur | Weight, ballistic jumps, balance | C: centre-of-mass parabola in flight, constant spin, per-frame correction | Centre-of-mass corrector in Blender Python on airborne frames, plus landing squash | Cascadeur Free is non-commercial ([agreement](https://cascadeur.com/agreement)); the rules are free to reimplement |
| DeepMotion Animate 3D | No foot skating; ground on several levels | C: per-frame lock, glide and ground modes | Contact windows from foot height and speed, then IK pins with 2–3-frame blends | Own code, CPU |
| Autodesk Flow Studio, Move.ai s2, Runway Act-Two | Human body, face and finger nuance transferred to a CG character | C: markerless capture with hand tracking ([Move.ai](https://developers.move.ai/docs/models/s2)); driving video to character with a gestures toggle ([Runway](https://help.runwayml.com/hc/en-us/articles/42311337895827)). I: monocular pose estimation plus retargeting | Act beats on a webcam and extract with MediaPipe Holistic (Apache: 21 points per hand, 52 face blendshapes), then retarget ([MediaPipe Holistic](https://developers.google.com/edge/mediapipe/solutions/vision/holistic_landmarker)) | Clean, CPU |
| Uthana, Cartwheel, Kimodo | Motion from text, with hand and foot targets | C: motion diffusion followed by foot IK; Kimodo takes end-effector constraints | Keep CC0 clips and our planner, and copy the "hard end-effector constraints" idea; trial Kimodo-SOMA-SEED | Kimodo weights need sign-off; the under-3 GB claim is untested |
| Meshy, Tripo | Instant rigs for any mesh | C: learned skeleton and skin-weight prediction ([UniRig](https://github.com/VAST-AI-Research/UniRig)) | Not needed, because our procedural rigs are exact | UniRig needs 8 GB and its licence is unconfirmed |
| Audio2Face-3D, MetaHuman Animator | Lip sync with jaw, tongue, eyes and head motion from audio | C: HuBERT audio encoder plus emotion label plus diffusion ([A2F card](https://huggingface.co/nvidia/Audio2Face-3D-v3.0)) | Rhubarb mouth shapes plus prosody rules for brows, blinks and nods; Audio2Face as an option | A2F models need sign-off; MetaHuman Animator export rights are unclear ([Epic forum](https://forums.unrealengine.com/t/question-about-metahuman-animator-licensing/1369381)) |
| Hedra Character-3, OmniHuman | Expression, intonation and gesture that agree | C: a diffusion transformer conditioned on text, audio and pose; version 1.5 adds a planning language model ([OmniHuman-1.5](https://arxiv.org/abs/2508.19209)) | Our LLM director plans gesture and emotion beats from the script; audio drives the face | Own code |
| Viggle | Fast motion transfer onto any character with identity kept | C (vendor claim): a 3D-aware video model ([TechCrunch](https://techcrunch.com/2024/08/26/viggle-makes-controllable-ai-characters-for-memes-and-visualizing-ideas/)) | We already own the 3D proxy that Viggle has to infer | Not applicable |
| Kling O1 / 3.0 Omni | Characters that stay consistent across shots | C: one multimodal model plus multi-angle "Element" references ([Kling-Omni](https://arxiv.org/html/2512.16776v1)) | Consistent by construction in 3D | Not applicable |
| Luma Ray3 Modify, Wan-Animate | Restyling that keeps timing and eye line | C: video-to-video with references; skeleton plus face features plus relighting | Exact Blender depth and line passes fed into Wan2.2-Fun-5B-Control, for sets only | Apache, but reported at 5–6 GB ([aistudynow](https://aistudynow.com/wan-2-2-fun-control-in-comfyui-on-low-vram/)); 14B Wan-Animate is infeasible |
| Seedance 2.0, Veo 3, Sora 2 | Sound generated together with the picture | C: joint audio-video generation ([Seedance 2.0](https://arxiv.org/pdf/2604.14148); [Ovi on Veo](https://arxiv.org/html/2510.01284v1)) | Event-driven Foley from our beat list and contact frames | Joint generation is not reproducible on 4 GB |
| ElevenLabs video-to-SFX, Adobe Firefly SFX | Effects that match visible action | C: frames go to a vision LLM, which writes a prompt for an SFX model ([ElevenLabs](https://elevenlabs.io/blog/how-to-add-sound-effects-to-your-video-with-elevenlabs-video-to-sound-generator)); a vocal imitation sets timing ([Adobe](https://helpx.adobe.com/firefly/web/work-with-audio-and-video/work-with-audio/voice-to-sound-effects.html)) | Skip the vision step and map the events we already know to samples | Own code |
| Toon Boom Harmony Ember | Masking, fill, upscaling, script breakdown | C: partner APIs ([Toon Boom](https://docs.toonboom.com/help/harmony-25/premium/ai/ai-features.html)) | Nothing to copy for motion | Not applicable |

The table supports two lessons.

The first is about restyling. Render-then-restyle should be cheaper for us than for live-action tools, because Blender hands us exact depth, line art and masks that those tools must estimate. But restyling is also where hands and identity melt. The open performance-transfer model, Wan-Animate, has 14 billion parameters. The smaller Wan2.2-Fun-5B-Control is reported at 5–6 GB even with 4-bit weights ([aistudynow](https://aistudynow.com/wan-2-2-fun-control-in-comfyui-on-low-vram/); [Civitai](https://civitai.com/models/1912627)). On this card, restyle sets and never characters.

The second is about sound. ElevenLabs' describe-then-generate approach exists because a video tool does not know what happens on screen. Our engine knows it, frame by frame, so deterministic event-to-sample Foley (everyday sound effects synced to picture) is both more accurate and free.

Only one market capability has no free 4 GB path: joint audio-video generation. The open Ovi model uses twin diffusion transformers fused by cross-attention, which is research scale, not laptop scale ([Ovi](https://arxiv.org/html/2510.01284v1)).

## Gripping hands need a pose library and a solver, not a dataset

No free source offers all four things at once: cartoon appeal, real fingers, a deforming face and a clean licence. We have to assemble the cast from parts.

- **Quaternius Universal Base Characters** are CC0 and already installed. A local parse of the installed file found a **65-joint skeleton with three bones per finger**, but no jaw, eye or face bones and zero *morph targets* ([local UBC file](file:///C:/Users/ziamu/OneDrive/Desktop/AI%20ENGINEERING/ANIMATIONS_BUILDER/animationforge/assets_library/quaternius/universal-base-characters/); [itch.io](https://quaternius.itch.io/universal-base-characters)). A morph target, also called a shape key or blendshape, is a stored sculpted version of the mesh that can be blended in by weight.
- **MPFB2**, the MakeHuman plug-in for Blender, ships its core assets as CC0 inside a GPL add-on. It can load 54 ARKit-style face shapes plus viseme sets, at ages down to child ([LICENSE.ASSETS](https://raw.githubusercontent.com/makehumancommunity/mpfb2/master/LICENSE.ASSETS.md); [MPFB 2.0.15](https://static.makehumancommunity.org/mpfb/releases/release_2015.html)). However, the face packs were contributed with no stated licence, and the look is semi-realistic ([faceunits01](https://static.makehumancommunity.org/assets/assetpacks/faceunits01.html)).
- **Blender Studio's Storm rig** is CC-BY, needs Blender 5.0 or later, and includes a hand-pose library ([Storm](https://studio.blender.org/characters/storm)). The older Ellie, Snow and Rain rigs are also CC-BY but target Blender 3.x ([Ellie](https://studio.blender.org/characters/ellie/)).
- **VRoid** has the right anime appeal and data. But its guidelines, which we could read only through search excerpts, forbid applications that generate or output models from deformed or combined VRoid meshes. That is a real risk for a procedural engine ([VRoid guidelines](https://vroid.com/en/studio/guidelines)).
- **Ready Player Me** is gone: Netflix acquired it ([TechCrunch](https://techcrunch.com/2025/12/19/netflix-acquires-gaming-avatar-maker-ready-player-me/)).

For our procedural vinyl toys, the decision is where the fingers come from. The cheapest route is the existing kit path. kitdrive.py already drives the base-character fingers, but it holds one constant finger pose sampled from a library clip ([kitdrive.py](file:///C:/Users/ziamu/OneDrive/Desktop/AI%20ENGINEERING/ANIMATIONS_BUILDER/animationforge/forge_blender_runtime/kitdrive.py)). Replacing that constant with per-shot grip poses gives kit-body characters real gripping hands within days. The more original route keeps the vinyl-toy design and replaces each mitten with a thumb plus finger chains. One option is our own bones. Another is a Rigify meta-rig generated by script; Rigify ships inside Blender and its generator can be called from Python ([Blender 5.0 manual: Rigify](https://docs.blender.org/manual/en/5.0/addons/rigging/rigify/basics.html)). A thumb and three fingers would keep the toy silhouette and still allow a wrap. Both routes feed the same grip solver. Shirogumi's proportion lesson applies too: keep heads and eyes big, but give limbs enough length to act. Our suggestion is also to scale hands up about 1.15–1.3× so grips read in wide shots.

Real grasp data is closed to us.

- **GRAB and MANO** are licensed for non-commercial research.
- **ARCTIC** sends commercial users to a licensing office.
- **DexYCB** is listed as CC-BY-NC.

Sources: [GRAB](https://is.mpg.de/code/grab-a-dataset-of-whole-body-human-grasping-of-objects); [MANO](https://mano.is.tue.mpg.de/license.html); [ARCTIC](https://www.github.com/zc-alexfan/arctic); [MANUS licence matrix](https://huggingface.co/datasets/QFun/MANUS/blob/main/docs/license_matrix.md).

Games solve holding without data.

- **Sockets.** A *socket* is an offset from the hand bone authored on the prop, so the object sits in the palm rather than at the wrist ([Epic: sockets](https://dev.epicgames.com/documentation/unreal-engine/skeletal-mesh-sockets-in-unreal-engine); [UE forum](https://forums.unrealengine.com/t/cant-seem-to-get-thirdpersoncharacter-to-hold-rifle-properly-how-to-attach-socket-to-socket/72431)).
- **Grab points with poses.** Godot XR Tools, which is MIT-licensed, pairs each grab point on an object with a hand pose to apply while holding it ([Godot XR Tools](https://godotvr.github.io/godot-xr-tools/docs/grab_point); [LICENSE](https://raw.githubusercontent.com/GodotVR/godot-xr-tools/master/LICENSE)).
- **Curl to contact.** Meta's hand-grab system curls each finger until it meets the object's colliders, then locks it there ([Meta](https://developers.meta.com/horizon/documentation/unity/unity-isdk-touch-hand-grab-interaction/)).

Blender has all the parts built in:

- a *BVH tree*, a spatial index that quickly answers "where is the nearest surface?";
- IK;
- the *Child Of* constraint, whose influence can be keyed to hand an object from one parent to another over time ([Blender manual: Child Of](https://docs.blender.org/manual/en/latest/animation/constraints/relationship/child_of.html)).

The only Blender add-on that wraps fingers automatically is a paid one with no stated licence ([Digital Production](https://digitalproduction.com/2026/07/07/quick-finger-collision-for-blender/)).

We therefore propose a **grasp.py of roughly 200–300 lines**. It works in six parts.

1. **Grip records.** Each prop gets one or more grip records, and each record has a palm frame authored once. Grip types are: power cylinder (bottle), pinch (pencil), sphere (ball), flat box (book), hook (bag handle) and two-hand box.
2. **Reach.** The arm's IK target is the palm frame in world space.
3. **Base pose.** The grip type picks an open and a closed pose from a library of six to eight hand poses. We author them ourselves on the kit fingers, or retarget them from Storm with a credit line.
4. **Curl to contact.** Each finger steps from open toward closed until its segments touch the prop's BVH tree, minus a skin offset of about 2–4 mm. The thumb goes last so it opposes the fingers.
5. **Same answer everywhere.** Each finger's final curl value is stored in the shot plan, so the CPU-side check and the render agree. This fits the engine's existing plan-then-bake split in contactplan.py and the touch solver.
6. **Cartoon timing.** Open the fingers wider four to six frames before contact. Overshoot the curl by 5–10% for a frame or two, then settle.

Two-handed props follow one lead hand while the second hand reaches by IK to a second grip frame. This avoids the problem of parenting a prop to a single bone ([static mesh sockets](https://mugenmelon.github.io/static-mesh-sockets.html)).

Hands are only half of contact. The same pass should do five more things:

- lock feet during contact windows found from foot height and speed (DeepMotion's modes, reproduced);
- test body and prop meshes for overlap with the BVH tree, and push IK targets or the root out along the separation direction;
- hand released props to Blender's rigid-body physics for drops and bounces;
- fit the centre of mass to a parabola under gravity on airborne frames, as Cascadeur does;
- emit a contact-event list (frame, type, body part, prop, impact speed) for the sound layer, plus a QC report giving maximum penetration depth and foot slide in centimetres, failing any shot above a threshold.

Order matters: run the cartoon timing filters first and the contact pass last, because overshoot brings back sliding and penetration.

| Rank | Option | Licence | 4 GB / CPU fit | Integration path |
|---|---|---|---|---|
| 1 | Own grasp.py and contact pass (BVH tree, IK, Child Of, rigid body, centre of mass) | Clean | CPU, seconds per shot | New module beside contactplan.py; bake through the existing Baker; emit contact events |
| 2 | Quaternius base characters plus animation-library fingers (kit path) | Clean (CC0) | About 14k triangles; trivial | Replace the constant finger pose in kitdrive.py with grip poses |
| 3 | Thumb-plus-finger chains on vinyl toys (own bones or scripted Rigify) | Clean (Rigify is a GPL tool inside Blender) | CPU | Procedural rig builder; same grasp.py |
| 4 | Godot XR Tools grab-point design | Clean (MIT); copy the design, not the code | Not applicable | Data model for grip records |
| 5 | Storm hand-pose library | CC-BY, needs a credit line | Heavy rig costs RAM and CPU, not VRAM | Retarget 6–8 poses; add credit to the ledger |
| 6 | MPFB2 bodies and face packs | Core assets CC0; face packs need sign-off | Fine | Headless script, export glTF to the cache; confirm pack licence first |
| 7 | VRoid via the VRM add-on | Risky clause | Fine | Only hand-made, fixed characters, or not at all |
| Excluded | GRAB, MANO, ARCTIC, DexYCB, Quick Finger Collision (paid), Ready Player Me, Mixamo as an engine dependency | | | |

## Five cheap layers turn library clips into cartoon acting

The clean motion pool is small, and none of it contains cartoon moves.

- **Quaternius Universal Animation Library 1 and 2** are CC0 and use the same skeleton as the base characters ([UAL](https://quaternius.com/packs/universalanimationlibrary.html); [UAL2](https://quaternius.com/packs/universalanimationlibrary2.html)). The installed free tiers hold 43 actions each. Only a handful have cartoon value, such as Idle_No_Loop, Yes, Hit_Head, Jump_Start, Slide, Roll and PickUp_Table ([config/assets.yaml](file:///C:/Users/ziamu/OneDrive/Desktop/AI%20ENGINEERING/ANIMATIONS_BUILDER/animationforge/config/assets.yaml)). The paid Source tiers are also CC0 and are the cheapest legal way to roughly triple the library ([itch.io UAL](https://quaternius.itch.io/universal-animation-library)).
- **CMU's mocap database** may be included in commercially sold products but not resold as data. One popular FBX conversion relabels it CC BY-NC, so avoid that copy ([UPenn mirror](https://fling.seas.upenn.edu/~mocap/cgi-bin/i.php); [4TU](https://data.4tu.nl/datasets/0448aab2-3332-449f-a8e2-d208cb58c7df)).
- **100STYLE** is CC BY 4.0 and useful for walk styles, with a credit line ([100STYLE](https://ianxmason.github.io/100style)).
- **Mixamo** is royalty-free for films but forbids redistribution and machine-learning training, so it is allowed but not preferred ([Adobe community FAQ](https://community.adobe.com/questions-696/mixamo-faq-licensing-royalties-ownership-eula-and-tos-589400)).
- **Excluded:** Bandai Namco's dataset, Ubisoft's LaFAN1 and AMASS are non-commercial ([Bandai Namco](https://github.com/BandaiNamcoResearchInc/Bandai-Namco-Research-Motiondataset/blob/master/README.md); [LaFAN1](https://github.com/ubisoft/ubisoft-laforge-animation-dataset); [AMASS](https://amass.is.tue.mpg.de/license.html)).

One practical trap: UAL is authored at 30 fps, and Quaternius once had to fix files exported at 24 fps that played too slowly ([itch.io UAL](https://quaternius.itch.io/universal-animation-library)). Resample clips by time, not by frame index.

Generated motion barely passes the licence gate. HumanML3D, the training set behind MoMask, T2M-GPT and MDM, is built from AMASS, so those models inherit a non-commercial chain ([HumanML3D](https://github.com/EricGuo5513/HumanML3D)). NVIDIA's Kimodo is the exception:

- its code is Apache-2.0;
- its SOMA-skeleton weights are under the NVIDIA Open Model License and marked commercially usable;
- it accepts keyframe and hand-and-foot constraints;
- it needs under 3 GB of VRAM if its text encoder runs on the CPU, against about 17 GB fully on the GPU ([Kimodo README](https://raw.githubusercontent.com/nv-tlabs/kimodo/58e781898b3d7e328a676a75d3e338c45dce3ad9/README.md); [quick start](https://research.nvidia.com/labs/sil/projects/kimodo/docs/getting_started/quick_start.html)).

There are three catches. Its own card says it cannot produce cartoon or physically implausible motion. It was trained on BONES-SEED, whose licence we could not read. And its text encoder's licence is unknown ([Kimodo card](https://huggingface.co/nvidia/Kimodo-SOMA-SEED-v1.1)). That makes it a sign-off-and-test item, for realistic base acting only. Tencent's HY-Motion needs 24–26 GB and does not apply in the EU, UK or South Korea ([HY-Motion](https://github.com/Tencent-Hunyuan/HY-Motion-1.0); [issue #49](https://github.com/Tencent-Hunyuan/HY-Motion-1.0/issues/49)). For video-to-motion, MediaPipe Pose is Apache-licensed and runs in real time on the CPU ([MediaPipe Pose](https://developers.google.com/edge/mediapipe/solutions/vision/pose_landmarker); [model card](https://developers.google.cn/static/ml-kit/images/vision/pose-detection/pose_model_card.pdf)). It lets us act out a beat on a webcam for timing reference. FreeMoCap is AGPL, so it is out ([FreeMoCap](https://pypi.org/project/freemocap)).

The **twelve principles of animation** come from Disney's Thomas and Johnston: squash and stretch, anticipation, staging, straight-ahead versus pose-to-pose, follow-through and overlap, slow in and slow out, arcs, secondary action, timing, exaggeration, solid drawing and appeal ([GWU summary](https://icg.gwu.edu/sites/g/files/zaxdzs6126/files/downloads/12principles_2.pdf)). Most of them reduce to signal processing on *F-curves*, Blender's per-channel animation curves. Five layers cover most of the principles on the CPU.

1. **Springs** give overshoot and settle. Daniel Holden's halflife springs are stable at any time step and MIT-licensed ([Holden](https://theorangeduck.com/page/spring-roll-call); [LICENSE](https://raw.githubusercontent.com/orangeduck/Spring-It-On/main/LICENSE)). t3ssel8r's three-parameter system (frequency, damping, initial response) produces anticipation when the response parameter is negative ([second-order dynamics notes](https://chemicalcrux.github.io/vrc-docs/docs/code/best.crux.animator-dynamics/sources/second-order-dynamics)).
2. **The Cartoon Animation Filter** subtracts a smoothed second derivative from any motion curve. The negative parts of that subtraction create anticipation before each acceleration and follow-through after it. Its authors used a strength of 3 on mocap and kept feet planted by shifting the root. They produced squash by scaling the whole figure by the ratio of filtered to unfiltered height ([Wang et al. 2006](https://grail.cs.washington.edu/wp-content/uploads/2015/08/wang-2006-tca.pdf)).
3. **Overlap** comes from delaying each joint down a chain by a frame or two and springing it. This is the procedural form of "staggered poses" ([Coleman et al.](https://dgp.toronto.edu/~patrick/papers/staggeredPosesSca08/index.html)).
4. **Stepping and idle life** use Blender's Stepped Interpolation and Noise modifiers ([Blender manual](https://docs.blender.org/manual/en/latest/editors/graph_editor/fcurves/modifiers.html)), echoing Perlin's noise-driven puppets ([Perlin 1995](https://ieeexplore.ieee.org/document/468392)).
5. **Mesh-level squash and smears.** Velocity Skinning adds squash and floppy lag to the mesh, and an archived copy of its code is MIT ([arXiv](https://arxiv.org/abs/2104.04934); [Software Heritage](https://archive.softwareheritage.org/swh:1:cnt:64fe1a3581717e9ede8fe2bc7d9235d400d2693a)). Smears can come from the SMEAR method, but its GPL add-on is unverified on Blender 5.2, and one user reported a TypeError on 5.2.1 ([Blender Extensions: SMEAR](https://extensions.blender.org/add-ons/smear/)).

The spring and jiggle add-ons on Blender's extension site are GPL-3.0, so we reimplement the maths rather than copying their code ([Wiggle 2](https://extensions.blender.org/add-ons/wiggle-2/)).

The recommended order of passes on each shot is:

1. base clip or beat poses;
2. pose-to-pose timing, with holds and knee-jerk cuts;
3. anticipation and overshoot;
4. overlap;
5. squash that keeps volume (scale a bone by *s* along its length and by 1/√*s* across it, clamped to about 0.6–1.6, with about 2 allowed on a single wild-take frame);
6. idle noise during holds;
7. stepping on twos at render time only, with "ones" windows marked for takes, smears and fast hits;
8. the contact pass, last.

Our starting take template is derived from the sources above, is meant to be tuned on renders, and is not measured from the films:

- start hold: 6–12 frames;
- anticipation squash, easing in: 4–8 frames;
- accent, popped on ones: 1–2 frames;
- overshoot: 1–2 frames;
- settle: 2–4 frames;
- a hold with "life": 12–48 frames.

Every reaction should begin within five frames of its cause, following Avery's rule ([Cartoon Brew](https://www.cartoonbrew.com/classic/a-thrilling-tour-through-the-history-of-wild-takes-in-animation-243744.html)). Spence's contrast between soft eases and hard cuts is exactly what a library of constant-speed clips loses. It is why our current results read as "procedural".

Poses also need checking. Guay, Cani and Ronfard gave the line of action a mathematical definition and optimised 3D characters to match a 2D curve ([HAL](https://hal-univ-tlse3.archives-ouvertes.fr/INRIA/hal-00861503)). Teaching sources add more checks ([UW CSE 459](https://courses.cs.washington.edu/courses/cse459/10wi/reading/posing.pdf); [Smarthistory](https://smarthistory.org/technique/contrapposto)):

- *contrapposto*, where hips and shoulders counter-rotate as weight shifts onto one leg;
- a clear silhouette;
- asymmetry;
- avoiding *twinning*, where both limbs mirror each other.

No published metric scores cartoon appeal. We propose a pose lint run on every beat:

- fit a curve through the projected spine and penalise a straight vertical one;
- measure how far the shoulders tilt against the hips;
- flag arms that mirror each other within 10°;
- render a 128-pixel black silhouette from the shot camera to catch arms hidden inside the torso in wide shots.

| Rank | Option | Licence | 4 GB / CPU fit | Integration path |
|---|---|---|---|---|
| 1 | Springs (Holden halflife; frequency-damping-response system), reimplemented | Clean | CPU, milliseconds | NumPy pass over baked F-curves, before the contact pass |
| 2 | Anticipation keys and take generator driven by the beat list | Clean (own) | CPU | Beat compiler emits take beats into the acting layer |
| 3 | Stepped interpolation on twos with "ones" windows; Noise modifier for holds | Clean (built-in) | CPU | Applied at render; windows come from beats |
| 4 | Squash that keeps volume; optional Velocity Skinning port | Clean (own; MIT) | CPU or Geometry Nodes | Bone-scale keys; optional mesh pass |
| 5 | Cartoon Animation Filter as an optional "cartoonify" pass on mocap | Clean algorithm; patent status unchecked | CPU | Per-channel convolution with root fix for feet |
| 6 | Pose lint (line of action, contrapposto, twinning, silhouette) | Clean (own) | CPU plus a 128 px EEVEE render | Runs on each beat pose before baking |
| 7 | Quaternius UAL1 and UAL2, plus paid Source tiers | Clean (CC0) | Not applicable | Already wired; buy Source tiers |
| 8 | CMU (original terms), 100STYLE | Sign-off (CMU custom notice); CC-BY with credit | Not applicable | Existing retarget path; credit ledger |
| 9 | MediaPipe Pose webcam acting | Clean (Apache) | CPU, real time | forge-motion video_to_motion |
| 10 | Kimodo-SOMA-SEED | Sign-off (NVIDIA licence; dataset licence unread) | Under 3 GB claimed, untested | Separate venv; retarget SOMA to the 65-bone rig |
| Excluded | MoMask, T2M-GPT, MDM (AMASS chain), HY-Motion, Bandai Namco, LaFAN1, FreeMoCap, SMPL-based pose estimators, Cascadeur Free; GPL jiggle code copied into our modules | | | |

## A dozen shape keys under the decals give faces mass

Our heads carry 2D decal faces: eye, brow and mouth cells in a texture atlas, swapped by UV offset on a rigid head (toonface.py). That is closer to feature practice than it looks. Shirogumi kept many readable graphic elements in materials. The VRM avatar standard formalises the same idea as a "texture transform" binding beside shape-key and material-colour bindings. It also has override flags that let a strong emotion block blinks or mouth shapes ([VRM 1.0 expressions](https://github.com/vrm-c/vrm-specification/blob/master/specification/VRMC_vrm-1.0/expressions.md)). Blender Studio's 2025 proposal for stylised faces uses shape keys for lips, mouth corners, cheeks and brows, and bones only for the jaw and eyes ([Blender Studio](https://studio.blender.org/blog/proposal-facial-rigging-with-shape-keys)).

The missing piece is *mass*: the head itself never deforms. About 10–14 shape keys would let it deform under the decals:

- jaw open;
- mouth wide and mouth narrow;
- cheek squash for smiles;
- brow up, down and in;
- eye wide and eye squint around the socket;
- cheek puff;
- head squash and head stretch.

Naming them to Apple's ARKit convention costs nothing and keeps blendshape tools such as Audio2Face open for later ([Apple ARKit](https://developer.apple.com/documentation/arkit/arfaceanchor/blendshapelocation); [Audio2Face paper](https://arxiv.org/html/2508.16401v1)).

No free, permissively licensed tool generates such keys for an arbitrary head. The ARKit generators we found are paid add-ons ([FaceKeys](https://superhivemarket.com/products/facekeys); [Faceit](https://superhivemarket.com/products/faceit?search_id=42601646)). The realistic two-week route has three steps:

1. generate the keys in a bpy script on a master toon head, from geometric region rules;
2. copy them to similar heads with the Surface Deform modifier and its "save as shape key" option ([Blender manual: Surface Deform](https://docs.blender.org/manual/en/latest/modeling/modifiers/deform/surface_deform.html); [docboard note](https://lists.blender.org/pipermail/bf-docboard-svn/2020-August/000443.html));
3. drive both the decal cells and the keys from shared, VRM-style channels.

A lattice around the head handles take squash and stretch on any mesh. Two Shirogumi tricks are cheap to copy: drive a mouth-corner correction from the angle between camera and head, and darken the lid material as the eyes close.

Lip-sync stays on Rhubarb. It is MIT-licensed with BSD-licensed recognition parts, runs on the CPU, and outputs Preston Blair-style mouth shapes A to H plus a rest shape X. Passing it the script text improves reliability ([Rhubarb](https://github.com/DanielSWolf/rhubarb-lip-sync); [LICENSE](https://raw.githubusercontent.com/DanielSWolf/rhubarb-lip-sync/master/LICENSE.md)). The upgrade is in how those shapes drive the face:

- **Jaw weights.** Map each shape to a decal cell plus a jaw weight, for example closed A at 0, wide D at 0.7 and puckered F at 0.15.
- **Lead and clean-up.** Lead the mouth one to two frames ahead of the sound, and drop isolated single-frame shapes, as Jason Osipa's *Stop Staring* teaches ([O'Reilly](https://www.oreilly.com/library/view/stop-staring-facial/9780470609903/ch04.html)).
- **Loudness.** Open the jaw wider for louder speech, in the spirit of JALI's separate jaw and lip actions ([JALI](https://dgp.toronto.edu/~elf/JALISIG16.pdf)).
- **Stress accents.** whisper.cpp (MIT) word times plus CMUdict (BSD-2) stress marks let brows and nods land on stressed syllables ([whisper.cpp](https://github.com/ggml-org/whisper.cpp); [CMUdict](https://github.com/cmusphinx/cmudict)).

The Montreal Forced Aligner is the precise optional upgrade. Its code is MIT, and its English models are CC BY 4.0, so they need a credit ([MFA](https://github.com/MontrealCorpusTools/Montreal-Forced-Aligner); [model licences](https://montreal-forced-aligner.readthedocs.io/en/latest/user_guide/models/model_versions.html)).

NVIDIA's Audio2Face-3D is the stretch option. Its SDK is MIT, its models are under the NVIDIA Open Model License, and version 2.3 uses about 0.6 GB for eight tracks. On the other hand, it needs CUDA 12.8 and TensorRT 10.13, has no Blender plug-in, and was trained on realistic faces, so it will under-act a cartoon ([SDK README](https://raw.githubusercontent.com/NVIDIA/Audio2Face-3D-SDK/main/README.md); [paper](https://arxiv.org/html/2508.16401v1)). Allosaurus is GPL-3.0 and NeuroSync is revenue-capped, so both are out ([Allosaurus listing](https://kandi.openweaver.com/python/xinjli/allosaurus); [NeuroSync](https://github.com/marnec/NeuroSync_Local_API)).

Eyes are where a face looks alive, and the research gives rules we can code directly.

- **Blink rate.** People blink about 17 times a minute at rest, 26 in conversation and 4.5 while reading ([Bentivoglio 1997](https://pubmed.ncbi.nlm.nih.gov/9399231/)).
- **Blinks on gaze shifts.** The lid-closing muscle fires in 97% of gaze shifts larger than 33° ([Evinger 1994](https://researchconnect.stonybrook.edu/en/publications/not-looking-while-leaping-the-linkage-of-blinking-and-saccadic-ga/)).
- **Blink shape.** Real blinks close fast and open slowly. A cartoon head was rated most natural with a full-closure blink lasting seven frames at 30 fps ([Trutoiu et al. 2011](https://la.disneyresearch.com/wp-content/uploads/Modeling-and-Animating-Eye-Blinks-Paper.pdf)).
- **Saccades.** Statistical models of *saccades* (quick eye darts) were rated more realistic than static or random eyes ([Eyes Alive](https://repository.upenn.edu/hms/51)).
- **Eye controls.** Blue Sky lets animators squash and rotate iris and pupil independently, and controls highlights in compositing ([Blue Sky talk](https://history.siggraph.org/wp-content/uploads/2022/09/2017-Talks-Lopez_The-Eyes-Have-It-Comprehensive-Eye-Control-for-Animated.pdf)).

For our decal eyes, that translates into six features:

- a blink scheduler using those rates, with a forced blink on big head turns;
- a blink shape that closes in 2 frames and opens in 3–4 at 24 fps, with blinks blocked during a take hold;
- one- to two-frame eye darts;
- a catchlight layer that stays fixed to the key light, not the pupil;
- a pupil-scale channel for fear or affection;
- upper lids that follow where the eyes look up or down.

We could not retrieve the exact Eyes Alive parameters, so the dart intervals are craft defaults.

| Rank | Option | Licence | 4 GB / CPU fit | Integration path |
|---|---|---|---|---|
| 1 | Hybrid face: keep decals, add 10–14 procedural mass shape keys with drivers | Clean (own, on built-ins) | CPU; negligible VRAM | toonface.py channels drive the keys; check with expression_sheet renders |
| 2 | Head lattice for takes | Clean (built-in) | CPU | Acting-layer take generator |
| 3 | Rhubarb with script text, mapped to jaw and wide/narrow weights, lead frames, loudness | Clean (MIT/BSD) | CPU | Existing forge_servers/audio/rhubarb plus a new mapping table |
| 4 | Blink and saccade scheduler, catchlight, pupil scale, lid follow | Clean (own) | CPU | acting.py and toonface.py |
| 5 | whisper.cpp plus CMUdict stress accents | Clean (MIT, BSD-2) | CPU | services/audio/align.py |
| 6 | Surface Deform transfer to the rest of the cast | Clean (built-in) | CPU | After the hero head is approved |
| 7 | Montreal Forced Aligner 3.x | Clean code; CC-BY models need credit | CPU | conda env, only if Rhubarb timing visibly fails |
| 8 | Audio2Face-3D v2.3 | Sign-off (NVIDIA licence) | About 0.6 GB; untested on a 3050 | Separate env; ARKit-named keys; exaggerate its output |
| Excluded | Allosaurus (GPL library), NeuroSync, Faceit, FaceKeys and RealFace (paid), MPFB face packs until their licence is confirmed; a Rigify face rig is poor value for decal faces in two weeks | | | |

## Sets read as feature film through materials and light, not polygons

Doraemon's sets worked as finely textured miniatures, so our highest-value set upgrade is real material on the shapes we already have. The free, commercially safe sources are:

- **Poly Haven:** CC0, with a free API that needs no key. Its site terms forbid scraping, and its API terms ask callers to send a unique User-Agent naming their software ([Poly Haven licence](https://polyhaven.com/license); [API terms](https://github.com/Poly-Haven/Public-API/blob/master/ToS.md)).
- **ambientCG:** CC0, with a public API that its single maintainer warns is not stable enough for enterprise use ([ambientCG licence](https://docs.ambientcg.com/license/); [API docs](https://docs.ambientcg.com/api/)).
- **Kenney and KayKit:** CC0 packs ([Kenney](https://kenney.nl/support); [KayKit](https://kaylousberg.itch.io/furniture-bits)).
- **Quaternius:** CC0, or its own QAL licence, which allows films but forbids redistributing the assets as packs or templates ([Quaternius licence](https://quaternius.com/license.html)).
- **Smithsonian 3D:** several thousand CC0 scans, useful for period props ([3d.si.edu](https://3d.si.edu/cc0)).
- **Sketchfab:** needs an account and per-model licence filtering ([Sketchfab](https://sketchfab.com/developers/download-api)).

Put CC0 wood, plaster, fabric and paper materials, with small bevels and edge wear, onto KayKit and Quaternius geometry. Use 1K textures for props and 2K for floors and walls to stay inside 4 GB. That gets the "real but not everyday reality" feel without adding polygons.

MCP servers for Blender are mostly built for interactive sessions. (MCP, the Model Context Protocol, is how Claude calls tools.) The popular blender-mcp is MIT-licensed but has drawbacks:

- it needs Blender's UI running an unauthenticated local socket;
- it sends anonymous telemetry unless an environment variable turns it off;
- several of its generators go through paid or territory-restricted services ([blender-mcp](https://github.com/ahujasid/blender-mcp)).

The official Blender Lab server supports background mode, but only for requests that finish immediately ([Blender Lab MCP](https://projects.blender.org/lab/blender_mcp/raw/branch/main/readme.md)). Our forge-blender server already drives Blender headless, so the only useful part is the asset-fetch logic. We should build that as a fetch_asset tool with a local cache and a licence record for each file.

Image-to-3D barely fits the card:

- **TripoSR** is MIT but uses about 6 GB by default. One community report says its command-line script runs at about 4 GB; that is unverified ([TripoSR](https://github.com/VAST-AI-Research/TripoSR); [triposr.org](https://triposr.org/blog/free-image-to-3d)).
- **TRELLIS** needs 16 GB ([TRELLIS](https://github.com/microsoft/TRELLIS)).
- **SPAR3D** needs 7–10.5 GB under a revenue-capped licence ([SPAR3D](https://huggingface.co/stabilityai/stable-point-aware-3d)).
- **Hunyuan3D** excludes the EU, UK and South Korea ([Hunyuan3D licence](https://huggingface.co/tencent/Hunyuan3D-2/blob/main/LICENSE)).

TripoSR is only worth using for odd background props made from our own concept art.

EEVEE, Blender's real-time renderer, has the tools for warm, bounce-lit frames in 5.x, but version 5.2 changed several of them ([5.2 release notes](https://developer.blender.org/docs/release_notes/5.2/eevee/)):

- screen-space ray tracing was overhauled, and scenes can render **darker than in 5.1**;
- a new Backface option cuts light leaks;
- the Far Thickness setting was removed;
- the shadow pool gained 1.5 GB and 2 GB options;
- EEVEE now uses slightly less video memory.

Other features from recent versions matter too. A *Light Probe Volume* stores bounce light per grid cell; bounce light, or global illumination (GI), is light that reflects off walls onto characters. Its surfel resolution has a huge memory cost, and bakes that do not fit in GPU memory fail ([manual: Light Probe Volume](https://docs.blender.org/manual/en/latest/render/eevee/light_probes/volume.html)). Blender 5.0 renamed the engine ID to BLENDER_EEVEE and added ACES views. It also lets a BLENDER_OCIO environment variable point Blender at our own colour configuration ([5.0 EEVEE notes](https://developer.blender.org/docs/release_notes/5.0/eevee/); [5.0 colour notes](https://developer.blender.org/docs/release_notes/5.0/color_management/)). Since 4.2, world volumes can block the sun to create light shafts, and subsurface scattering supports several radii ([4.2 notes](https://developer.blender.org/docs/release_notes/4.2/eevee/)).

Our proposed lighting recipe is a starting point to A/B test, not a set of sourced settings:

- **Key, fill and practicals.** One large, soft, warm key light: an area light of 0.5–1.5 m, or a wide-angle sun through a window. A cool sky fill from a CC0 HDRI. One or two visible practical lamps.
- **Bounce.** One light probe volume per room, starting around 12×12×6, with walls marked Single Sided to stop leaks.
- **Ray tracing.** Screen-trace at half resolution, with Fast GI, the new Backface option and all three denoisers.
- **Shadows.** A shadow pool of 512 MB to 1 GB, not the new larger options.
- **Depth.** A thin world-volume haze, and a foreground object in most shots, so depth of field (DoF) separates three depth layers.
- **Materials.** Small-radius SSS on skin. A fingerprint or smudge roughness map on vinyl, our version of "future rubber".
- **Colour.** The AgX or ACES 2.0 view, plus a project OCIO look as the film's *LMT* (look modification transform: a fixed colour grade applied in colour management), with light grain.

Existing scripts need their exposure re-checked and any Far Thickness line removed. The NPR (non-photorealistic) route is not ready. Blender's NPR project had no 2026 ship date, and Goo Engine is a GPL fork whose binaries sit behind Patreon ([NPR devtalk](https://devtalk.blender.org/t/npr-project-multi-stage-compositing/40758/1); [CG Channel](https://www.cgchannel.com/2023/07/check-out-goo-engine-blender-for-anime)).

Feature cameras follow rules that change with the story.

- **Pixar.** Inside Out gave the real world imperfect, handheld cameras and the mind world perfect dolly and crane moves. It swapped the two in Act III and saved its widest shot for one climactic place ([Pluralsight](https://www.pluralsight.com/resources/blog/software-development/camera-structure-language-within-inside)). Pixar teaches that choosing a lens is a storytelling decision ([No Film School](https://nofilmschool.com/2016/10/heres-lesson-pixar-how-choose-your-lenses)).
- **Layout practice.** A Sony Imageworks layout artist advises never using the same lens on two consecutive shots ([CG Channel, via search summary](https://www.cgchannel.com/2018/10/10-essential-tips-to-improve-your-cg-layout-work/)).
- **Research.** Researchers have encoded such rules as editing idioms in small state machines and as pattern languages for film editing ([Virtual Cinematographer](https://www.microsoft.com/en-us/research/?p=150986); [Film Editing Patterns](https://hal.archives-ouvertes.fr/hal-01950718)). One 2025 study argues that camera language invented by an LLM is incoherent unless it is grounded in retrieved references ([arXiv 2506.18899](https://arxiv.org/html/2506.18899v1)).

We propose a rule-table planner keyed by beat type. The LLM may propose shots, but the table has a veto. The rules are:

- one establishing wide (about 24–28 mm);
- then two-shots (35–40 mm), over-the-shoulder singles (50–65 mm) and close-ups (75–100 mm);
- one prop insert per scene;
- never the same shot size and lens twice in a row;
- at most one wide per six to eight shots;
- a foreground element in every frame;
- the camera at the child characters' eye level.

The lens ranges are common practice, not a published studio chart.

| Rank | Option | Licence | 4 GB / CPU fit | Integration path |
|---|---|---|---|---|
| 1 | EEVEE 5.2 lighting recipe, light probe volume per room, OCIO film look | Clean (built-in) | GPU: shadow pool at most 1 GB, textures 1K/2K, ray tracing at half resolution | forge-blender set builder and render settings |
| 2 | ambientCG and Poly Haven CC0 materials and HDRIs through their APIs | Clean (CC0) | 1K/2K textures | New fetch_asset in forge-blender with cache, User-Agent and licence ledger |
| 3 | Shot-grammar rule table | Clean (own) | CPU | Director's shot planner; the table vetoes LLM proposals |
| 4 | KayKit, Kenney, Quaternius geometry | Clean (CC0); QAL packs need sign-off | Low-poly | One-time manual download; licence field per pack in assets.yaml |
| 5 | Smithsonian CC0 scans | Clean | Probably heavy; decimate first | Manual, hero props only |
| 6 | TripoSR for unique background props | Clean (MIT) | About 6 GB default; about 4 GB reported, untested | Offline, from our own concept art |
| 7 | Wan2.2-Fun-5B-Control set restyle | Apache per secondary sources; verify the model card | 5–6 GB reported, too tight | Sets only, characters masked; defer |
| Excluded | Hunyuan3D, TRELLIS (size), SPAR3D (size, revenue cap), Sketchfab NC/SA/ND models, blender-mcp inside the render loop, Goo Engine | | | |

## Hits land on the frame because the engine already knows the frame

Bradley's method automates well because we already have the bar sheet. The tempo fit works like this:

1. Collect the hit times in each music cue: impacts, takes, gag frames and cuts.
2. Grid-search a tempo within a range that suits the mood, plus a starting offset.
3. Accept a tempo when every strong hit lands within **one frame of a beat** (±42 ms at 24 fps).
4. If no tempo fits, split the cue at the worst hit, or allow a short slowdown into it.

Frans Absil's free calculator ranks tempos the same way, by RMS timing error. It warns that many close events push the result toward implausibly high tempos ([Absil](https://fransabsil.nl/htm/eventhit.htm)). The Python tool midicuer solves a tempo per cue but has no licence file, so we use it only as a design reference ([midicuer](https://github.com/Tagirijus/midicuer)).

Each event then triggers a short MIDI phrase, or *stinger*:

- **Bonk:** a full-orchestra hit with timpani and cymbal.
- **Fall:** a glissando or slide whistle that starts one to two seconds before the impact.
- **Take:** a muted-brass sting followed by a rest.
- **Sneaking:** pizzicato strings and staccato bassoon.
- **Gasp:** a dissonant cluster chord, in the spirit of the Petrushka chord Bradley used for Jerry's horror ([Tralfaz](https://tralfaz.blogspot.com/2017/01/cartoon-composer-scott-bradley.html)).

Each character also gets a two-bar theme. Our CC-BY library music and ACE-Step songs can carry the mood underneath, but frame-accurate hits must come from MIDI, not generative audio.

The rendering stack is clean if each part runs as a separate program.

- **Samples.** VSCO 2 Community Edition and the Versilian Community Sample Library provide CC0 orchestral and percussion samples in SFZ format, a text format that maps audio samples to notes ([VSCO 2 CE](https://github.com/sgossner/VSCO-2-CE); [VCSL](https://github.com/sgossner/VCSL)).
- **Renderer.** sfizz_render (BSD-2) renders a MIDI file through an SFZ instrument to WAV from the command line ([sfizz_render](https://man.archlinux.org/man/sfizz_render.1.en)).
- **Drafts.** FluidSynth (LGPL) renders quick General MIDI drafts through the MIT-licensed FluidR3_GM or MuseScore_General SoundFonts ([FluidSynth man page](https://man.archlinux.org/man/fluidsynth.1); [Debian copyright](https://sources.debian.org/copyright/license/fluid-soundfont/3.1-1); [MuseScore](https://musescore.org/en/handbook/3/soundfonts-and-sfz-files)).
- **Ducking.** Ducking, automatically lowering music under dialogue, is a single FFmpeg filter, sidechaincompress, which lowers one input according to the level of another ([FFmpeg](https://ffmpeg.org/ffmpeg-filters.html#sidechaincompress)). We propose the voice as the controlling input, a ratio of 4–8 and a release of 250–400 ms, with no ducking on any stinger that lands on a hit.

What to avoid:

- **Spotify's Pedalboard** is GPL-3.0, so it must not be imported into our Python code ([Pedalboard](https://pypi.org/project/pedalboard)).
- **Virtual Playing Orchestra** mixes in CC BY-SA samples ([VPO](https://virtualplaying.com/virtual-playing-orchestra/)).
- **Sonatina** uses the retired Sampling+ licence ([CC Sampling+](https://creativecommons.org/licenses/sampling+/1.0/)).
- **Spitfire LABS** now lives inside the Splice plug-in ([KVR](https://www.kvraudio.com/news/spitfire-audio-labs-evolves---introducing-splice-instrument-free-vst3-au-and-aax-64929)).

For sound effects, the sources sort into safe, conditional and excluded.

- **Safe.** Kenney's Impact Sounds (130 files) are CC0 ([Kenney Impact Sounds](https://kenney.nl/assets/impact-sounds)). Freesound sounds filtered to CC0 are safe when a person downloads them by hand ([Freesound FAQ](https://freesound.org/help/faq/)).
- **Freesound's API is off-limits.** Its terms allow free use only for non-commercial purposes, so our commercial pipeline must never call it ([API terms](https://freesound.org/docs/api/terms_of_use.html)).
- **Sonniss GDC bundles** total about 207 GB. They allow use in commercial video without credit, but forbid redistributing the sounds as packs and using them for AI training ([Sonniss licence](https://sonniss.com/gdc-bundle-license/); [Sonniss](https://sonniss.com/gameaudiogdc)).
- **Google's Actions sound library** has the richest classic-cartoon set we found: 70 sounds, including boings, slide whistles, a falling whistle and a xylophone tiptoe. The page carries a CC BY 4.0 notice, but it is not clear whether that covers the audio files themselves ([Google sound library](https://developers.google.com/assistant/tools/sound-library/cartoon)).
- **Excluded.** BBC RemArc is non-commercial ([CineD](https://www.cined.com/bbc-gives-away-16000-sound-effects-for-free/)). OpenGameArt blocks AI crawlers, ClaudeBot included ([robots.txt](https://opengameart.org/robots.txt)).

Most classic cartoon effects can be synthesised in a few lines of numpy, with no licence burden. Andy Farnell's *Designing Sound* builds a boing from a clamped bar's modal ratios (1, 6.267, 17.55, 34.39) plus a 5 Hz vibrato ([MIT Press companion](https://mitp-content-server.mit.edu/books/content/sectbyfn/books_pres_0/8375/designing_sound.zip/practical10.html)). sfxr (MIT) shows a complete parameter set for game blips ([sfxr](https://www.drpetter.se/project_sfxr.html)). Slide whistles, falling whistles, zips, pops, bonks and squeaks are just pitch glides, filtered noise bursts and decaying tones, and each can be timed to end on the impact frame.

Generative sound effects mostly fail the gate:

- **MMAudio**'s weights are CC-BY-NC ([MMAudio](https://github.com/hkchengrex/MMAudio)).
- **AudioLDM 2** is CC-BY-NC-SA ([AudioLDM 2](https://huggingface.co/cvssp/audioldm2)).
- **TangoFlux** is research-only ([TangoFlux](https://github.com/declare-lab/TangoFlux)).
- **HunyuanVideo-Foley** excludes the EU, UK and South Korea ([HunyuanVideo-Foley](https://huggingface.co/tencent/HunyuanVideo-Foley/blob/main/LICENSE)).
- **Sony's Woosh** weights are non-commercial ([Woosh](https://huggingface.co/AEmotionStudio/woosh-models/blob/main/README.md)).
- **ThinkSound** is tagged Apache-2.0 on Hugging Face, but its GitHub page forbids commercial use, so we treat it as excluded ([ThinkSound GitHub](https://github.com/FunAudioLLM/ThinkSound)).

The one remaining candidate is Stability's Stable Audio 3 Small-SFX. It is built for laptops and weighs about 374–581 MB as a quantised GGUF file. Its Community License is free below US$1M annual revenue, requires registering commercial use, and adds Gemma terms for the text encoder ([Stability licence](https://stability.ai/community-license-agreement); [GGUF card](https://huggingface.co/thepatch/stable-audio-3-small-sfx-GGUF); [announcement](https://stability.ai/news-updates/meet-stable-audio-3-the-model-family-built-for-artistic-experimentation-with-open-weight-models)). If it is signed off, use it offline to build a curated effects bank that a person auditions, never at episode time.

| Rank | Option | Licence | 4 GB / CPU fit | Integration path |
|---|---|---|---|---|
| 1 | Event-driven Foley from the contact-event list | Clean (own) | CPU | Contact pass events into forge-audio mix |
| 2 | numpy cartoon effect synth (boing, slide whistle, zip, pop, bonk, squeak) | Clean (own; published ratios are facts) | CPU | An sfx(kind, duration, pitch, seed) function in services/audio |
| 3 | Hit-point tempo solver, MIDI stinger templates, character themes | Clean (own) | CPU | Reads the shot timeline; writes one .mid per stem |
| 4 | sfizz_render with VSCO 2 CE and VCSL | Clean (BSD-2 program; CC0 samples) | CPU | Subprocess; confirm a Windows build exists |
| 5 | FluidSynth CLI with FluidR3_GM or MuseScore_General | LGPL as a separate program; MIT fonts | CPU | Draft renders |
| 6 | Kenney Impact Sounds; hand-picked Freesound CC0 | Clean (CC0) | Not applicable | assets/sfx with a JSON provenance manifest |
| 7 | FFmpeg sidechaincompress ducking | Separate program | CPU | forge-audio mix |
| 8 | Sonniss GDC bundles | Sign-off (custom; no AI training, no redistribution) | Not applicable | Local library only, never in a public repo |
| 9 | Google cartoon sound set | Sign-off (unclear whether the CC BY notice covers the files) | Not applicable | Manual download after terms are read |
| 10 | Stable Audio 3 Small-SFX | Sign-off (Stability Community, under US$1M, Gemma terms) | Fits (374–581 MB GGUF) | Offline bank through sa3.cpp (MIT); Small-SFX support in sa3.cpp unconfirmed |
| Excluded | Freesound API, BBC RemArc, MMAudio, AudioLDM 2, TangoFlux, ThinkSound, HunyuanVideo-Foley, AudioX, Woosh, VPO BY-SA samples, Sonatina, Spitfire LABS/Splice, Pedalboard imported in-process | | | |

## Voices gain most from a faster engine and designed references

Our voice engine has a maintenance problem, not a licence problem. Resemble AI retired Chatterbox in August 2026. The MIT code remains public as an archive with no further updates ([Chatterbox](https://github.com/resemble-ai/chatterbox)), so we should pin the package and keep a snapshot of the weights. The same package includes **Chatterbox-Turbo**, a 350M-parameter English model. Its speech decoder was distilled from ten steps to one, and it supports [laugh], [chuckle] and [cough] tags natively ([Turbo card](https://huggingface.co/ResembleAI/chatterbox-turbo)). NVIDIA's model card puts Turbo at about 2.3 GB, while users report 4.5–5 GB, so we must measure it on the 3050 ([NVIDIA card](https://docs.nvidia.com/ace-for-games/chatterbox-tts/nvigi-chatterbox-model-card.html); [growwstacks](https://growwstacks.com/blog/local-ai-voice-model-beats-paid-tts-chatterbox-turbo/)). Our own logs put the current Chatterbox setup at about 3.8 GB and 25–30 seconds a line. For expressive delivery, the original model's guidance is exaggeration of about 0.7 or more with cfg_weight about 0.3, bearing in mind that high exaggeration speeds speech up ([Chatterbox](https://github.com/resemble-ai/chatterbox)). The Turbo card does not say whether Turbo accepts the same controls.

Child voices are the hardest part, and no model card claims to produce one. The best route is **design, then clone**. A voice-design model creates an original 10–15-second reference clip for each character and mood. Every line is then generated by Chatterbox cloning from that clip. No real person's voice is involved, and each character sounds the same across episodes. Two models can do the design step:

- **Qwen3-TTS** (Apache-2.0, January 2026) takes voice instructions in plain language. Its README even shows a childlike, high-pitched, playful example. Its 1.7B VoiceDesign model is borderline on 4 GB, so we would run it once, offline ([Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS); [technical report](https://arxiv.org/html/2601.15621)).
- **Ming-3.0-tts-0.5B** (MIT, October 2026) adds voice design, emotion and pitch control, plus 14 non-verbal tags. It ranks fourth among open-weight models on the Artificial Analysis arena, with an Elo score of 1179 against Chatterbox's 1019. Nobody has yet reported running it on Windows or within 4 GB ([Ming card](https://huggingface.co/inclusionAI/Ming-3.0-tts-0.5B); [Artificial Analysis](https://artificialanalysis.ai/text-to-speech/leaderboard/open-weights)).

Raising pitch alone produces a chipmunk, not a child. Voice actors make child voices by making their vocal tract sound smaller ([Acoustics.org](https://acoustics.org/2pscb4-the-science-of-voice-acting-colette-feehan/)). So the post-processing step should raise *formants* (the resonances that tell the ear how big the vocal tract is) as well as pitch. pyworld, a wrapper for the modified-BSD WORLD vocoder, splits speech into pitch and spectral envelope, so each can be shifted on its own ([WORLD](https://github.com/mmorise/World); [pyworld](https://pypi.org/project/pyworld/)). The exact envelope-warp recipe is our own inference and has not been tested on listeners.

Other routes rank lower.

- **RVC** is MIT, with a base model trained on CC-BY VCTK data. It needs about ten minutes of clean speech per voice, which we could generate from the designed references. Never use community RVC models downloaded from the internet ([RVC](https://github.com/RVC-Project/Retrieval-based-Voice-Conversion-WebUI); [VCTK](https://huggingface.co/datasets/CSTR-Edinburgh/vctk)).
- **CPU backups.** Kokoro (Apache) and Gradium's Phonon 31M (Apache) stay as fallbacks. Phonon's 40M models are CC BY-NC and must not be used ([Kokoro](https://huggingface.co/hexgrad/Kokoro-82M); [Gradium](https://gradium.ai/blog/release-phonon-open-weight)).
- **Flagged.** Dia carries research-and-education wording, Orpheus inherits Llama terms, and IndexTTS uses a custom bilibili licence ([Dia](https://github.com/nari-labs/dia); [Orpheus](https://huggingface.co/canopylabs/orpheus-3b-0.1-ft); [IndexTTS licence](https://github.com/index-tts/index-tts/blob/main/LICENSE)).
- **Excluded.** Spark-TTS, Voxtral and Higgs Audio are non-commercial or gated ([Spark-TTS](https://huggingface.co/SparkAudio/Spark-TTS-0.5B); [Voxtral](https://arxiv.org/abs/2603.25551); [Higgs v2 licence](https://huggingface.co/bosonai/higgs-audio-v2-generation-3B-base/blob/main/LICENSE)).

On disclosure, the EU AI Act's Article 50 obligations took effect on 2 August 2026. For clearly fictional works, a notice that does not get in the way, such as a line in the end credits, is enough ([DLA Piper](https://www.dlapiper.com/en-gb/insights/publications/2026/08/the-eus-new-guidelines-on-ai-transparency)). Chatterbox output already carries Resemble's PerTh watermark.

| Rank | Option | Licence | 4 GB / CPU fit | Integration path |
|---|---|---|---|---|
| 1 | Chatterbox-Turbo for lines; tagged efforts bank (laughs, gasps) | Clean (MIT); unmaintained, so pin | About 2.3 GB claimed, 4.5–5 GB reported; measure | Same tools/voice venv; Turbo class switch and tag passthrough in delivery.py |
| 2 | Design-then-clone references with Qwen3-TTS VoiceDesign | Clean (Apache) | Borderline; run once offline | Small new venv; per-mood reference clips for each character |
| 3 | pyworld formant and pitch post-processing for kids and puppy | Clean (modified BSD) | CPU | services/audio, after TTS and before the mix |
| 4 | Ming-3.0-tts-0.5B trial | Clean (MIT) | Probably fits; unverified | Own venv; A/B against Turbo on 10 lines |
| 5 | Chatterbox voice conversion to unify timbre | Clean (MIT) | Fits | Already in the venv |
| 6 | Kokoro, Phonon 31M, Chatterbox-Nano | Clean (Apache; MIT) | CPU | Kokoro already wired |
| 7 | RVC character models trained on designed voices | Clean (MIT; CC-BY base data) | Fits | Separate tool; about 10 minutes of audio per character |
| Excluded | F5-TTS, XTTS-v2, Spark-TTS, Voxtral, Fish Audio, Higgs v2/v3, VibeVoice, Phonon 40M; Dia, Orpheus, CSM, IndexTTS only after a licence ruling | | | |

## Eleven working days buy five upgrades on one demo episode

Added together, the per-area plans in our research come to roughly a month of work for one engineer. The full face plan alone was sized at two weeks. So the window forces a choice. The schedule below assumes one engineer working with Claude Code. It favours work that:

- touches every shot;
- runs on the CPU;
- sits entirely inside the allowlist;
- feeds the next step.

The contact pass produces the events that the Foley and music layers consume, and the timing layer has to run before the contact pass. Every GPU model (Turbo, Qwen3-TTS, EEVEE renders) must run one at a time on a 4 GB card, so the designed voice references are generated as background GPU jobs during the CPU-heavy coding days.

| Working day | Date | Deliverable | Done when |
|---|---|---|---|
| 1 | Tue 24 Nov | Baseline render of one demo episode with QC numbers (penetration depth, foot slide, seconds per frame, peak VRAM); licence ledger in docs/LICENSING.md; Turbo VRAM and speed test | Numbers recorded for the before/after comparison |
| 2–4 | 25–27 Nov | grasp.py and contact pass: grip records, 6–8 grip poses, BVH curl-to-contact, attach and release, foot lock, separating overlapping meshes, centre-of-mass fix, event list. Background GPU job: designed voice references | Props gripped in three test shots; QC thresholds pass |
| 5–6 | 30 Nov–1 Dec | Timing layer: springs, anticipation keys, overlap, squash that keeps volume, take template, twos at render with ones windows, idle noise, pose lint | Test shots visibly wind up, overshoot and settle |
| 7 | Wed 2 Dec | Event Foley, numpy cartoon effects, ducking | Every contact heard on its frame |
| 8 | Thu 3 Dec | Tempo solver and MIDI stingers rendered through sfizz with VSCO 2 CE | Strong hits within ±1 frame of a beat |
| 9 | Fri 4 Dec | Hero head: jaw, cheek, brow and eye-socket keys; Rhubarb jaw mapping; blink and saccade scheduler | Expression-sheet render approved |
| 10 | Mon 7 Dec | Turbo lines from designed references with pyworld post-processing; EEVEE lighting recipe and CC0 materials on the episode's main set | A/B clips against baseline |
| 11 | Tue 8 Dec | Re-render the demo episode; side-by-side with baseline; QC report | Demo |

Days 9 and 10 deliver first versions on one hero character and one set. Rolling them out to the whole cast and every set continues after 8 December. The table below gives the honest status of each target quality.

| Target quality | Status by 8 Dec | Why |
|---|---|---|
| Props gripped, no interpenetration, no foot slide | Yes, on kit-path characters | Own code on built-ins; game-proven method |
| Finger chains on every procedural vinyl toy | Partly | Rig change per toy; start with the hero |
| Anticipation, overshoot, stepped timing, squash, takes | Yes | CPU passes over F-curves |
| Smear frames | Stretch | SMEAR add-on unverified on 5.2; own Geometry Nodes pass not yet built |
| Hits and Foley on the exact frame, ducked music | Yes | Engine already knows event frames |
| Bradley-grade through-composed score | No | Code can catch hits and carry mood; counterpoint is a composer's craft |
| Deforming hero face with living eyes | Yes, one head | Procedural keys plus rule-based blinks and darts |
| ARKit-52 face rig per character | No | No free generator; full face plan alone takes two weeks |
| Faster, more animated child voices | Yes, if Turbo fits | VRAM figure must be measured on day one |
| Warm, bounce-lit, textured sets | One set | Settings plus CC0 materials; bakes per set take time |
| Doraemon asset density and render budget | No | 850k-polygon characters and hours per frame on 250 servers |
| Data-driven grasping or cartoon text-to-motion | No | No commercial-safe grasp data; Kimodo cannot do cartoon motion |
| Generated characters, performance transfer, joint audio-video | No | 5–14B video models above 4 GB; melt risk on hands |

The licence gate, area by area:

| Area | Clean | Needs sign-off | Excluded |
|---|---|---|---|
| Characters and hands | Quaternius CC0, own grasp.py, Rigify (tool), Godot XR Tools design (MIT) | MPFB face packs (unlabelled), Storm and Blender Studio rigs (CC-BY credit), Mixamo (Adobe terms) | VRoid in a procedural engine, GRAB, MANO, ARCTIC, DexYCB, Ready Player Me |
| Motion | UAL1/UAL2 CC0, MediaPipe (Apache), own spring and filter code | CMU custom notice, 100STYLE (CC-BY credit), Kimodo-SOMA-SEED (NVIDIA licence, unread dataset licence) | AMASS-trained text-to-motion models, HY-Motion, Bandai Namco, LaFAN1, FreeMoCap, Cascadeur Free |
| Faces and lip-sync | Rhubarb, whisper.cpp, CMUdict, own shape keys and eye rules | MFA models (CC-BY credit), Audio2Face-3D models (NVIDIA licence) | Allosaurus, NeuroSync, paid ARKit generators |
| Sets and light | Poly Haven, ambientCG, Kenney, KayKit, Smithsonian CC0, TripoSR | Quaternius QAL packs, Sketchfab CC-BY models (credit ledger), Wan2.2-Fun licence check | Hunyuan3D, SPAR3D above revenue cap, NC/SA/ND models |
| Sound and music | VSCO 2 CE, VCSL, Kenney, Freesound CC0 by hand, sfizz, FluidR3_GM, own synth | Sonniss, Google cartoon set, Stable Audio 3 Small-SFX, GeneralUser GS | Freesound API, BBC RemArc, MMAudio, ThinkSound, HunyuanVideo-Foley, VPO BY-SA, Sonatina, Pedalboard in-process |
| Voices | Chatterbox and Turbo, Kokoro, Phonon 31M, Qwen3-TTS, Ming-3.0-tts, pyworld, RVC | Dia, Orpheus, CSM, IndexTTS, CosyVoice 3 | F5, XTTS-v2, Spark, Voxtral, Fish, Higgs, VibeVoice |

Four risks belong in the presentation.

1. **VRAM figures are unproven.** Every VRAM figure for Turbo, Ming, Kimodo, Audio2Face and TripoSR is secondhand or untested on a 3050.
2. **Blender 5.2 renders darker.** Its changed screen-space lighting means existing scenes need re-exposing.
3. **One algorithm's patent status is unknown.** The Cartoon Animation Filter's authors were at Microsoft Research and we did not check for a patent, so springs are the safe default.
4. **GPL boundaries.** Blender, Rigify and SMEAR (GPL) and FluidSynth (LGPL) stay safe only as separate tools. Their code must never be copied into our own modules.

## Conclusion

The research changes what "catching up" means. Our engine's weakness is not missing models but information it throws away. It already knows the frame of every contact, beat and phoneme. Yet today it lets props float, lets music ignore hits and holds faces still. The commercial generative tools spend billions of parameters estimating what our beat list states outright. That makes a deterministic, rules-first engine on a 4 GB laptop more competitive on timing and sync than its hardware suggests. The licence landscape pushes the same way. The commercial-safe frontier for hands and cartoon motion is hand-authored pose libraries plus procedural physics, and that code becomes craft we own, which no vendor can revoke.

What two weeks cannot settle is appeal. Viewers judge it first, and none of our sources could measure it. The next decisions after 8 December are therefore about evidence, not technology:

- a side-by-side viewing with children and parents, to learn which upgrades they actually notice;
- a licence ruling on the NVIDIA and Stability models;
- a decision on whether a larger GPU is worth buying to unlock set restyling and performance transfer.

Until then, the cheapest path to feature-film craft is to encode the masters' rules and let the laptop do the arithmetic.
