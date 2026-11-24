# Free stylised 3D characters with real hands and deforming faces, and automated hand/prop contact (researched 2026-11-24)

Scope: free, commercially licensed character sources and grasp methods we can script in headless Blender 5.2.2 EEVEE on an RTX 3050 (4 GB). Original characters only. Doraemon is studied for craft and never copied. Some official pages blocked automated fetching (vroid.com, helpx.adobe.com, the VRM spec on GitHub). Where a quote comes from a search-engine excerpt of the official page and not a direct read, it says so.

## Q1. Which free sources give appealing stylised humanoids with finger bones and face shape keys, under commercial-safe licences, and how do we drive them headless?

### Takeaway
No free source gives all four at once: cartoon appeal, real fingers, deforming faces, and a clean licence. The best two-week path combines sources.
1. Keep the Quaternius Universal Base Characters (CC0, already installed, 65-bone UE-style rig with full 3-joint fingers) for bodies and hands. Stylise them ourselves.
2. Take deforming faces from MPFB2. Its core assets are CC0 and the add-on is GPL. It ships 54 ARKit face units plus 15 or 22 visemes as shape keys and can go down to child ages. It is also the most scriptable generator, at the cost of looking semi-realistic.
3. Use Blender Studio's CC-BY rigs (Storm runs on Blender 5.0+, plus Ellie, Snow and Rain) as reference-quality face and hand rigs and as a CC-BY hand-pose library. They are fixed designs, so they are not the source of our original cast.

VRoid/VRM has the right anime appeal and the right data (finger bones and expression presets). But one clause in its guidelines bans applications that generate or output models from deformed or combined VRoid meshes, which is a real risk for an automated engine. Mixamo can't be automated (no public API; ToS not checked). Ready Player Me is gone.

### Cited Findings

