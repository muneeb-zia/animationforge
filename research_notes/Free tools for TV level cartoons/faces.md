# Facial animation for stylised 3D cartoon characters: free, commercial-safe systems, lip-sync and automation in Blender (researched 2026-11-24)

Scope: our heads have 2D decal faces (eye, brow and mouth cells in a texture atlas, swapped by UV offset; see `forge_blender_runtime/toonface.py`: `cell_offset`, `VISEME_MOUTH` A-H to `v_a`..`v_h`, and expression changes already hidden behind a blink) on a rigid head. Lip-sync already runs through Rhubarb (`forge_servers/audio/rhubarb`) and word timing through whisper.cpp (`services/audio/align.py`). Goal: add deformation (jaw, cheek squash, brow mass, take stretch) and livelier eyes, with free tools that are safe for commercial use, on Blender 5.2.2 headless, RTX 3050 4 GB, in two weeks.

Licence key used below: OK = CC0/MIT/Apache-2.0/BSD/CC-BY. FLAG = custom or unclear licence, exact clause quoted. TOOL-ONLY = GPL code we may run as a Blender add-on but must not copy into our own code. Blender itself is GPL, so this is the same position we are already in. EXCLUDED = NC, CC-BY-SA, AGPL, GPL used as a library, paid.

## 1. Facial rig approaches for stylised characters (blendshapes, VRM presets, bone rigs, hybrid 2D-eyes-on-3D) and what Shirogumi did on Stand By Me Doraemon

### Takeaway
The confirmed Shirogumi facts point to an artist-sculpted shape approach: "facial targets" were made to match the art director's drawings, and material/texture tricks handled the eyes and line work. Blender Studio's 2025 proposal recommends the same for stylised faces: shape keys for lips, cheeks and brows, bones only for jaw and eyes. The best fit for us is a hybrid that keeps our decal eyes, brows and mouth (this already matches VRM's TextureTransformBind) and adds a small, hand-designed set of shape keys for mass. Add a whole-head lattice for takes. Full ARKit-52 or Rigify face rigs are not needed for the first two weeks.

### Cited Findings
**Stand By Me Doraemon (2014, Shirogumi; directors Ryuichi Yagi and Takashi Yamazaki): confirmed facts only**
- Facial animation used "facial targets" (フェイシャルターゲット, a shape-based, morph-target style approach). Yoshi Takeuchi (BG and asset team leader) built them to match art director Makoto Hanabusa's sketches and checked each one. Rigging was a separate step done with the rig team. Nobita's model went through many rounds of rig fixes. — [CGWORLD interview, 2014](https://cgworld.jp/interview/1408-sbmd.html)
- Eyes: Nobita has no lashes. When his eyes close to a single line, a material darkens the polygons as the lids close. Doraemon's eyes switch between several eye materials as the model moves. For the manga-style "three-line" squint, the eyelid and the inner line of the under-eye bag were merged into one shape. Shizuka's eyeballs are tilted slightly to form the cheek line. — [CGWORLD interview](https://cgworld.jp/interview/1408-sbmd.html)
- Mouth: "poko" is the Fujiko-style pouting shape at the mouth corner. Its shape changes with camera angle, so there are side and diagonal variants (横ポコ / 斜めポコ). Doraemon's mouth covers about half his face, so big expressions stretched the textures. The team found the acceptable limits by repeated test renders. — [CGWORLD interview](https://cgworld.jp/interview/1408-sbmd.html)
- Doraemon's blue/white boundary lines are textured displacement rather than modelled grooves. This was agreed with the rig staff because complex meshes were hard to control. Suneo's brows sat inside his hairline and expressions needed flesh above the brows, so the forehead was widened. — [CGWORLD interview](https://cgworld.jp/interview/1408-sbmd.html)
- Tools: 3ds Max 2012 for Nobita's model (first film). The sequel kept 3ds Max as the main DCC tool (moving from 2011 to 2017), rendered in V-Ray, adopted Nuke and ACES, and reused first-film assets, though compatibility problems made full reuse hard. — [CGWORLD interview](https://cgworld.jp/interview/1408-sbmd.html); [CGWORLD 2021 feature on STAND BY ME Doraemon 2](https://cgworld.jp/feature/202101-cgw269t2dora.html)
- Characters were built with most of their expressions included during the asset phase (about the first 1.5 years of a 3.5-year schedule). Doraemon is about 290k polygons and Nobita about 850k. A frame took 1–3 hours to render. This comes from search snippets of the ITmedia interview; the fetched page text was garbled, so treat the figures as lightly verified. — [ITmedia PC USER, 2014](https://www.itmedia.co.jp/pcuser/articles/1408/14/news030_2.html); [ITmedia p3](https://www.itmedia.co.jp/pcuser/articles/1408/14/news030_3.html)

**Shape keys and blendshape conventions**
- Blender Studio (Rik Schutte, 24 Feb 2025) proposes shape-key-based facial rigging for artist-directed faces. In the prototype, lips, mouth corners, cheeks, nostrils and brows use only shape keys, while jaw, head, neck, eyes, nose and ears use bones. Control bones drive the shape keys through drivers.
  - Workflow: deform a duplicate face with a temporary weight-painted bone, extract key poses (about 85% of the final shape), then sculpt them, mask them, and split them into left and right with weights.
  - The article says Blender "does not support this workflow very well" for non-destructive iteration. — [Blender Studio blog](https://studio.blender.org/blog/proposal-facial-rigging-with-shape-keys)
- VRM 1.0 expression presets (a free schema we can use as a naming standard):
  - Emotions: happy, angry, sad, relaxed, surprised
  - Visemes: aa, ih, ou, ee, oh
  - Blinks: blink, blinkLeft, blinkRight
  - Gaze: lookUp, lookDown, lookLeft, lookRight
  - Also neutral.
  - `overrideBlink`, `overrideLookAt` and `overrideMouth` set to none/block/blend let a strong emotion suppress blinks or visemes. `isBinary` snaps a weight to 0 or 1.
  - Binds: MorphTargetBind (shape keys), MaterialColorBind, and TextureTransformBind (UV scale/offset of a texture). TextureTransformBind is exactly our atlas-cell decal system. — [VRM 1.0 expressions spec](https://github.com/vrm-c/vrm-specification/blob/master/specification/VRMC_vrm-1.0/expressions.md)
- ARKit's face set is 52 named blend-shape locations (eyes 14, jaw 4, mouth 23, brows 5, cheeks 3, nose 2, tongue 1: eyeBlinkLeft, jawOpen, mouthSmileLeft, browInnerUp, cheekPuff, ...). Apple's page did not render in the fetch, so the names come from Apple's published list in my training knowledge. Check them on the page before hard-coding. — [Apple ARFaceAnchor.BlendShapeLocation](https://developer.apple.com/documentation/arkit/arfaceanchor/blendshapelocation)
- NVIDIA's Audio2Face-3D solves its output into ARKit blendshape weights that "custom blendshape face rigs" can use. This makes ARKit naming useful if we ever adopt it (see section 3). — [Audio2Face-3D paper, arXiv 2508.16401](https://arxiv.org/html/2508.16401v1)

**Bone-based: Rigify face**
- Rigify's add-on code is GPL-2.0-or-later. The generated rig UI template carries `SPDX-License-Identifier: GPL-2.0-or-later`. — [Debian source of rig_ui_template.py](https://sources.debian.org/src/blender/4.3.2%2Bdfsg-2/scripts/addons_core/rigify/rig_ui_template.py)
- A forum reply attributed to the Rigify side says generated rigs, including the UI script, belong to the user and may be sold. The UI script must stay GPL-compatible if distributed. This is informal; there is no formal licence exception. — [BlenderArtists thread](https://blenderartists.org/t/rigify-can-i-sell-products-if-i-use-it-to-generate-my-rigs/654042/24)
- Rigify has an "Upgrade Face Rig" path to the newer modular face system. Old poses may not carry over. Rigify can run a Python text block after generation, with the new rig active. — [Blender manual 5.0, Rigify basics](https://docs.blender.org/manual/en/5.0/addons/rigging/rigify/basics.html)

**Hybrid "2D eyes on 3D face"**
- OLM Digital's eye system for Japanese animation supports elongated irises and pupils, a corneal bump and refraction, caustics and catchlights. Its render pass exports data so the final look can be adjusted in compositing. — [SIGGRAPH 2020 talk, Derouet-Jourdan, Ichikawa, Salvati](https://history.siggraph.org/?p=76951)
- A 2026 Blender 5.0 tutorial (technique by Robert Poole) builds flat stylised eyes from spheres flattened with Lattice Deform. A pupil bone tracks a second bone in front of it, an inverted Copy Rotation is added, and the setup is parented to the head bone. — [80.lv, 16 Apr 2026](https://80.lv/articles/tutorial-how-to-rig-flat-eyes-for-stylized-3d-characters-in-blender)

### Inferences
- The Doraemon facts support our direction. Shirogumi deformed the face with designed shapes ("facial targets", "poko" corners, merged lid+bag squint), but kept many readable graphic elements in materials and textures: lid-line darkening, switched eye materials, displacement lines. A hybrid of 3D mass shapes plus 2D graphic decals is therefore a known-good feature-film pattern, not a compromise.
- "Poko varies with camera angle" suggests a per-shot or view-dependent corrective. We can drive a mouth-corner shape key from the angle between the camera and the head's forward vector.
- **Ranked facial-system shortlist** (licence, then effort):
  1. **Hybrid: keep the decal atlas and add 10–14 "mass" shape keys we build ourselves.** No licence issue.
     - Keys: jawOpen (chin and lower face drop), mouthWide and mouthNarrow, smile cheek squash L/R (cheek up, lower lid pushed up), frown, browUp/browDown/browIn mass L/R, eyeWide and eyeSquint socket L/R, cheekPuff, headSquash and headStretch.
     - Drive them from the same expression names that pick decal cells, using a VRM-style override table.
  2. **Lattice (or Simple Deform) around the head for take squash and stretch.** Built into Blender; animate the lattice shape keys or drive them with bones. It works on any head, no matter the topology.
  3. **ARKit-52-named subset** (rename or alias our keys to jawOpen, mouthSmileLeft, browInnerUp, ...). This keeps Audio2Face-3D and other blendshape tools open later at no cost.
  4. **Rigify face**: TOOL-ONLY (GPL generator, but the output is ours). It is bone-heavy and built for realistic, meshed facial features. Poor value for decal faces within two weeks.
  5. **MPFB2 faceunits/visemes packs**: FLAME licence (see section 2) and MakeHuman topology. Reference only.
- **Excluded**: Faceit, FaceKeys and RealFace Rig (paid, Superhive).

### Gaps
- No public source found on how Shirogumi animated faces: keyframe or capture, how many targets per character, or any 3ds Max plug-ins. CGWORLD issue 193 (Aug 2014) reportedly covers animation, but it is print and was not available.
- The licence of the VRM specification text was not shown on the spec page. We only use the preset names as a schema, so the risk is low.
- A headless `rigify_generate` call was not confirmed in docs. The operator `bpy.ops.pose.rigify_generate()` exists in Rigify but was not verified on 5.2.

## 2. Free tools to create blendshape sets on a custom head (MPFB2, ARKit generators, Surface Deform and Data Transfer)

### Takeaway
No free, permissively licensed "ARKit generator for any head" turned up. The commercial ones (Faceit, FaceKeys, RealFace) are paid. The practical route is to build our own small set procedurally in bpy, using region weights plus offsets, or to sculpt once per character family. Copy the sets onto new heads with Surface Deform's "Save/Apply as Shape Key". MPFB2's core assets are CC0, but its viseme and face-unit packs carry no stated licence.

### Cited Findings
- MPFB licences:
  - MPFB code is GPL; MakeHuman code is AGPL.
  - "All core assets are shared under Creative Commons, CC0": no payment, notice or attribution needed.
  - The page talks about "core assets" and does not name asset packs. — [MakeHuman licence page](https://static.makehumancommunity.org/about/license.html)
- MPFB 2.0.15 added Face operations that load three packs:
  - visemes01: 22 Microsoft-style viseme keys
  - visemes02: 15 Meta/VR-style keys, e.g. `viseme_aa`, `viseme_CH`, `viseme_sil`
  - faceunits01: ARKit face units
  - MPFB 2.0.16 added an expression tool that drives shape keys directly and saves expressions as JSON. — [MPFB 2.0.15 notes](https://static.makehumancommunity.org/mpfb/releases/release_2015.html); [MPFB 2.0.16 notes](https://static.makehumancommunity.org/mpfb/releases/release_2016.html); [MPFB lipsync docs](https://static.makehumancommunity.org/mpfb/docs/lipsync.html)
- The faceunits01 page credits Mika Suominen ("ARKit style faceunits", 0.2 MB) and states no licence. The release notes call the viseme packs "contributed". — [faceunits01 page](https://static.makehumancommunity.org/assets/assetpacks/faceunits01.html); [MPFB 2.0.15 notes](https://static.makehumancommunity.org/mpfb/releases/release_2015.html)
- Surface Deform:
  - Bind records the modified mesh against the target. After that, changes to the target's mesh deform the bound mesh.
  - The target must not have edges shared by more than two faces, concave faces, doubled vertices, or faces with collinear edges.
  - Artifacts grow with the distance between the meshes.
  - Falloff, Strength, Vertex Group and Sparse Bind options are available. — [Blender manual, Surface Deform](https://docs.blender.org/manual/en/latest/modeling/modifiers/deform/surface_deform.html)
- Two modifier menu options capture the result as a shape key. "Apply as Shape Key" stores the modifier result in a new relative shape key and removes the modifier. "Save as Shape Key" does the same but keeps the modifier. Mesh only. — [Blender docboard commit, 2020](https://lists.blender.org/pipermail/bf-docboard-svn/2020-August/000443.html)
- Blender only joins meshes as shapes when they have the same vertex count. Applying modifiers to meshes that already have shape keys needs add-ons. — [Apply Modifiers With Shape Keys extension](https://extensions.blender.org/add-ons/apply-modifiers-with-shape-keys/)
- Paid ARKit shape-key generators exist: FaceKeys (automatic ARKit shape keys, works on realistic and anime heads), RealFace Rig (52 ARKit keys) and Faceit. All are EXCLUDED as paid. — [FaceKeys](https://superhivemarket.com/products/facekeys); [RealFace Rig](https://superhivemarket.com/products/realface-rig/faq); [Faceit](https://superhivemarket.com/products/faceit?search_id=42601646)
- Audio2Face's retargeting assumes the character has ARKit-schema blendshapes. The paper notes the template and subject "share consistent topology", with deformation transfer available otherwise. — [arXiv 2508.16401](https://arxiv.org/html/2508.16401v1)

### Inferences
- **Recommended pipeline (all built-in Blender, no licence risk):**
  1. **Build the key set once on a "master toon head"** in a bpy script.
     - For each key, define a vertex-weight region by geometric rule: distance from the mouth-corner empty, the brow line, the cheek bulge centre, and so on.
     - Move vertices by a weighted vector, e.g. cheek up and forward for a smile squash, or jaw rotation about a pivot for jawOpen.
     - Smooth with a few passes of averaged deltas (Corrective Smooth logic).
     - Create the key with `obj.shape_key_add(name=..., from_mix=False)`, then write `key.data[i].co`. Hand-touch it in a sculpt pass only if needed.
  2. **Copy onto other characters.** Surface-Deform-bind the new head to the master, set the master's key to 1.0, then call `bpy.ops.object.modifier_apply_as_shapekey(modifier=..., keep_modifier=True)` once per key. Rename to the master's key name.
     - The operator name comes from Blender's Python API; verify it on 5.2.
     - This only works well when proportions are similar. Big cartoon proportion differences need the region-rule generator re-run per head instead.
  3. **Drive keys from a few custom properties on the head**, in VRM style: `expr_happy`, `viseme_aa`, `take`, ... Use drivers (`key_block.driver_add("value")`) so the decal-cell picker and the shape keys read the same channels.
- Because our heads are smooth, low-detail toon meshes, the region-rule generator is the realistic two-week option. It avoids per-character sculpting, which is how commercial generators work, judging by their product pages.
- **MPFB2 packs**: FLAME. The site-wide CC0 statement covers "core assets", and these packs are contributed and unlabelled. Their topology is also the MakeHuman basemesh, not our heads. Use them only as visual reference for what an ARKit unit should look like.

### Gaps
- No MIT, Apache or CC0 open-source "ARKit shape-key generator for arbitrary meshes" was found in 2025–2026 searches. The results were all paid add-ons.
- The licence of MPFB visemes01, visemes02 and faceunits01 is unconfirmed. Ask the MakeHuman community, or check the pack metadata after a permitted download.
- Data Transfer modifier: not checked here whether it can carry shape keys. My understanding is that it transfers vertex groups, normals, UVs and colours, not shape keys. Verify before relying on it.

## 3. Lip-sync tools: Rhubarb, MFA, Allosaurus, whisper + CMUdict, wav2vec2 phoneme models, and audio-to-blendshape models (Audio2Face 2025) on 4 GB or CPU

### Takeaway
Keep Rhubarb (MIT, CPU, Windows CLI, Preston-Blair-style A–H/X) as the main lip-sync engine. Always pass the script text with `-d`, and improve how its shapes drive the face: jaw weight, lead time, co-articulation. whisper.cpp (MIT) word times plus CMUdict (BSD-2) phonemes and stress are the free cross-check and accent source. MFA (MIT code, CC BY 4.0 models) is the precise optional upgrade.

NVIDIA Audio2Face-3D runs within 4 GB and outputs ARKit weights. Its models are under a custom NVIDIA licence (FLAG) and it is trained on realistic faces, so it is a stretch option. Allosaurus (GPL-3.0) and NeuroSync (revenue-capped licence) are out.

### Cited Findings
**Rhubarb Lip Sync**
- Licence: MIT, © Daniel Wolf. Bundled PocketSphinx, sphinxbase and the CMU Sphinx US English acoustic model use variations of the 2-clause BSD licence. Other bundled parts are MIT, BSD, Boost or WTFPL. — [Rhubarb LICENSE.md](https://raw.githubusercontent.com/DanielSWolf/rhubarb-lip-sync/master/LICENSE.md)
- Mouth shapes:
  - A: closed (P/B/M)
  - B: slightly open, clenched teeth (most consonants)
  - C: open (EH/AE)
  - D: wide open (AA)
  - E: slightly rounded (AO/ER)
  - F: puckered (UW/OW/W)
  - Optional extended shapes: G (F/V teeth on lip), H (long L), X (idle/rest)
- Recognisers: PocketSphinx (default, English only) or phonetic (any language, less precise).
- Options: `-d` dialog file (recommended for reliability), `-f tsv|xml|json|dat`, `--extendedShapes`, `--datUsePrestonBlair`, `--threads`, `--machineReadable`.
- Inputs: WAV and OGG. Platforms: Windows, macOS, Linux.
- About 2.8k stars. — [Rhubarb README](https://github.com/DanielSWolf/rhubarb-lip-sync)
- The latest release is v1.14.0 (Spine/After Effects fixes). v1.13.0 improved the "F" rules for basic shapes. The release page did not show years. — [Rhubarb releases](https://github.com/DanielSWolf/rhubarb-lip-sync/releases)

**Montreal Forced Aligner**
- Software is MIT. It installs with `conda install -c conda-forge montreal-forced-aligner` and is built on Kaldi. The current line is MFA 3.x. — [MFA GitHub](https://github.com/MontrealCorpusTools/Montreal-Forced-Aligner)
- Models default to a CC BY 4.0 licence, though this can be configured. The English MFA acoustic models (US, UK, ...) are listed as CC BY 4.0, so they need attribution. — [MFA model docs](https://montreal-forced-aligner.readthedocs.io/en/latest/user_guide/models/model_versions.html); [mfa-models releases](https://github.com/MontrealCorpusTools/mfa-models/releases)

**Phonemes and recognisers**
- Allosaurus (universal phone recogniser): GPL-3.0 according to two secondary listings. A downstream project notes it cannot license its Allosaurus plug-in permissively because of this. **EXCLUDED** as a library. — [kandi listing](https://kandi.openweaver.com/python/xinjli/allosaurus); [awesome.ecosyste.ms](https://awesome.ecosyste.ms/projects/github.com%2Fxinjli%2Fallosaurus); [ovos plugin note](https://libraries.io/pypi/ovos-audio2ipa-plugin-allosaurus)
- `facebook/wav2vec2-lv-60-espeak-cv-ft` (wav2vec2-large-lv60 fine-tuned on Common Voice to output phonetic labels): licence metadata is apache-2.0. An ONNX export exists. — [HF model](https://huggingface.co/facebook/wav2vec2-lv-60-espeak-cv-ft); [ONNX export](https://huggingface.co/sadda-speech/wav2vec2-espeak-ctc)
- CMUdict: 2-clause BSD (0.7a, 0.7b and the GitHub copy). Research and commercial use is unrestricted; redistributors are asked to acknowledge the origin. One repo calls it public domain, which conflicts with the rest. — [Wikipedia: CMU Pronouncing Dictionary](https://en.wikipedia.org/wiki/CMU_Pronouncing_Dictionary); [cmusphinx/cmudict](https://github.com/cmusphinx/cmudict); [LICENSE-CMUDICT copy](https://docs.rs/crate/cmudict-fast/latest/source/LICENSE-CMUDICT)
- whisper.cpp: MIT. It has split-on-word (`-sow`) and word-timestamp threshold (`-wt`) options; we already call it with `-ml 1 -sow`. A third party (whisper-timestamped) argues Whisper's native word timestamps are less robust, since Whisper was not trained to emit per-word times. — [ggml-org/whisper.cpp](https://github.com/ggml-org/whisper.cpp); [whisper-timestamped](https://github.com/linto-ai/whisper-timestamped)

**Audio-to-blendshape models**
- NVIDIA Audio2Face-3D (open-sourced 2025):
  - Licences: SDK under MIT, training framework under Apache, models as open weights under the NVIDIA Open Model License. Audio2Emotion models use a separate custom licence and are gated on Hugging Face. — [NVIDIA blog](https://developer.nvidia.com/blog/nvidia-open-sources-audio2face-animation-model); [SDK README](https://raw.githubusercontent.com/NVIDIA/Audio2Face-3D-SDK/main/README.md)
  - Models: v3.0 is a diffusion model (about 1.8×10⁸ parameters, HuBERT). v2.3 (Mark, Claire, James) is a regression model (about 1.86×10⁷ parameters, wav2vec2). Both take 16 kHz audio and output skin, tongue, jaw and eyeball motion. Both are marked "ready for commercial/non-commercial use". — [HF v3.0](https://huggingface.co/nvidia/Audio2Face-3D-v3.0); [HF v2.3-Mark](https://huggingface.co/nvidia/Audio2Face-3D-v2.3-Mark)
  - SDK requirements: CUDA ≥12.8 and <13, TensorRT ≥10.13, Python 3.8–3.10, "4GB+ GPU memory recommended", 8 GB RAM. Runs on Windows 10/11 and Linux. No CPU fallback is documented. The only DCC integration named is Maya-ACE (no Blender plug-in). — [SDK README](https://raw.githubusercontent.com/NVIDIA/Audio2Face-3D-SDK/main/README.md)
  - Output and performance (paper):
    - Post-processing then a blendshape solve gives ARKit weights in [0,1], with sparsity, temporal smoothness and symmetry constraints. The solve can be limited to a subset of keys.
    - GPU memory: v2.3 uses 0.6 GB for 8 tracks; v3.0 uses 1.4 GB for one track.
    - It takes 11 one-hot emotions (joy, anger, amazement, cheekiness, ...).
    - The authors note upper-face and eye motion can look simple, because the model sees only a short audio window. — [arXiv 2508.16401](https://arxiv.org/html/2508.16401v1)
  - NVIDIA Open Model License (24 Oct 2025 text):
    - "Models are commercially usable." NVIDIA "claims no ownership rights in outputs".
    - If you distribute the model, include the notice "Licensed by NVIDIA Corporation under the NVIDIA Open Model License".
    - If you bypass a safety guardrail without a replacement, "your rights under this Agreement will automatically terminate".
    - Use must follow NVIDIA's Trustworthy AI terms. Governed by Delaware law. — [NVIDIA Open Model License](https://www.nvidia.com/en-us/agreements/enterprise-software/nvidia-open-model-license/)
- NeuroSync (68 coefficients, 61 ARKit-related): dual licence, MIT only for businesses under $1M per year, commercial licence above that. The model is gated behind sharing contact details. **EXCLUDED/FLAG**, because it is not plain MIT. — [search summary of NeuroSync pages](https://huggingface.co/convaitech/NEUROSYNC); [NeuroSync Local API](https://github.com/marnec/NeuroSync_Local_API)
- dlp3d-ai/audio2face: MIT code, built on UniTalker and Wav2Vec2, with an ONNX path. 7 stars. ARKit output and CPU speed are unconfirmed. — [awesome.ecosyste.ms entry](https://awesome.ecosyste.ms/projects/github.com%2Fdlp3d-ai%2Faudio2face)

**Blender lip-sync add-on**
- Charley3d "Lip Sync": GPL-3.0, uses Vosk, Phonemizer and eSpeak, about 25–30 languages, Blender 4.4+. It is GUI-driven with no documented headless API, and its main mode projects a viseme sprite sheet. MPFB notes it is not updated for Blender 5.x and points to a community fork (holoccha/lip-sync). TOOL-ONLY, low value for us. — [Charley3d/lip-sync](https://github.com/Charley3d/lip-sync); [MPFB lipsync docs](https://static.makehumancommunity.org/mpfb/docs/lipsync.html)

**Lip-sync craft models**
- Jason Osipa's *Stop Staring* builds the simplest lip sync from relative shapes, Wide/Narrow and Open/Closed, mixed together. Its visemes chapter covers weighting rules, opposites, "stepping", "capping the ends" and timing that comes earlier than the sound. — [O'Reilly TOC ch.1](https://www.oreilly.com/library/view/stop-staring-facial/9780470609903/ch01.html); [ch.4](https://www.oreilly.com/library/view/stop-staring-facial/9780470609903/ch04.html)
- JALI (SIGGRAPH 2016) models speech with two separate anatomical actions, Jaw and Lip, so the same viseme can be played mumbled or over-articulated. — [JALI paper](https://dgp.toronto.edu/~elf/JALISIG16.pdf); [SIGGRAPH history](https://history.siggraph.org/?p=102850)

### Inferences
- **Ranked lip-sync shortlist:**
  1. **Rhubarb + `-d` script text** (OK: MIT/BSD; CPU; already installed). Upgrades to make:
     - Map each shape to a decal mouth cell plus a `jawOpen` and `mouthWide/Narrow` shape-key weight. Starting points:
       - A=0 jaw / narrow
       - B=0.1
       - C=0.35
       - D=0.7
       - E=0.3 / narrow
       - F=0.15 / pucker
       - G=0.1
       - H=0.3
       - X=0
     - Lead the mouth one to two frames ahead of the audio (Osipa's "timing that comes earlier").
     - Drop isolated one-frame shapes, i.e. Osipa's "stepping/capping".
     - Scale jaw weight by loudness (RMS) to get JALI-style articulation intensity: shouting opens the jaw more for the same viseme.
  2. **whisper.cpp words + CMUdict** (OK: MIT + BSD-2; CPU; whisper is already wired).
     - Split each word's whisper span across its CMUdict phonemes, weighting vowels longer, as a fallback when Rhubarb misreads.
     - Use CMUdict stress digits (0/1/2 on vowels) to place brow and head accents on stressed syllables (see section 4).
     - Choose a g2p fallback for out-of-dictionary words only after a licence check.
  3. **MFA 3.x** (OK: MIT code; CC BY 4.0 models need a credit line such as "Montreal Forced Aligner English model, CC BY 4.0").
     - Gives the best phone boundaries when the transcript is known. Install through conda; CPU only.
     - Install cost: about one day. Use it only if Rhubarb timing is a visible problem.
  4. **wav2vec2-lv-60-espeak-cv-ft** (OK: Apache-2.0).
     - Recognises phonemes from audio without a transcript. It should run on CPU or within 4 GB (a large-size wav2vec2; size not checked).
     - Use the CTC output directly and avoid the phonemizer/eSpeak text path (see gaps).
  5. **Audio2Face-3D v2.3** (FLAG: NVIDIA Open Model License, a custom licence outside our whitelist; commercial use allowed, with the notice and guardrail-termination clauses above).
     - Needs CUDA 12.8 and TensorRT 10.13 on the RTX 3050. v2.3 fits easily (0.6 GB for 8 tracks).
     - It needs ARKit-named keys on our heads, and its motion is realistic, so it will under-act for cartoons. At most, use it for jaw, lip and tongue timing curves, then exaggerate them.
     - Audio2Emotion is gated with a custom licence: skip it.
- **Excluded**: Allosaurus (GPL-3.0), NeuroSync (revenue-capped), Charley3d Lip Sync as a dependency (GPL; Rhubarb already covers the need).

### Gaps
- The Rhubarb v1.14.0 release year was not visible. Check the date on the releases page; our installed version is reported by `_rhubarb_version()`.
- No accuracy benchmark comparing Rhubarb with MFA or wav2vec2 on TTS audio was found.
- The licence of the English MFA dictionary (as opposed to the acoustic model) was not confirmed.
- eSpeak-ng and phonemizer licences were not verified here. They are widely reported as GPL-3.0, so check before using the wav2vec2 tokenizer's text-to-phoneme path. The Common Voice dataset terms behind the wav2vec2 fine-tune were not checked either.
- The licence of the Allosaurus model weights and the LICENSE file in the primary repo were not opened directly; secondary sources only.
- Audio2Face-3D on an RTX 3050 laptop (Ampere is a supported architecture) has not been tested. The 4 GB "recommended" figure is from the README.

## 4. Expression craft for cartoons: takes, brow-led acting, eye darts and saccades, blink rules, asymmetry, holds (with research)

### Takeaway
The research gives concrete rules we can code:
- blink rate by mode: about 17/min at rest, 26/min in conversation, 4.5/min reading
- gaze shifts over about 33° almost always carry a blink that starts with the head or eye movement
- real blinks close fast and open slowly; cartoon heads rated best at about 7 frames at 30 fps, with full closure
- statistical saccades beat static or random eyes

Takes follow anticipation → extreme → hold → settle. The extreme needs at least about 5 frames (24 fps) to register, and the anticipation should land 4–5 frames before the accent.

### Cited Findings
**Takes (Tex Avery / Tom and Jerry lineage)**
- Avery is credited as father of the wild take; Hanna and Barbera adopted wild takes in Tom & Jerry soon after. Irv Spence animated the wildest Tom & Jerry moments. — [Cartoon Brew](https://www.cartoonbrew.com/classic/a-thrilling-tour-through-the-history-of-wild-takes-in-animation-243744.html); [Cartoon Brew on Irv Spence](https://www.cartoonbrew.com/animators/animator-spotlight-irven-spence-231352.html)
- Timing (Cartoon Brew):
  - Avery's rule of thumb was that the eye needs about five frames to register an action.
  - He brought a threat in about four or five frames before the hit.
  - Extremes go beyond reality: eyes balloon, jaws stretch, tongues flap.
  - Jim Tyer's "shrink take" shrinks briefly before the outburst.
  - Avery's early takes were slow and lush; his later ones were near-instant.
  - Barbera's advice was to pair wild takes with equally wild sound effects. — [Cartoon Brew](https://www.cartoonbrew.com/classic/a-thrilling-tour-through-the-history-of-wild-takes-in-animation-243744.html)
- Take sequence: the character sees something, anticipates (head drops quickly), then hits the accent. The take heightens the surprise. — [Envato Tuts+ cartoon fundamentals](https://design.tutsplus.com/tutorials/cartoon-fundamentals-how-to-create-movement-and-action--vector-19904)
- Anticipation and squash-and-stretch are core principles in Thomas and Johnston's *The Illusion of Life*. — [GWU 12 principles PDF](https://icg.gwu.edu/sites/g/files/zaxdzs6126/files/downloads/12principles_2.pdf); [TV Tropes summary](https://www.tvtropes.org/pmwiki/pmwiki.php/Main/TheTwelvePrinciplesOfAnimation)
- In Doraemon, large mouth expressions stretched textures, and limits were set by test renders. — [CGWORLD](https://cgworld.jp/interview/1408-sbmd.html)

**Blinks**
- Trutoiu, Carter, Matthews and Hodgins (ACM TAP 2011, Disney Research/CMU): real blinks close fast and open more slowly, with the eyelid easing back into place. Animation textbooks wrongly prescribe symmetric blinks with equal frames for closing and opening, and linear lid motion.
  - Blinks built from the tracked data, with full lid closure, were rated more natural than the textbook versions.
  - Rank order: model > asymmetric ease-in/out > symmetric ease > asymmetric linear > symmetric linear.
  - Of the durations tested (7, 9, 11 and 13 frames at 30 fps), the cartoon character rated best at 7 frames and the photoreal one at 9. The difference between 7 and 9 was not significant; 11 and 13 rated worse.
  - The lower lid also moves horizontally.
  - Tracked actors blinked 8.2, 27.0 and 6.6 times per minute.
  - The authors note that natural motion depends on how the character looks. — [Trutoiu et al. 2011 PDF](https://la.disneyresearch.com/wp-content/uploads/Modeling-and-Animating-Eye-Blinks-Paper.pdf); [CMU RI page](https://www.ri.cmu.edu/publications/modeling-and-animating-eye-blinks)
- Bentivoglio et al. 1997 (150 subjects): mean blink rate 17/min at rest, 26/min in conversation, 4.5/min reading. — [PubMed 9399231](https://pubmed.ncbi.nlm.nih.gov/9399231/)
- Evinger et al. 1994, "Not looking while leaping": the lid-closing muscle was active in 97% of saccadic gaze shifts larger than 33°. Blinks typically started together with head and/or eye movement ("gaze-evoked blinks"). — [Stony Brook record](https://researchconnect.stonybrook.edu/en/publications/not-looking-while-leaping-the-linkage-of-blinking-and-saccadic-ga/)
- In a later monkey study, blink probability rises with gaze amplitude, and faster when the head is unrestrained. — [PMC3151614](https://pmc.ncbi.nlm.nih.gov/articles/PMC3151614)

**Saccades and gaze**
- Lee, Badler and Badler 2002 ("Eyes Alive", ACM TOG): a statistical saccade model built from eye-tracker data. It covers magnitude, direction, duration, velocity and inter-saccade interval, with separate talking and listening modes. It was rated more realistic than static or random eyes.
  - A later critique notes it ignored gaze–eyelid coupling and vergence.
  - SmartBody implemented it. — [UPenn repository](https://repository.upenn.edu/hms/51); [SIGGRAPH history](https://history.siggraph.org/?p=118454); [Springer reference entry](https://rd.springer.com/referenceworkentry/10.1007/978-3-319-30808-1_3-1)
- Ruhland et al. 2015 (Computer Graphics Forum 34(6):299–326) reviews eyeball, eyelid and head physiology and how they are modelled. It covers saccades, VOR, smooth pursuit, vergence, eyelid movement and combined eye–head movement, and ends with guidelines for character animators. — [Eurographics DL](https://diglib.eg.org:443/xmlui/handle/10.1111/cgf12603); [2014 STAR "Look me in the eyes"](https://peopleandrobots.wisc.edu/publications/look-me-in-the-eyes-a-survey-of-eye-and-gaze-animation-for-virtual-agents-and-artificial-systems-inproceedings/)
- Blinks and lid saccades are listed as periocular components of eye motion. — [Jörg et al. 2018](https://www.uni-bamberg.de/fileadmin/cg/publications/joerg18/Joerg18_jitterAdjustment.pdf)

### Inferences
- **Procedural rules to code** (into `acting.py` / `toonface.py`; numbers at 24 fps):
  1. **Blink scheduler.**
     - Poisson-like intervals at a mean of 17/min when idle or listening and 26/min when speaking, with jitter. Reduce it to about 5/min for "reading" or concentrating beats.
     - Always add a blink when the head turns more than about 30° or the eyes jump far. Start it on the same frame the turn starts (Evinger).
     - Keep the existing blink on every expression change.
     - Shape: close in 2 frames, hold closed 1 frame, open in 3–4 frames with ease-out. About 6–7 frames at 24 fps ≈ the 7 frames at 30 fps (233 ms) that rated best on the cartoon head. Close fully.
     - Sleepy or sad: slower opening. Surprise: suppress blinks during the take hold (a VRM `overrideBlink: block` analogue).
  2. **Saccades.** Two modes, after Eyes Alive.
     - Speaking: more frequent small darts, glancing away and back at phrase ends.
     - Listening: longer fixations on the speaker.
     - Make each dart 1–2 frames (a pop on twos), not a slow interpolation.
     - These darts and intervals are craft defaults; the paper's exact distribution parameters were not obtained (see gaps).
  3. **Takes.**
     - Anticipation: about 4–6 frames, shrink or squash down, eyes squint or close, head dips.
     - Snap to the extreme in 1–2 frames: head-lattice stretch, eyeWide, jawOpen high, brows up to max, pupils small.
     - Hold the extreme for at least 5 frames (Avery's registration minimum); for big takes, 8–12.
     - Settle over 6–10 frames with one overshoot past neutral before resting on the new expression.
     - Trigger a sound-effect cue on the snap frame (Barbera).
  4. **Brow-led acting.**
     - Fire a brow accent (browUp or browDown, about 0.3–0.5) 2–4 frames before each CMUdict primary-stress syllable on emphasised words.
     - Change the emotional expression on the brows first, then the eyes, then the mouth, offset 1–3 frames. This "lead with the brows" ordering is our craft inference, not a cited finding.
  5. **Asymmetry.** Offset left and right channels by 1–2 frames and 10–25% in weight on brows, smile and squint. Never play perfect mirror shapes on holds.
  6. **Holds.** For holds over 12 frames, keep the face alive with a micro-drift (≤5% weight noise on brows and lids) and one eye dart. A fully frozen face looks dead, the same point Blue Sky makes about eyes.

### Gaps
- No primary source found giving frame counts for the settle and overshoot phase of a take (Williams' *Animator's Survival Kit* and Blair's *Cartoon Animation* are print). The settle timing above is craft inference.
- The Eyes Alive distribution parameters (saccade duration and amplitude formula, interval tables) were not retrieved: the PDF URL redirected and the SmartBody doc returned 404.
- The Ruhland review's exact animator guidelines, including the upper-lid-follows-vertical-gaze rule and the threshold where the head joins a gaze shift, were not retrieved because the PDF fetch was empty. The lid-follow rule is widely used, but here it is unsourced.
- No study found on blink rate for cartoon characters, or on viewers' tolerance for exaggerated takes in 3D.

## 5. Eyes for appeal: specular highlights, pupil dilation, eyelid follow on gaze, wet line; how stylised 3D films keep eyes alive

### Takeaway
Studios treat eyes as their own sub-pipeline:
- deformable eyeballs, with iris and pupil scaled, squashed and rotated independently
- catchlights placed for the light and the camera, often on a separate controllable layer
- lid shapes that follow the gaze
- compositing controls for speculars

For our decal eyes, the cheapest high-value wins are:
- a catchlight decal that stays fixed to the light/camera rather than riding with the iris
- a pupil-scale channel for emotion
- upper-lid shape keys or cells driven by gaze pitch
- Doraemon-style material switching for closed and squint lids

### Cited Findings
- **Blue Sky Studios** (SIGGRAPH 2017, Molina Lopez and Richards):
  - Their cartoony style needs "tremendously deformed" eyeballs, with options to keep the pupil and iris perfectly round or let them deform with the eyeball.
  - Animators need to squash, stretch and rotate iris and pupil independently of the eyeball.
  - Big eyes in shallow heads are cut by geometry or shaders so they never poke through the skin.
  - A render overlay in the viewport shows gaze as refracted through the cornea bump, so the gaze animators see matches the render.
  - A compositing tool with over 100 parameters controls speculars and reflections.
  - The same pipeline handled the bean-shaped eyes of The Peanuts Movie. — [Blue Sky talk PDF](https://history.siggraph.org/wp-content/uploads/2022/09/2017-Talks-Lopez_The-Eyes-Have-It-Comprehensive-Eye-Control-for-Animated.pdf)
- **OLM Digital** (Japanese animation): an eye system with elongated irises and pupils, corneal bump and refraction, caustics and catchlights, and render data passed to compositing for final look changes. — [SIGGRAPH 2020 talk](https://history.siggraph.org/?p=76951)
- **Shirogumi / Doraemon**: material-driven darkening as Nobita's lids close to a line, eye materials that switch with motion, and a single merged shape for the three-line squint. — [CGWORLD](https://cgworld.jp/interview/1408-sbmd.html)
- **Practitioner guidance** (tutorials and opinion, lower authority):
  - Catchlights shaped as a hemisphere mimic the lens bulge.
  - The highlight should follow the light source, not the iris, and in production it often sits on its own layer.
  - Eye rigs expose pupil and iris size, several catchlight options, and separate gaze, lid and catchlight controls.
  - Pupil dilation is used as an emotional micro-signal: interest, fear, attraction.
  - TV-style eyes may use just a base, a shadow and a highlight. — [search summary of 80.lv / CG Cookie / Superhive / shots.net pages](https://80.lv/articles/a-closer-look-at-anime-style-eyes-with-realistic-highlights-in-blender); [CG Cookie](https://cgcookie.com/posts/your-character-s-eyes-deserve-better-wayne-s-got-you-covered-in-blender); [shots.net](https://shots.net/news/view/the-eyes-have-it-how-animators-open-the-window-to-the-soul)
- **Blender Studio** has a facial-rigging training chapter on eyes. It is subscription content and was not read. — [Blender Studio training](https://studio.blender.org/training/facial-rigging/chapter/eyes/)
- **Lids in blinks**: the lower lid moves horizontally as well as vertically during blinks, a detail textbooks miss. — [Trutoiu et al. 2011](https://la.disneyresearch.com/wp-content/uploads/Modeling-and-Animating-Eye-Blinks-Paper.pdf)

### Inferences
- **Eye upgrades for our decal system, ranked by value for effort:**
  1. **Separate catchlight layer.**
     - Add a small decal (an extra material layer or atlas cell) whose UV position is set from the key-light direction projected onto the eye. It does not move with pupil offsets.
     - Add a second, smaller "bounce" highlight below it.
     - When the eyes dart, the pupil moves under a fixed highlight, which reads as a wet, curved cornea (Blue Sky's refraction idea, done in 2D).
  2. **Pupil and iris scale channel.**
     - Drive UV scale on the pupil layer (VRM TextureTransformBind-style).
     - Settings: about 0.8 for fear or surprise takes, about 1.15 for affection or interest. Ease over 6–12 frames; snap on takes.
  3. **Eyelid follow.**
     - Drive the upper-lid decal cell or a lid shape key from gaze pitch: eyes down → lid lowers about 30–50% of pupil travel.
     - Drive the lower lid slightly from smile weight (cheek push) for squash readability. This is the lid–gaze coupling Eyes Alive lacked.
  4. **Eye-socket shape keys** (eyeWide, eyeSquint) deform the head mesh around the decal. The decal then appears to stretch with the face during takes, as in the Doraemon three-line squint.
  5. **Wet line.** A thin, bright, low-opacity line along the lower lid, painted into the eye-white cell or added as an extra decal, plus a faint shadow under the upper lid.
  6. **Optional 3D eyeballs later** (flattened spheres plus a lattice, per the 2026 80.lv technique) only if decals look flat in close-ups. This is a bigger change, with cut and penetration issues as Blue Sky describes.
- **Two-week integration order:**
  - Days 1–3: master-head mass shape keys (jaw, cheek squash, brow mass, eye socket) plus drivers from expression channels.
  - Days 4–5: head lattice for takes, plus a take generator in the acting layer.
  - Days 6–7: Rhubarb-to-jaw/wide-narrow mapping, lead frames, loudness-scaled jaw.
  - Days 8–9: blink scheduler (rates, gaze-evoked, asymmetric profile) and saccade darts.
  - Day 10: catchlight layer, pupil scale, lid follow.
  - Days 11–12: Surface Deform transfer to the other cast heads.
  - Days 13–14: expression-sheet renders (`expression_sheet` tool) and full-episode viewing checks.
  - Every step uses only Blender built-ins plus our MIT/BSD tools already installed.

### Gaps
- No primary production source (studio talk or paper) found specifically on "wet line" practice in stylised 3D films, or on pupil dilation as a rig control at a major studio. That guidance is from practitioner tutorials.
- The method behind OLM Digital's 2D-look eyes (texture versus projection versus geometry) is not stated in the abstract.
- The licence and price of PM Easy Eyes (a Blender 2D/3D eye rig) were not checked, and the tool was not evaluated. — [BlenderArtists thread](https://blenderartists.org/t/pm-easy-eyes-customisable-2d-3d-eye-rig-for-blender/1651298)