**Quaternius: Universal Base Characters (UBC), Universal Animation Library (UAL)**
- UBC has "6 base models" in Superhero, Regular and Teen proportions, male and female. It is game-ready, averages about 13k triangles, and is licensed CC0, "Free to use in personal, educational and commercial projects". — [itch.io UBC](https://quaternius.itch.io/universal-base-characters)
- The free Standard tier has 2 base models and 5 hairstyles (122 MB). Source (600 MB) adds all models, 20 hairstyles, rigged .blend files and UE/Unity/Godot projects. Pricing is "Name your own price", but the download section says the files need $19.99 or more, and the page does not make clear how that applies per tier. The page also contradicts itself: "6 base models" in the text, "All 8 base models" in the Source image. — [itch.io UBC](https://quaternius.itch.io/universal-base-characters)
- The pack is dated August 2025, lists FBX/OBJ/Blend/glTF, is "compatible with the Universal Animation Library", and Source kits can be claimed with Patreon credits. — [quaternius.com UBC](https://quaternius.com/packs/universalbasecharacters.html)
- Neither official page lists the bones or mentions shape keys. — [itch.io](https://quaternius.itch.io/universal-base-characters), [quaternius.com](https://quaternius.com/packs/universalbasecharacters.html)
- **Local check of the installed Standard file** (`Superhero_Male_FullBody.gltf`, parsed as JSON on 2026-11-24):
  - The skin has 65 joints: root, pelvis, spine_01-03, neck_01, Head, clavicle/upperarm/lowerarm/hand per side.
  - Each finger has three bones plus a leaf: `thumb|index|middle|ring|pinky_01..03_l/r` and `*_04_leaf_l/r`. Legs are thigh/calf/foot/ball/ball_leaf.
  - There are no jaw, eye or face bones.
  - Meshes "Face", "Face.001" and the body have 0 morph targets. The file has 14,318 triangles in total.
  - Source: [local file: assets_library/quaternius/universal-base-characters/Universal Base Characters[Standard]/Base Characters/Godot - UE/Superhero_Male_FullBody.gltf](file:///C:/Users/ziamu/OneDrive/Desktop/AI%20ENGINEERING/ANIMATIONS_BUILDER/animationforge/assets_library/quaternius/universal-base-characters/)
- Our own engine code agrees with that check:
  - kitplan.py says UBC, the Fantasy outfits and UAL are "all CC0 and all on one 65-bone UE-style skeleton with fingers".
  - kit.py says the face shape keys must be added by us because "the free kit has none". The kit face is "one closed skin", and the lips are painted.
  - jobs.py and kitdrive.py hold a constant finger pose sampled from a native UAL clip.
  - Sources: [kitplan.py](file:///C:/Users/ziamu/OneDrive/Desktop/AI%20ENGINEERING/ANIMATIONS_BUILDER/animationforge/forge_blender_runtime/kitplan.py), [kit.py](file:///C:/Users/ziamu/OneDrive/Desktop/AI%20ENGINEERING/ANIMATIONS_BUILDER/animationforge/forge_blender_runtime/kit.py), [kitdrive.py](file:///C:/Users/ziamu/OneDrive/Desktop/AI%20ENGINEERING/ANIMATIONS_BUILDER/animationforge/forge_blender_runtime/kitdrive.py)
- A note in our assets.yaml says UAL v3 (2026-06) uses "the same 65-bone UE-style rig as the base characters", and that the OpenGameArt copy predates the bone rename ("DEF-hips ..."). — [config/assets.yaml](file:///C:/Users/ziamu/OneDrive/Desktop/AI%20ENGINEERING/ANIMATIONS_BUILDER/animationforge/config/assets.yaml)
- UAL 2 has 130+ animations (Standard: 42 free) and is CC0. Versions: v2.0 (16/6/2026), v2.1 (5/7/2026), v2.2 (28/9/2026). The page also says it supports Mixamo-style rigs. — [itch.io UAL2](https://quaternius.itch.io/universal-animation-library-2)
- UAL 1 has "120+ animations, created using a universal humanoid rig ... ready for retargeting". — [Godot Asset Store](https://store.godotengine.org/asset/quaternius/universal-animation-library/)
- Retargeting pitfall: FBX skeletons often export finger leaf bones without orientation, which breaks finger retargeting. The fix is to drop the leaf bones and align the last real bone. — [Diffeomorphic issue](https://bitbucket.org/Diffeomorphic/import_daz/issues/2033/bvh-retarget-some-small-issues)

**MPFB2 (MakeHuman Plugin for Blender)**
- "MPFB 2.x requires a Blender version of at least 4.2". The repository has separate LICENSE.CODE.md and LICENSE.ASSETS.md files plus a `script_samples` folder. — [GitHub mpfb2](https://github.com/makehumancommunity/mpfb2)
- LICENSE.ASSETS.md is the CC0 1.0 legal text: a waiver "for any purpose whatsoever, including without limitation commercial". — [LICENSE.ASSETS.md](https://raw.githubusercontent.com/makehumancommunity/mpfb2/master/LICENSE.ASSETS.md)
- The licence page says: "The source code of MPFB is shared under GPL" (no version given on the page), "the source code of MakeHuman is shared under AGPL", and core assets are CC0. — [MakeHuman licence page](https://static.makehumancommunity.org/about/license.html)
- FAQ "Can I sell models made with MPFB?" answers "Yes." and says "All core assets (the base mesh, targets, skins…) are shared under CC0". Third-party assets keep their own licences. — [MPFB FAQ](https://static.makehumancommunity.org/mpfb/faq/can_i_sell_models.html)
- **Face (shape keys, not bones):** MPFB 2.0.15 was "released 2026-05-05". Its "Face operations" panel loads three packs onto the basemesh at zero weight. A button, "Assign Lip Sync shape keys", maps the 15 viseme slots to the separate Lip Sync add-on.
  - visemes01: 22 Microsoft-style visemes (e.g. `aa_02`, `p_b_m_21`)
  - visemes02: 15 Meta/VR-style visemes (`viseme_aa`, `viseme_CH` ...)
  - faceunits01: 54 ARKit face units (`browDownLeft`, `eyeBlinkLeft` ...)
  - Source: [MPFB 2.0.15 notes](https://static.makehumancommunity.org/mpfb/releases/release_2015.html)
- MPFB 2.0.16's expression tools build on the ARKit-compatible face shapes. Unlike MakeHuman, MPFB drives Blender shape keys directly instead of bone pose units, and the notes say some face units may still need polishing. — [MPFB 2.0.16 notes](https://static.makehumancommunity.org/mpfb/releases/release_2016.html)
- The faceunits01 pack was "contributed by Mika Suominen" (0.2 MB). Its page does not state a licence. — [faceunits01](https://static.makehumancommunity.org/assets/assetpacks/faceunits01.html)
- **Rigs:** The "Add rig" panel offers Default (with or without toes), Rigify, GameEngine (with or without breasts), CMU MB and Mixamo.
  - "Unity, for example, has 100% compatibility between GameEngine (without breasts) and Mechanim".
  - Rig helpers add hand IK bones.
  - The page does not say which rigs have finger bones.
  - Source: [MPFB: Rigging characters](https://static.makehumancommunity.org/mpfb/docs/characters/rig.html)
- The developer docs list RigService, TargetService and HumanService ("high-level character creation and serialization ... the central service of MPFB"). Rigging-helper entities include "Arm, Leg, Eye, and Finger helpers, and RigifyHelpers". — [MPFB docs/index.md](https://github.com/makehumancommunity/mpfb2/blob/master/docs/index.md)
- **Age:** The old MakeHuman sliders doc says Age runs from "about 2 years old" to "about 80". MPFB's phenotype randomiser has discrete age values: Baby, Child, Young, Middle age, Old. — [MakeHuman sliders (old site)](https://static.makehumancommunity.org/oldsite/documentation/the_sliders.html), [MPFB phenotype randomisation](https://static.makehumancommunity.org/mpfb/docs/randomization/phenotype.html)
- The FAQ "You can only create bland and generic humans" names no cartoon, anime or child targets. It only says to install more asset packs and use procedural eyes and skin. — [MPFB FAQ](https://static.makehumancommunity.org/mpfb/faq/only_bland_humans.html)

**VRoid Studio and VRM**
- Guidelines, as quoted in search excerpts (direct fetch returned HTTP 403):
  - "any individual or corporation may sell or use for commercial purposes any mesh, texture, or preset item provided by VRoid Studio ... provided that no special clauses are indicated in the license". The page points to Terms of Use Article 11 for profit-making uses such as videos, merchandise and games.
  - "You cannot create an application that can generate or output 3D models, avatars, or items consisting of deformed or combined meshes and textures that were created in VRoid Studio."
  - pixiv keeps copyright in the data it provides and licenses it widely.
  - Users must not imply collaboration with pixiv (Article 5).
  - Source: [VRoid Studio Guidelines](https://vroid.com/en/studio/guidelines)
- VRoid model licences are set per model, including commercial-use flags for corporations and individuals. — [VRoid developer conditions of use](https://developer.vroid.com/en/guidelines/conditions_of_use.html) (seen only through search excerpts, page returned 403)
- VRoid exports blendshape presets such as `Fcl_MTH_A` and `Fcl_ALL_Joy`. — [Warudo 3D primer](https://docs.warudo.app/docs/tutorials/3d-primer)
- VRoid rigs use J_Bip finger bones (e.g. `J_Bip_L_Index1`, mapped to Mixamo's left index). — [vroid2mixamo.py](https://www.huggingface.co/dkatz2391/Mixamo2/blob/main/vroid2mixamo.py)
- The VRoidBones add-on exists because imported VRoid armatures "have odd names and poorly connected bones". — [VRoidBones](https://github.com/cmd410/VRoidBones)
- VRM 1.0 expression presets, from third-party SDK docs because the official spec page returned 503:
  - emotions: happy, angry, sad, relaxed, surprised, neutral
  - mouth: aa, ih, ou, ee, oh
  - blink, blinkLeft, blinkRight
  - lookUp, lookDown, lookLeft, lookRight
  - Source: [desktop_homunculus VRM expressions](https://not-elm.github.io/desktop_homunculus/mod-development/sdk/vrm/expressions)
- VRM 1.0 added "surprised" to the emotion set. — [vrm.dev features](https://vrm.dev/en/vrm/vrm_features/)
- The VRM Add-on for Blender is dual-licensed MIT or GPL-3.0, supports "Blender 2.93 to 5.3", provides "an API for automation via Python scripts", and is on PyPI as `bpy-vrm-format`. — [GitHub VRM-Addon-for-Blender](https://github.com/saturday06/VRM-Addon-for-Blender)
- Some early VRoid sample avatars (AvatarSample_D, E, F, G ...) were released under CC0. AvatarSample_A to C carry their own conditions. — [OpenGameArt: VRoid Studio CC0 models](https://opengameart.org/content/vroid-studio-cc0-models) (secondary source)

**Rigify**
- Rigify ships in Blender's core add-ons folder (`scripts/addons_core/rigify/generate.py` in the 4.3 source). — [Debian sources](https://sources.debian.org/src/blender/4.3.2%2Bdfsg-2/scripts/addons_core/rigify/generate.py)
- The Blender 5.0 manual's workflow: add a meta-rig, fit its bones, press Generate Rig (`bpy.ops.pose.rigify_generate`).
  - Face bones sit in the "Face" bone collection and can be deleted if no face is needed.
  - Legacy faces get an "Upgrade Face Rig" button.
  - Keep the meta-rig so the rig can be regenerated.
  - Scripters can reach the generator through `rigify.get_generator()`.
  - Source: [Blender 5.0 manual: Rigify basics](https://docs.blender.org/manual/en/5.0/addons/rigging/rigify/basics.html)

**Blender Studio characters**
- Terms: "Unless notified otherwise, all digital content (webpages, video, artwork, 3D data) is available under the Creative Commons Attribution 4.0". Trademarks and logos are reserved. Membership costs €9.90/month. — [Blender Studio T&C](https://studio.blender.org/terms-and-conditions)
- Sprite Fright: content may be reused "also commercially, as long you include proper attribution". Default credit line: "(CC) Blender Foundation | studio.blender.org". — [Sprite Fright about](https://studio.blender.org/projects/sprite-fright/pages/about/)
- **Storm** (17 Nov 2025):
  - CC-BY, credit "Storm Rig (CC) Blender Foundation | studio.blender.org".
  - "requires at least Blender 5.0, and WILL NOT WORK on lower versions!"
  - The face uses shape keys, ribbon guides and lattice deformations, with layered controls and shape-key correctives.
  - It includes a pose library with hand poses.
  - Rig UI and Python scripts are bundled in the .blend (IK/FK, stretchy IK, lip zipper, autoblink).
  - The fetched page suggested downloads need a subscription. Treat that as unconfirmed.
  - Sources: [Storm](https://studio.blender.org/characters/storm), [Digital Production, 2025-11-25](https://digitalproduction.com/2025/11/25/blender-studio-drops-storm-rig-for-blender-5-0/)
- **Ellie** (Sprite Fright, 2 Nov 2021): CC-BY, free download, 20.8 MB, "requires Blender 3.3-3.6, and may break on lower or higher versions!" It has no one-click fist or grab control. Fingers are posed individually or from its pose library. — [Ellie](https://studio.blender.org/characters/ellie/)
- **Snow v3** (2 Jan 2024): CC-BY, free, 106 MB, Blender 3.6 LTS, "layered face controls with shape key correctives". Commenters said it was not yet recommended for 4.2. — [Snow v3](https://studio.blender.org/characters/snow/v3/)
- **Rain v2** (7 Jul 2020): CC-BY, credit "Rain Rig © Blender Foundation | cloud.blender.org", 190.1 MB. Its face is mostly bendy bones plus shape keys and Corrective Smooth. In January 2024 the author said it "will only fully work in 3.6". — [Rain v2](https://studio.blender.org/characters/rain/v2/)

**Mixamo**
- Adobe's help page (search excerpt, because the direct fetch returned 403) says Mixamo characters and animations are royalty-free in "personal, commercial, and non-profit projects" including films and games, and that Mixamo is free with no subscription. — [Adobe Mixamo FAQ](https://helpx.adobe.com/creative-cloud/faq/mixamo-faq.html)
- An Adobe-moderated community FAQ from 2022 says raw character and animation files must not be redistributed, Mixamo content must not be used to train machine-learning models, and attribution is not required. A reply asks whether the 2022 post is still current. — [Adobe community Mixamo FAQ](https://community.adobe.com/questions-696/mixamo-faq-licensing-royalties-ownership-eula-and-tos-589400)

**Other sources**
- **KayKit Adventurers:** CC0, "Free for personal and commercial use, no attribution required", with a request not to resell unmodified copies. Fully rigged, 75 animations, rig types Rig_Medium and Rig_Large. No bone list was found. — [itch.io KayKit Adventurers](https://kaylousberg.itch.io/kaykit-adventurers)
- **Ready Player Me:** Netflix announced the acquisition on 19 Dec 2025. — [TechCrunch](https://techcrunch.com/2025/12/19/netflix-acquires-gaming-avatar-maker-ready-player-me/)
  - Vendor blogs say the public avatar creator and APIs went offline on 31 Jan 2026, and that exported GLBs keep working. — [Avatar SDK blog](https://avatarsdk.com/blog/2026/08/31/avatar-platforms-2026-whos-alive-whos-gone/), [Genies blog](https://genies.com/blog/ready-player-me-shutdown) (vendor sources with a commercial interest)

### Inferences

**Ranked shortlist for our engine**
1. **Quaternius UBC + UAL (CC0)**
   - What it gives: real fingers today, with zero licence risk. It is already installed and wired into our kit path (`kit.py` and `kitdrive.py`). At about 14k triangles a character it fits 4 GB easily.
   - Weak points: faces don't deform natively and the proportions are game-realistic, not cartoon.
   - Integration:
     - `bpy.ops.import_scene.gltf(filepath=...)` (already done in kit.py).
     - Replace the constant finger pose with per-shot grasp poses (see Q3).
     - Stylise: bigger head for children (kitplan already does a child's larger head), bigger hands (scale hand_l/r and finger bones about 1.15-1.3x for readability), our toon/soft shader, and our own sculpted face keys or a mesh swap of the head.
2. **MPFB2 (CC0 assets; GPL add-on used only as a tool)**
   - What it gives: the only free, automatable source of a full deforming face: 54 ARKit shape keys plus visemes. It also gives child ages (Baby/Child macros) and rigs with hand IK.
   - Weak points: realistic MakeHuman anatomy, which we must push toward cartoon with macro or target sliders, bigger eyes (our own eye mesh) and the shader.
   - Integration:
     - Install the MPFB extension and the faceunits01 and visemes02 packs once.
     - Headless: `blender -b --python make_cast.py`, where the script imports MPFB's HumanService to create a human, sets age/proportion macros, adds the GameEngine or Default rig, and loads face shape keys.
     - Then export glTF or save .blend into our asset cache so render jobs never depend on the add-on.
     - Mapping: the GameEngine rig is Mecanim-compatible, so it should map to our 21-bone driver much like the UE-style kit rig.
   - Verify before relying on it: finger bone count per rig, and how to call HumanService and the face operations from a script. The 2.0.15 notes list these as UI operators. Also check the licence of faceunits01 and visemes; see Gaps.
3. **Blender Studio Storm (CC-BY, Blender 5.0+)**
   - What it gives: the strongest free production face rig (shape keys plus lattices plus correctives) and a CC-BY hand-pose library. It is directly usable in 5.2.2, and attribution is easy to add to our credits.
   - Weak points: a fixed design that is not ours, a heavier rig, and bundled Python scripts that need `--enable-autoexec` or a trusted path when run headless.
   - Best use: (a) study and benchmark for how a good face rig deforms, and (b) source of hand poses to retarget onto our finger chains (CC-BY credit needed).
   - Using Storm as an on-screen cast member keeps the licence clean, but it isn't an original character.
4. **Ellie, Snow, Rain (CC-BY, free)**
   - Same role as Storm (reference rigs and CC-BY pose libraries). They target Blender 3.x, so expect breakage on 5.2.2.
5. **Rigify (bundled, GPL as part of Blender)**
   - The right tool to give our own procedural characters real finger chains and a bone-and-shape-key face: script `bpy.ops.pose.rigify_generate()` on a meta-rig we fit procedurally. This is the "build our own appealing characters" path. It is the most work but the most original.
   - Rigify's GPL covers the tool and generated rig scripts in .blend files we would ship. We ship only video, so this should not matter. Check this with a lawyer if we ever distribute .blend files.
6. **VRoid Studio + VRM Add-on**
   - What it gives: the best anime appeal and complete data (J_Bip finger bones, Fcl_ expression shapes, VRM presets). The VRM add-on is MIT/GPL, scriptable and supports 5.x.
   - Weak points: VRoid Studio is a GUI app, so characters must be made by hand. More importantly, the "application that can generate or output 3D models ... consisting of deformed or combined meshes" clause could cover an engine that procedurally reshapes or combines VRoid meshes. Without a written clarification from pixiv, use VRoid only for hand-made, fixed characters imported as-is, or not at all.
7. **Mixamo**
   - Royalty-free for films, but no public API, manual web uploads, and redistribution and ML-training limits. Use it only as an occasional manual auto-rigger for a hero mesh, not inside the engine.

**Excluded**
- Ready Player Me: service shut down.
- MakeHuman 1.x desktop code: AGPL. It isn't needed because MPFB covers it.
- KayKit: mitten-style low-poly hands (not verified, see Gaps). Good CC0 props, but it doesn't meet the finger requirement.

**VRAM**
- At 14k triangles (UBC) up to tens of thousands (MPFB base mesh), several characters plus 54 shape keys sit far below 4 GB in EEVEE.
- The Studio rigs (Storm, Rain at 190 MB on disk) mainly cost RAM and CPU for rig evaluation, not VRAM.

### Gaps
- Not checked:
  - MPFB's finger bone count per rig (Default, GameEngine), its base-mesh triangle count, and the exact Python import path for HumanService and the face operators in headless mode.
  - The licence of the visemes and faceunits asset packs. Their pages don't state one, and the asset-packs FAQ (static.makehumancommunity.org/assets/assetpacks/faq.html) was not read. Assume CC0 like core assets only after checking.
  - Whether the UBC Regular and Teen bodies (Source tier only) share the 65-bone rig.
  - KayKit finger bones (no bone list found).
  - Whether Storm's download needs a paid Blender Studio subscription (the page reading was ambiguous). Ellie and Snow are confirmed free.
  - Licences of Charge and Wing It characters. Not separately checked, but covered by the site-wide CC-BY default "unless notified otherwise".
- The full text of VRoid Terms of Use Article 11 was not obtained, and vroid.com blocked direct fetching. The "deformed or combined meshes" clause needs a full-text read and possibly a question to pixiv.
- Mixamo: the current official FAQ wording, the Adobe ID requirement and any rule against automated access were not confirmed (helpx returned 403). Unofficial "Mixamo downloader" scripts were not evaluated and should be assumed outside the ToS.
- The VRM 1.0 humanoid spec (exact finger bone list, required vs optional) was not read (GitHub 503). Preset names come from third-party docs.
- The VRM add-on's scripting API page (vrm-addon-for-blender.info) returned 404, so the import operator signature is unverified. `bpy.ops.import_scene.vrm` is the commonly used name.
- No free, commercially licensed, cartoon-proportioned (Pixar or Shirogumi-like) humanoid with a full face rig and fingers was found other than the fixed Blender Studio characters.

## Q2. How did Shirogumi build the Stand By Me Doraemon characters (software, rigs, facial system, shading, hands)?

### Takeaway
What is confirmed:
- **Software:** Autodesk 3ds Max on both films (2012 on film 1; film 2 moved from 2011 to 2017), with V-Ray. Film 2 added Nuke and ACES.
- **Faces:** blendshape-style "facial targets", each built to match the art director's (Makoto Hanafusa's) sketches and checked one by one. Some states, such as an eyelid closing, were linked to material changes.
- **Look:** soft and semi-real, not toon. Skin used subsurface scattering, and Doraemon was "future rubber" and "future plastic".
- **Scale:** very heavy assets (Nobita about 850k polygons and 61 textures at 4K for a 2K film).
- **Proportions:** stretched beyond the 4-heads-tall manga look because a shaded 3D 4-head Nobita "only looked like a gag anime".

No published source found describes the hand or finger rigs.

### Cited Findings
- **Software and modelling:**
  - "なお、ツールは3ds Max 2012". Nobita's model reached a workable state in about four months, after which "リグを入れたりモデルを修正したりする作業が最終段階まで繰り返された" (rigging and model fixes were repeated until the final stage). — [CGWORLD 2014 interview](https://cgworld.jp/interview/1408-sbmd.html)
  - Film 2 kept 3ds Max as the main DCC but upgraded from 3ds Max 2011 to 2017 rather than 2019, for stability. V-Ray was upgraded and Nuke added for compositing. — [CGWORLD 2021 SBMD2 feature](https://cgworld.jp/feature/202101-cgw269t2dora.html)
- **Facial system (targets):**
  - 「また、フェイシャルターゲットについても、花房氏のスケッチに合わせて動きを作り、成立しているかどうかひとつひとつを確かめていったという。」 (Facial targets were also made to move to match Hanafusa's sketches, and each was checked one by one to see whether it worked.) — [CGWORLD 2014](https://cgworld.jp/interview/1408-sbmd.html)
  - Body meshes were reused across secondary characters, with face targets applied on top. — [CGWORLD 2014](https://cgworld.jp/interview/1408-sbmd.html)
- **Rig-driven design decisions:**
  - Doraemon's colour seams were first modelled as grooves, then moved to textures because a dense production mesh was hard to control with the rig: 「本番用のメッシュが込み入ったモデルだとリグでの制御が難しいため、リグの担当者と相談しながらテクスチャで表現することに決めたのです」 — [CGWORLD 2014](https://cgworld.jp/interview/1408-sbmd.html)
  - Gian's base model is symmetric, with asymmetry added in animation. Suneo's forehead was widened so his brow sits on flesh and can animate. Shizuka's cheek line comes from slightly tilted eyeballs. — [CGWORLD 2014](https://cgworld.jp/interview/1408-sbmd.html)
- **Cartoon conventions kept in 3D:**
  - Doraemon's "ポコ" mouth-corner bulge switches side with the camera: 「顔とカメラ位置の関係に合わせて、ポコは右に行ったり左に行ったりするんですが、横を向いたら、口がプリッと出ているようにするんです」 — [CGWORLD 2014](https://cgworld.jp/interview/1408-sbmd.html)
  - Nobita has no eyelashes, so the eyelid darkens through a linked material: 「まぶたが閉じるのに合わせてポリゴンの色が暗くなるよう、マテリアルと連動させた」. Doraemon has eye variants linked to material changes, and a three-line closed-eye look simplified to suit cartoon styling. — [CGWORLD 2014](https://cgworld.jp/interview/1408-sbmd.html)
- **Proportions and appeal:**
  - 「陰影のある立体モデルで4頭身ほどののび太を作るとギャグアニメにしか見えず、シリアスドラマを演じるには無理があった。」 (A shaded 3D Nobita about 4 heads tall looked only like a gag anime and couldn't carry a serious drama.) — [CGWORLD 2014](https://cgworld.jp/interview/1408-sbmd.html)
  - The director: dot eyes looked unreal, very real eyes looked unsettling, and the team stretched proportions "違和感がない程度" (to a point that felt natural). — [CGWORLD 2014](https://cgworld.jp/interview/1408-sbmd.html)
  - The same idea, quoted in an ITmedia excerpt: "リアルすぎると気持ち悪いから、違和感がない程度に頭身を伸ばしました". — [ITmedia p2](https://www.itmedia.co.jp/pcuser/articles/1408/14/news030_2.html)
  - Nobita's bangs were shortened late in production to show his eyebrows. — [CGWORLD 2014](https://cgworld.jp/interview/1408-sbmd.html)
- **Shading and look:**
  - Skin uses subsurface scattering. Doraemon's blue is "未来ゴム" (future rubber) and his white parts "未来プラスチック" (future plastic), aiming for a soft, non-robotic feel. — [CGWORLD 2014](https://cgworld.jp/interview/1408-sbmd.html)
  - The ITmedia staff interview also describes SSS. — [ITmedia p2](https://www.itmedia.co.jp/pcuser/articles/1408/14/news030_2.html)
- **Asset scale:**
  - "のび太くんはおよそ85万ポリゴン" (Nobita is about 850,000 polygons), "61枚のテクスチャ" (61 textures), 4K textures for a 2K film "大きく拡大しても綺麗に映る" (so they still look clean when enlarged). — [ITmedia p2](https://www.itmedia.co.jp/pcuser/articles/1408/14/news030_2.html)
  - The text of that page was garbled, so a Doraemon polycount (about "29" units) could not be read reliably.
  - Production took 3-4 years, with about the first year spent on assets. — [ITmedia p2](https://www.itmedia.co.jp/pcuser/articles/1408/14/news030_2.html)
  - Hardware: Dell Precision T7600 workstations and about 250 Optiplex render servers. — [ITmedia p1](https://www.itmedia.co.jp/pcuser/articles/1408/14/news030.html)
- **Film 2 (2020):**
  - Full asset reuse proved hard: 「互換性の問題で完全な再利用は困難でした」. Main characters got proportion changes (shorter neck, different leg length).
  - Hair moved from a separate ScanLine pass (film 1) to V-Ray.
  - ACES was adopted, with a look transform (LMT) in OCIO matching film 1's sRGB tone.
  - Lighting and compositing were split into separate teams.
  - CG supervisor Takeyuki Suzuki, art director Makoto Hanafusa (both Shirogumi).
  - Source: [CGWORLD 2021](https://cgworld.jp/feature/202101-cgw269t2dora.html)
- A making-of video was released in 2014. — [Anime News Network](https://Animenewsnetwork.Com/news/2014-08-25/stand-by-me-doraemon-3d-cg-film-making-of-video-unveiled/.77458)

### Inferences
- "フェイシャルターゲット" in a 3ds Max pipeline almost certainly means Morpher (blendshape) targets. The faces were authored as sculpted shapes matched to 2D expression drawings, not purely as bone rigs. The articles don't rule out bones for jaw and eyes.
- **Lessons we can copy as craft, not designs:**
  1. Author expression shapes from 2D expression-sheet drawings and check each one on camera.
  2. Keep cartoon tricks that are camera-aware (the ポコ bulge flips with view side). Cheat in 3D where it reads better.
  3. Link material changes to rig states (eyelid darkening, closed-eye line).
  4. Use soft SSS and plastic or rubber materials, not a toon outline. In EEVEE this means principled BSDF subsurface plus soft key and rim lights.
  5. Use proportions longer than a manga chibi so a shaded 3D model can act, but keep large heads and eyes.
  6. Build a symmetric base mesh and add asymmetry in animation.
  7. Give brows flesh to sit on so they deform.
- Their asset weight (850k polygons and 4K texture sets) is far outside a 4 GB laptop. Our version of that look must come from shading and lighting, not polycount.

### Gaps
- No source found describes Shirogumi's hand or finger rig, grasp method or prop-contact technique. The articles don't mention hands, apart from a passing note about Nobita's fingerprints on Doraemon.
- The number of facial targets per character, whether bones were combined with morphs, the cloth simulation tool (CGWORLD issue 193 covers cloth, not read) and the hair system are not confirmed.
- An early search summary said a CGWCC 2020 session listing named a rigging team leader for film 1. That was not verified.
- Autodesk/AREA English articles on SBMD were not found.

## Q3. How do automated or game pipelines make hands hold objects convincingly, and are there free commercially licensed grasp-pose datasets?

### Takeaway
Production and game pipelines solve holding with four parts:
1. A per-object grip socket (palm transform authored on the prop or the hand).
2. A pose chosen per grip type from a small hand-pose library.
3. Fingers curled toward a closed pose until each one meets the surface (collider or raycast).
4. Runtime parenting of the prop to the hand: a socket attach in game engines, a Child Of constraint with keyed influence in Blender.

All the well-known real grasp datasets checked are non-commercial: GRAB, MANO, ARCTIC and DexYCB, plus HOI4D and OakInk according to one secondary source. Any MANO-based data inherits MANO's ban. The commercial-safe "datasets" are pose libraries: Quaternius UAL finger animation (CC0) and Blender Studio rigs' hand-pose libraries (CC-BY).

### Cited Findings
- **Blender Child Of:**
  - Location, Rotation and Scale toggles choose which child axes are affected.
  - Set Inverse: "If the child's transform is correct with the constraint disabled but incorrect with the constraint enabled, click this button to fix it."
  - Clear Inverse uses the current transform as an offset from the parent.
  - "the constraint has an animatable Influence, which makes it possible to switch to different parents over time". Several Child Of constraints can blend into a weighted average of parents.
  - Source: [Blender manual: Child Of](https://docs.blender.org/manual/en/latest/animation/constraints/relationship/child_of.html)
- **Game sockets:**
  - Sockets are offsets from a bone that can be moved, rotated and scaled relative to it. — [UE3 docs](https://docs.unrealengine.com/udk/Three/SkeletalMeshSockets.html)
  - Props attach with Socket Snapping, Attach To, the Blueprint Parent Socket property or `AttachComponentToSocket`. — [Epic: Skeletal Mesh Sockets](https://dev.epicgames.com/documentation/unreal-engine/skeletal-mesh-sockets-in-unreal-engine)
  - Attaching to `hand_r` put a gun at the wrist until the socket offset was moved into the palm. — [UE forum](https://forums.unrealengine.com/t/cant-seem-to-get-thirdpersoncharacter-to-hold-rifle-properly-how-to-attach-socket-to-socket/72431)
  - Parenting a prop to one hand bone makes two-handed contact hard. One fix is to animate the prop itself. — [Static mesh sockets article](https://mugenmelon.github.io/static-mesh-sockets.html)
- **Godot XR Tools (MIT):**
  - Pickables carry GrabPointHandLeft, GrabPointHandRight and GrabPointSnap.
  - Each hand grab point has a "Hand Pose" (`XRToolsHandPoseSettings`) "to apply when holding an object by this grab-point". The editor previews the hand open or closed for alignment.
  - Source: [Godot XR Tools: Grab Points](https://godotvr.github.io/godot-xr-tools/docs/grab_point)
  - Licence: "MIT License. Copyright (c) 2018-2023 Bastiaan Olij and Contributors". — [LICENSE](https://raw.githubusercontent.com/GodotVR/godot-xr-tools/master/LICENSE)
- **Meta Interaction SDK touch hand grab (proprietary SDK, cited for concepts only):**
  - Hands "dynamically conform fingers to their surface" using the object's colliders, and fingers lock when they reach the surface.
  - Concave objects should be split into convex hull colliders.
  - Release uses a curl-delta threshold plus a time threshold.
  - Large objects can stay "locked" if the fingers cannot spread far enough.
  - Source: [Meta touch hand grab](https://developers.meta.com/horizon/documentation/unity/unity-isdk-touch-hand-grab-interaction/)
  - Meta's grab specs use a 0-1 curl strength: a palm grab starts at 90% and releases below 85%. — [Meta grab specs](https://developers.meta.com/horizon/design/grab_specs/)
- **Raycast curl (community):** raycast from fingertips and joints, and use the distances to drive bones along their closing timeline. The same thread calls this hard to do in code. — [Unity forum: VR realistic hand grabbing](https://forum.unity.com/threads/vr-realistic-hand-grabbing.720893/)
- **Blender tool (paid):**
  - Quick Finger Collision by Zemalate "adds collision-aware behavior to finger bones" so hands can wrap props. It supports Blender 4.0-5.1 according to 80.lv (26 Jun 2026). — [80.lv](https://80.lv/articles/one-click-blender-tool-for-finger-alignment-to-any-object/)
  - It costs $7.99 on Superhive, and no licence is stated. — [Blender Artists thread](https://blenderartists.org/t/quick-finger-collision-hand-grabbing-and-finger-collision-for-blender/1649666), [Digital Production](https://digitalproduction.com/2026/07/07/quick-finger-collision-for-blender/)
- **Datasets: excluded and why**
  - GRAB: "non-commercial scientific research" licence (Perceiving Systems PS:License 1.0). Its object meshes come from ContactDB. Commercial use goes through the university licensing office. — [GRAB GitHub](https://fr.github.com/otaheri/GRAB), [MPI-IS GRAB page](https://is.mpg.de/code/grab-a-dataset-of-whole-body-human-grasping-of-objects)
  - MANO: licensed for non-commercial scientific research, education or artistic projects. It also prohibits using it to train methods or networks for commercial purposes. — [MANO licence](https://mano.is.tue.mpg.de/license.html)
  - ARCTIC: "for commercial licensing, please contact ps-licensing@tue.mpg.de". A secondary README describes the licence as non-commercial research, education and art only, with no redistribution. — [ARCTIC GitHub](https://www.github.com/zc-alexfan/arctic), [EgoForce README (secondary)](https://huggingface.co/datasets/chris10/EgoForce/blob/main/README.md)
  - DexYCB: listed as CC-BY-NC-4.0 by a third-party release (secondary). — [MANUS licence matrix](https://huggingface.co/datasets/QFun/MANUS/blob/main/docs/license_matrix.md)
  - HOI4D, DexYCB and OakInk: treated as non-commercial research use, and MANO assets are not redistributed. — [HaNDF paper appendix](https://arxiv.org/pdf/2611.08578) (secondary)
- **Commercial-safe pose sources:**
  - Storm includes "a pose library with hand poses" (CC-BY). — [Storm](https://studio.blender.org/characters/storm)
  - Ellie relies on its pose library for fists and grabs (CC-BY). — [Ellie](https://studio.blender.org/characters/ellie/)
  - UAL clips animate the kit's own finger bones (CC0), and our engine already samples a finger pose from one. — [kitdrive.py](file:///C:/Users/ziamu/OneDrive/Desktop/AI%20ENGINEERING/ANIMATIONS_BUILDER/animationforge/forge_blender_runtime/kitdrive.py)

### Inferences

**Recommended contact method for our engine.** Our engine computes contact in pure Python (`contactplan.py` and `touch.solve_shot` with hand anchors), then bakes keys, so most of this fits the existing plan-then-bake split.

1. **Prop grip library (data, pure Python).** Each prop asset gets one or more grip records:
   - `grip_type`: one of `power_cylinder` (bottle, handle, broom), `precision_pinch` (pencil, coin, flower stem), `sphere` (ball, apple), `flat_box` (book, plate, box edge), `hook` (bag or bucket handle), `two_hand_box`.
   - `palm_frame`: position plus orientation, relative to the prop, authored once like a game socket.
   - `size`: diameter or thickness.
   - `allowed_hands`.
2. **Reach.** The arm IK target is the prop's palm frame transformed to world space. The hand bone's rotation comes from the same frame, so the palm faces the surface. This is the game-socket idea run in reverse: the hand goes to the prop.
3. **Base finger pose.** Look up the grip type's open and closed poses in a small hand-pose library. Author about 6-8 poses ourselves on the 65-bone kit fingers (thumb/index/middle/ring/pinky_01-03), or retarget from Storm or Ellie with CC-BY credit.
4. **Contact fit, per finger, inside Blender:**
   - Build a `mathutils.bvhtree.BVHTree` of the prop mesh.
   - For t from 0 to 1, step the finger from the open pose toward the closed pose. At each step, test the finger segments (bone heads and tails, slightly inflated) against the BVH by ray or nearest-point.
   - Stop at the first contact minus a skin offset (about 2-4 mm at our scale), then let the next joints keep curling ("wrap"). Do the thumb last so it opposes.
   - Store the per-finger t values in the plan so the CPU-side check matches the render. This is the Meta "lock at surface" behaviour and the forum raycast idea done offline, which is easier because nothing is live.
5. **Attach and release.**
   - Default: keep baking the prop's world matrix from the solved hand each frame, as the engine already does, so no constraint is needed.
   - For Blender-native rigs (Storm, Rigify), use dynamic parenting: a Child Of constraint to the hand or palm socket bone, with influence keyed 0→1 at the grab frame, Set Inverse evaluated at that frame, and a second Child Of to a world empty keyed 1→0. Constant interpolation on the influence keys avoids sliding.
6. **Two-handed props** (box, broom): drive the prop from one "lead" hand socket and place the second hand by IK onto a second grip frame on the prop. This avoids the single-bone parent problem the Unreal article describes.
7. **Anticipation and settle** (cartoon appeal): open the fingers wider about 4-6 frames before contact, overshoot the curl by about 5-10% for one or two frames after contact, then settle. Squash the prop slightly if it is soft.

None of the real grasp datasets checked are commercial-safe. Two weeks is better spent on about 8 hand-authored grip poses plus the contact fit, which generalises across props by size.

### Gaps
- The ARCTIC licence text itself (arctic.is.tue.mpg.de/license.html) and the official DexYCB terms were not read directly. Classification rests on the GitHub README and secondary sources.
- No commercially licensed (CC0, CC-BY, MIT) dataset of grasp poses was found. Not checked: ContactPose, HO-3D, InterHand2.6M and FreiHAND. They are probably non-commercial or MANO-derived but unverified.
- No published game-studio article (GDC) on procedural finger fitting was retrieved. The method above combines vendor docs and forum practice.

## Q4. Any open-source (MIT/Apache/BSD) code for procedural grasp or finger IK in Blender or Python we could adapt?

### Takeaway
I found no MIT, Apache or BSD Blender add-on that auto-wraps fingers around an object. The only Blender tool that does it, Quick Finger Collision, is a paid add-on with no stated licence. The best permissive code to borrow structure from is Godot XR Tools (MIT): its grab points and per-grab-point hand poses. The contact fit itself is small enough to write ourselves on Blender's built-in BVHTree and IK.

### Cited Findings
- Godot XR Tools is MIT, "Copyright (c) 2018-2023 Bastiaan Olij and Contributors". It provides grab points (left, right, snap), each with a hand pose resource. — [LICENSE](https://raw.githubusercontent.com/GodotVR/godot-xr-tools/master/LICENSE), [Grab Points docs](https://godotvr.github.io/godot-xr-tools/docs/grab_point)
- Godot XR Handtracking Toolkit (RevolNoom) is listed as MIT, with "hand pose templates as Resources" and real-time pose matching. A later asset-library edit proposed changing it to CC-BY-4.0, so check the current licence. — [Godot asset library 1955](https://godotengine.org/asset-library/asset/1955)
- Godot XR Hand Pose Detector is listed as MIT and detects poses only. — [Godot asset library 3097](https://godotengine.org/asset-library/asset/3097)
- Godot XR Autohands is MIT (goatchurchprime, v1.1, 2024-07-10, Godot 4.3). It "forces the hand-skeleton to conform to the joint positions provided by the OpenXR API" and does not grasp objects. — [Godot asset library 3106](https://www.godotengine.org/asset-library/asset/3106), [repo](https://github.com/Godot-Dojo/Godot-XR-AH)
- PoseWeave is an MIT-licensed but paid ($15) IK character-posing tool for Blender, not grasp-aware. — [Superhive PoseWeave](https://superhivemarket.com/products/ik-character-posing-tool?num=3&src=new) (seen in search results)
- bonejuice (GitHub) has "Curl Bones", which offsets the Euler rotations of selected pose bones. It is not object-aware, and its licence was not confirmed. — [bonejuice](https://github.com/arocull/bonejuice)
- Quick Finger Collision is paid ($7.99) with no stated licence. — [Digital Production](https://digitalproduction.com/2026/07/07/quick-finger-collision-for-blender/)
- LimbKit is a free Blender 4.5+ add-on that generates hand and foot geometry, not poses. No licence is stated in the coverage. — [CG Channel, 2026-03-06](https://www.cgchannel.com/2026/03/neat-free-blender-add-on-limbkit-generates-3d-hands-and-feet/)

### Inferences
- **Write our own `grasp.py`.** It needs about 200-300 lines:
  - Pure-Python grip records and pose blending, unit-testable without Blender like `kitplan.py` and `contactplan.py`.
  - A Blender-side fitter: `mathutils.bvhtree.BVHTree.FromObject` on the prop, then per-finger curl search, then baked quaternion keys through the existing `Baker`.
  - The arm reaches with our existing IK and contact layer, aimed at the grip's palm frame.
- **Borrow design, not code, from Godot XR Tools** (MIT allows copying with notice): "grab point on the prop plus a hand-pose resource per grab point plus snap the hand to the grab point". Use Meta's docs only as concept references ("lock finger at surface", convex colliders, curl thresholds). Meta's SDK is not open source.
- Any MANO-based Python grasp code (for example manopth or ContactOpt) is unusable without the non-commercial MANO model, so it is out of scope however the code itself is licensed.

### Gaps
- GitHub was not searched systematically for "blender grasp" or "hand pose contact" with a licence filter. A small MIT or BSD script may exist.
- Python IK libraries (for example ikpy or FABRIK implementations) were not checked for licence. Blender's built-in IK constraint and BVHTree likely make them unnecessary, but that is untested here.
- The licences of Quick Finger Collision, LimbKit and bonejuice are unknown.
