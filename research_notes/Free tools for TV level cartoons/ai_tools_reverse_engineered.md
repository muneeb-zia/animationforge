# Leading AI animation tools, reverse-engineered: what they do better than a scripted Blender pipeline, how, and free ways to copy it (as of 24 Nov 2026)

Scope note: public evidence only (vendor pages and docs, model cards, arXiv papers, reputable press). Most commercial vendors publish no architecture, so "technique" lines are marked **[confirmed]** only when a primary source states them; everything else is **[inference]**. Licence verdicts are judged against the project allowlist (CC0, MIT, Apache-2.0, BSD, CC-BY; exclude NC, CC-BY-SA, AGPL, territory-restricted, SMPL/AMASS-derived). "Custom permissive" means a vendor licence that allows commercial use but is not on the allowlist, so the owner has to decide.

## Q1. Per tool: what it does better than our pipeline, the likely technique, and the evidence

### Takeaway
Almost every leading tool beats us on the same few things: contact (feet locked, hands that really grip), physically plausible weight, performance nuance in faces and hands, and sound that lands on the action. They get there in two ways. 3D tools (Cascadeur, DeepMotion, Kimodo, Uthana, Audio2Face) add a learned or physics-based correction layer on top of kinematic motion. Video tools (Act-Two, Ray3 Modify, Wan-Animate, OmniHuman, Seedance, Veo, Sora) keep a "performance" signal (pose, face features, audio) and generate the look around it. Vendors rarely publish internals. The best evidence comes from the open models that do the same jobs (Audio2Face-3D, Kimodo, Wan-Animate, OmniHuman papers, PhysDiff, MMAudio).

### Cited Findings

#### A. 3D character animation, mocap and rigging

**Autodesk Flow Studio (formerly Wonder Studio)**
- It captures body, face and hand motion from ordinary footage with no suit or markers, then applies CG characters from a library or the user's own assets. The workflow is Upload, Scan, Export — [Autodesk Flow Studio overview](https://www.autodesk.com/products/flow-studio/overview)
- Exports include mocap data, camera tracking, alpha masks, clean plates (up to four actors removed per scene) and character passes. All are editable in Maya, Blender, Unreal or 3ds Max via USD — [Flow Studio features](https://www.autodesk.com/za/products/flow-studio/features)
- Free plan with 300 credits a month; Lite at $7 a month billed annually (one Autodesk page; may have changed) — [Flow Studio campaign page](https://autodesk.com/flowstudio)
- I found no independent technical documentation of the underlying models — (search result; see Gaps)

**Cascadeur (Nekki)**
- **[confirmed]** AutoPhysics is driven by the centre of mass. While a character is airborne, its centre of mass must follow a parabola and angular momentum stays constant. A "Physics Corrector" adjusts centre-of-mass position and character rotation on every frame to make the animation physically accurate — [Cascadeur AutoPhysics help](https://cascadeur.com/help/tools/physics_tools/autophysics), [Center of Mass help](https://cascadeur.com/help/center_of_mass), [Physics Corrector help](https://cascadeur.com/help/category/200)
- "Separation of Motion" settings decide how much linear momentum is kept (default 100) and how much rotation is cut off (default 10). Lower values give a smoother centre-of-mass path — [Separation of Motion help](https://cascadeur.com/help/category/261)
- **Licence:** under the 2025.1 end-user agreement (July 2025), Free licence holders may not use the software for commercial use, which is defined broadly (publication, making available, any non-private use). The pricing page says the Free and Educational plans allow no commercial use. Indie is shown with commercial use for revenue under $100k/yr; Pro and Teams allow full commercial use — [Cascadeur agreement](https://cascadeur.com/agreement), [Cascadeur plans](https://cascadeur.com/plans)
- The 2020 open beta was free for commercial use, but that applied only to the beta — [Animation Magazine 2020](https://animationmagazine.net/2020/07/nekki-launches-open-beta-of-animation-software-cascadeur-for-free-commercial-use)

**DeepMotion (Animate 3D, SayMotion)**
- **[confirmed]** Four foot-locking modes. Auto (default) switches between locking feet to the ground and letting them glide; Always forces a lock; Never suits airborne or underwater motion; Grounding keeps the character on the ground plane without locking. Multi-level ground support lets characters jump, climb and use different ground levels — [DeepMotion foot locking guide](https://deepmotion.com/article/foot-locking), [V2.6 release post](https://www.deepmotion.com/post/animate-3d-v2-6-release-foot-locking-modes)
- Physics simulation and foot locking are listed as core features of Animate 3D — [DeepMotion Animate 3D](https://deepmotion.com/animate-3d)

**Move.ai (Move One / Gen 2)**
- Gen 2 was announced on 6 March 2025. s2 is its most accurate single-camera model and s2-light is a faster, lower-quality option. The company says the models "harness AI and physics" — [Move.ai Gen 2](https://www.move.ai/gen-2)
- s2 includes "advanced hand and finger tracking" (Dex) and auto calibration. It tracks one person and runs as a batch job, not in real time — [Move.ai developer docs, s2](https://developers.move.ai/docs/models/s2)

**Meshy and Tripo (text/image-to-3D with auto-rig)**
- Meshy's AI auto-rigger places a skeleton and skin weights for a character in under 30 seconds (vendor claim). Humanoid and quadruped rigs use user-placed markers. "Smart Rig" rigs other models (creatures, robots, props) without markers, but those cannot use the animation library and export as GLB only — [Meshy rigging docs](https://docs.meshy.ai/en/webapp/guides/3d-model/rigging), [Meshy AI auto-rigging](https://www.meshy.ai/features/ai-auto-rigging)
- Meshy offers 600+ motion presets, exports FBX/GLB/USDZ, and says its skeleton naming matches Mixamo so Mixamo clips apply directly — [Meshy auto-rigging tutorial](https://www.meshy.ai/tutorials/character-auto-rigging-workflow)
- One May 2026 indie test found Meshy's humanoid rigs clean and its animation library broader than Tripo's (single-tester opinion) — [StraySpark 2026 auto-rig comparison](https://www.strayspark.studio/blog/ai-auto-rigging-showdown-2026-tripo-meshy-cascadeur-mixamo)
- VAST (Tripo's maker) published UniRig, an automatic skeleton and skinning predictor (SIGGRAPH 2025, "One Model to Rig Them All"). The code and Rig-XL/VRoid datasets are released, and it needs a CUDA GPU with at least 8 GB of VRAM — [UniRig README](https://github.com/VAST-AI-Research/UniRig), [UniRig paper](https://arxiv.org/html/2504.12451), [Tripo blog](https://www.tripo3d.ai/blog/unrig-automated-3d-rigging)
- UniRig's licence is described as permissive only by an aggregator, which I could not confirm from the repo LICENSE file — [SourcePulse](https://www.sourcepulse.org/projects/2180219)

**Mixamo (Adobe)**
- Characters and animations are royalty-free for personal, commercial and non-profit projects, including films and games, with a free Adobe ID. The auto-rigger and animation library are humanoid-only — [Adobe Mixamo FAQ](https://helpx.adobe.com/au/creative-cloud/faq/mixamo-faq.html)
- You may not redistribute the raw character or animation files (for example, selling them as an asset pack). Credit is not required — [Adobe community Mixamo licensing FAQ](https://community.adobe.com/t5/mixamo-discussions/mixamo-faq-licensing-royalties-ownership-eula-and-tos/td-p/13234775)

**Uthana, Cartwheel, NVIDIA Kimodo (text-to-motion)**
- Uthana generates editable 3D motion from text or video and exports FBX, GLB or BVH. Text-to-Motion 3.0 is its current model — [Uthana](https://uthana.com/), [Uthana Text-to-Motion 3.0](https://uthana.com/product/text-to-motion)
- Scenario's docs say Text-to-Motion 3.0 drops the older manual knobs, which were diffusion **steps, CFG, foot IK and seed** — [Scenario: Uthana Motion essentials](https://help.scenario.com/articles/6720109441-uthana-motion-the-essentials)
- Cartwheel generates 3D animation from text (2024 launch). Scenario lists a Cartwheel model that makes 3–8 second rigged clips — [TechCrunch 2024](https://techcrunch.com/2024/06/05/cartwheel-generates-3d-animations-from-scratch-to-power-up-creators), [Scenario Cartwheel model](https://www.scenario.com/models/cartwheel-text-to-motion)
- **[confirmed]** NVIDIA Kimodo (March 2026) is a controllable kinematic motion diffusion model. Its inputs are text prompts, full-body keyframes (inbetweening), hand and foot end-effector constraints given as joint positions and rotations, and root paths given as 2D waypoints or dense paths. Its motion representation is designed to minimise "floating and foot skating". Physics is handled downstream (ProtoMotions, MuJoCo) — [Kimodo project page](https://research.nvidia.com/labs/sil/projects/kimodo), [Kimodo paper](https://arxiv.org/html/2603.15546v1)
- Kimodo's code is Apache-2.0. The Kimodo-SOMA-SEED checkpoint is trained on the open BONES-SEED dataset on the SOMA skeleton (not SMPL), is under the NVIDIA Open Model License, and its card says it is "ready for commercial use". The RP checkpoints use the proprietary Bones Rigplay data, and an older SMPL-X checkpoint is under a more restrictive NVIDIA R&D licence — [Kimodo-SOMA-SEED model card](https://huggingface.co/nvidia/Kimodo-SOMA-SEED-v1.1), [Kimodo-SOMA-SEED README](https://huggingface.co/nvidia/Kimodo-SOMA-SEED-v1/blob/main/README.md), [Kimodo-SMPLX card](https://huggingface.co/nvidia/Kimodo-SMPLX-RP-v1)

**NVIDIA Audio2Face-3D (and ACE)**
- On 24 Sep 2025 NVIDIA open-sourced Audio2Face. The release covers the SDK, a Maya plugin (v2.0), a UE5 plugin (v2.5), a training framework (v1.0), regression (v2.2) and diffusion (v3.0) lip-sync models, Audio2Emotion models, and sample training data — [NVIDIA developer blog](https://developer.nvidia.com/blog/nvidia-open-sources-audio2face-animation-model)
- **[confirmed]** Audio2Face-3D v3.0 uses a HuBERT audio encoder plus an emotion label feeding a diffusion model, with about 180M parameters. It takes 16 kHz audio and outputs "facial motion on skin, tongue, jaw, and eyeballs". It was trained on under 10,000 hours of captured human speech and 3D facial motion. The card says "ready for commercial/non-commercial use" under the NVIDIA Open Model License. It runs on TensorRT and lists Ampere among supported architectures; the tested GPUs are RTX 3080 and up, with no minimum VRAM given — [Audio2Face-3D v3.0 model card](https://huggingface.co/nvidia/Audio2Face-3D-v3.0)
- The SDK is MIT, the models use the NVIDIA Open Model License, and the training framework is Apache. Audio2Emotion is "Custom (use allowed with Audio2Face only)" and the training sample data is evaluation-only. The SDK can drive faces "through direct mesh deformations, joint transformations, or blend shape weights" and has a CPU fallback. Only Maya (FBX/keyframe export) and UE5 plugins exist; there is no Blender plugin — [NVIDIA Audio2Face-3D GitHub](https://github.com/NVIDIA/Audio2Face-3D)
- An NGC container listing says its components are for non-commercial use under a different NVIDIA software licence. That covers the NIM container, not the open model — [NGC Audio2Face-3D container](https://catalog.ngc.nvidia.com/orgs/nim/nvidia/containers/audio2face-3d/latest)

**Unreal MetaHuman Animator**
- In UE 5.6, MetaHuman Animator can generate facial animation, both lip sync and head movement, from audio alone as well as from video — [Creative Bloq](https://www.creativebloq.com/3d/metahuman-just-broke-free-from-unreal-engine-5-why-everyone-can-now-create-lifelike-characters)
- MetaHuman is free under the standard UE licence for revenue under $1M, and since June 2025 MetaHumans can be used in other engines and creative software — [MetaHuman licence](https://www.metahuman.com/license), [CG Channel June 2025](https://www.cgchannel.com/2025/06/you-can-now-sell-metahumans-or-use-them-in-unity-or-godot/)
- Developers say it is unclear whether Animator-derived animation may drive non-MetaHuman characters or be rendered outside Unreal. Another thread notes that the markerless mocap runtime models raise SMPL-X licence questions — [Epic forum: licensing unclear](https://forums.unrealengine.com/t/question-about-metahuman-animator-licensing/1369381), [Epic forum: SMPL-X question](https://forums.unrealengine.com/t/licensing-question-shipping-metahuman-animator-markerless-motion-capture-runtime-models-in-a-steam-game/2839692)

#### B. Character-driven video AI

**Viggle (JST-1, JST-2)**
- Viggle says JST-1 is a 3D-video foundation model with a "genuine understanding of physics". CEO Hang Chu contrasted it with pixel-based generators that "don't really understand structure and properties of physics" (company claim) — [TechCrunch, Aug 2024](https://techcrunch.com/2024/08/26/viggle-makes-controllable-ai-characters-for-memes-and-visualizing-ideas/)
- Viggle says it maps complex motion (spins, gymnastics, martial arts, fast dance) onto any character while keeping identity consistent — [Viggle glossary](https://viggle.ai/glossary/controllable-video-generation)
- JST-2 is billed as a "physics-native world foundation model". One review saw Gaussian-splat-like artefacts at joints and says object interactions in JST-2 still rely on rule-based physics (secondary source) — [BuildFastWithAI JST-2 review](https://www.buildfastwithai.com/blogs/jst-2-review)

**Hedra (Character-3, Omnia)**
- Character-3 turns one portrait plus an audio track into a talking avatar, with audio as the core driver of facial animation. It is described as omnimodal, reasoning over image, text and audio jointly rather than in a pipeline (vendor and secondary accounts; no paper) — [Hedra Character-3](https://www.hedra.com/video-models/hedra-character-3), [Learn Prompting explainer](https://learnprompting.org/blog/hedra-studio-character-3)
- In multi-character images, a "Select Speaker" control picks which face animates — [Hedra docs](https://hedra.com/docs/pages/studio/getting-started/character-3)
- Omnia (February 2026) adds camera and background control — [Hedra Omnia](https://mkt.hedra.com/video-models/hedra-omnia)

**ByteDance OmniHuman (research behind audio-driven avatars)**
- **[confirmed]** OmniHuman-1 is a DiT trained with mixed text, audio and pose conditions ("omni-conditions"). It can be driven by audio, by video, or by both — [OmniHuman-1 paper](https://arxiv.org/pdf/2502.01061)
- **[confirmed]** OmniHuman-1.5 adds an MLLM agent that supplies high-level semantic context over long horizons, on top of short-term audio-reactive signals. It uses a multimodal DiT with a "Pseudo Last Frame" design and joint attention over audio, text and video — [OmniHuman-1.5 abstract](https://arxiv.org/abs/2508.19209), [OmniHuman-1.5 HTML](https://arxiv.org/html/2508.19209v1)

**Runway Act-Two**
- Act-Two transfers head, face, body and hand motion from one performance video to a character image. A "gestures" toggle carries body and hand motion; with it off, only face and environment motion transfer — [Runway help: Act-Two](https://help.runwayml.com/hc/en-us/articles/42311337895827), [No Film School](https://nofilmschool.com/runway-act-two)
- Runway advises that hands be visible at the start of the driving clip, that the starting pose resemble the character image, and that performer and character face the same way and fill similar screen space — [Runway help: Act-Two](https://help.runwayml.com/hc/en-us/articles/42311337895827)

**Alibaba Wan-Animate (open counterpart of Act-Two and Viggle)**
- **[confirmed]** Body motion comes from skeleton signals and expressions from implicit facial features (not landmarks), injected into the DiT. A Relighting LoRA helps a replaced character match the scene's lighting and colour tone — [Wan-Animate paper](https://arxiv.org/html/2509.14055v1)
- It is a 14B open-weights model, described as Apache-2.0 by ComfyUI (secondary) — [Comfy.org character replacement](https://comfy.org/workflows/use-cases/ai-character-replacement/)

**Kling (O1 / 3.0 Omni, Elements)**
- **[confirmed]** The Kling-Omni technical report (the model behind Kling O1) describes one model that takes text, reference images and video context as a single multimodal representation, rather than a pipeline of separate models — [Kling-Omni report](https://arxiv.org/html/2512.16776v1)
- "Elements" are reference packages with multiple angles of a character or object, used to keep it consistent across shots — [Getimg Kling O1 guide](https://getimg.ai/blog/guide-kling-o1-everything-you-need-to-know-review), [Freepik Kling O1](https://www.freepik.com/kling-o1)
- Kling's own guide says O1 has been upgraded to VIDEO 3.0 Omni, which combines native audio with element consistency control and adds element voice control — [Kling 3.0 Omni user guide](https://kling.ai/quickstart/klingai-video-3-omni-model-user-guide)

**Luma (Ray3 Modify)**
- Ray3 Modify (18 Dec 2025) is video-to-video. It restyles existing footage using character reference images while preserving the actor's motion, timing, eye line and emotional delivery, and it adds start and end frame control — [Luma Ray3 Modify](https://lumalabs.ai/news/ray3-modify), [TechCrunch Dec 2025](https://techcrunch.com/2025/12/18/luma-releases-a-new-ai-model-that-lets-users-generate-a-video-from-a-start-and-end-frame)
- Luma reports that Modify Video beat Runway V2V in its own blind evaluation (vendor result) — [Luma Modify Video](https://lumalabs.ai/news/introducing-modify-video)

**ByteDance Seedance 2.0**
- **[confirmed]** The technical report (15 Apr 2026) describes unified, joint audio-video generation of 4–15 second clips at 480p/720p — [Seedance 2.0 report](https://arxiv.org/pdf/2604.14148)
- It accepts up to 3 video clips, 9 images and 3 audio clips as references for composition, motion, camera, effects and audio, can follow text storyboards, and outputs stereo audio. ByteDance's launch post is dated 12 Feb 2026 — [ByteDance Seed launch blog](https://seed.bytedance.com/en/blog/seedance-2-0-official-launch)

**OpenAI Sora 2**
- The system card describes a video-and-audio model with more accurate physics and synchronised audio. The launch post says it models failure as well as success (a missed shot rebounds off the backboard rather than teleporting into the hoop) and admits it "makes plenty of mistakes" — [Sora 2 system card](https://openai.com/index/sora-2-system-card/), [Sora 2 launch](https://openai.com/index/sora-2/)
- Some OpenAI pages reportedly carry a note that the Sora product has not been available since 26 April 2026. I could not verify this — [Sora 2 launch](https://openai.com/index/sora-2/)

**Google Veo 3 / 3.x**
- DeepMind presents Veo 3 as generating sound effects, ambient noise and dialogue together with the video — [DeepMind Veo](https://deepmind.google/models/veo)
- There is no official Veo 3 technical report. The open Ovi paper describes Veo 3 as a closed latent diffusion model that makes 8 s video with synced audio. Ovi itself uses twin matched DiTs, one for video and one for audio, fused by blockwise bidirectional cross-attention — [Ovi paper](https://arxiv.org/html/2510.01284v1)

#### C. 2D and cartoon-specific

- **Toon Boom Harmony "Ember"** is an optional add-on that offers AI masking, image expansion, upscaling and screenplay breakdown. Harmony 25.2 (25 Mar 2026) added AI Generative Fill. The named partners are Bria, Gemini and ElevenLabs. None of these features generate motion — [Toon Boom AI features](https://docs.toonboom.com/help/harmony-25/premium/ai/ai-features.html), [Harmony 25.2 release notes](https://docs.toonboom.com/help/harmony-25/premium/release-notes/harmony/harmony-25-2-release-notes.html), [Kidscreen 2026 panel](https://www.toonboom.com/toon-boom-leaders-explore-ais-role-in-animation-at-kidscreen-summit-2026)
- **ToonCrafter** (generative cartoon interpolation between keyframes, 512x320) is tagged Apache-2.0 on Hugging Face, but its GitHub page calls it "an open-source research exploration" rather than a commercial product — [ToonCrafter model card](https://huggingface.co/Doubiiu/ToonCrafter), [ToonCrafter GitHub](https://github.com/ToonCrafter/ToonCrafter)
- **Bilibili Index-AniSora** (open anime video generation) is tagged apache-2.0 on Hugging Face. The repo also holds V1-era and reward-model parts whose licence status is less clear — [Index-AniSora HF](https://huggingface.co/IndexTeam/Index-anisora/tree/main)

#### D. Sound (auto-Foley and auto-score)

- **[confirmed]** ElevenLabs' video-to-sound tool "combines AI vision with the ElevenLabs SFX API". It samples frames, a vision LLM (reported as GPT-4o) writes a sound prompt, and the text-to-SFX model renders it — [ElevenLabs blog](https://elevenlabs.io/blog/how-to-add-sound-effects-to-your-video-with-elevenlabs-video-to-sound-generator), [Tom's Guide](https://www.tomsguide.com/ai/i-tried-the-new-elevenlabs-video-to-sound-effects-demo-and-its-pretty-amazing)
- SFX v2 makes clips up to 30 s at 48 kHz with seamless looping. ElevenLabs docs now say an older default model is deprecated (removal 1 Mar 2027) and that SFX v3 is the newest — [The Decoder](https://the-decoder.com/?p=26933), [ElevenLabs sound effects docs](https://elevenlabs.io/docs/overview/capabilities/sound-effects)
- **Adobe Firefly Generate Sound Effects (beta):** you describe the sound and set its duration, and you can record your own voice imitating the sound to set its timing and intensity. You place the playhead at the start frame, and the timeline plays muted so you can perform against it. Adobe calls it commercially safe — [Adobe help: Generate sound effects](https://helpx.adobe.com/firefly/web/firefly-video-editor/generate-audio/generate-sound-effects.html), [Adobe help: voice as guide](https://helpx.adobe.com/firefly/web/work-with-audio-and-video/work-with-audio/voice-to-sound-effects.html), [Adobe blog, July 2025](https://blog.adobe.com/en/publish/2025/07/17/firefly-adds-new-video-capabilities-industry-leading-ai-models-generate-sound-effects-feature)
- **MMAudio (research):** the code is MIT, but the checkpoints are **CC-BY-NC 4.0**, and the authors do not guarantee commercial suitability. A synchronisation module aligns audio to frames using Synchformer features at 25 fps and CLIP at 8 fps. The large model needs about 6 GB of VRAM in 16-bit. It was trained on AudioSet, Freesound, VGGSound, AudioCaps and WavCaps — [MMAudio GitHub](https://github.com/hkchengrex/MMAudio)
- **HunyuanVideo-Foley:** under the Tencent Hunyuan Community License, whose territory terms exclude the EU, UK and South Korea. Some bundled parts (Synchformer) are MIT — [HunyuanVideo-Foley NOTICE](https://huggingface.co/tencent/HunyuanVideo-Foley/blob/main/NOTICE), [paper](https://arxiv.org/abs/2508.16930)
- **ThinkSound (Alibaba FunAudioLLM):** tagged apache-2.0 on Hugging Face. An MLLM writes chain-of-thought reasoning that guides an audio foundation model, trained with the AudioCoT dataset. No VRAM figure is given — [ThinkSound HF](https://huggingface.co/FunAudioLLM/ThinkSound), [ThinkSound paper](https://arxiv.org/abs/2506.21448)

#### E. Voice (adjacent to "flat voices")

- Chatterbox (MIT) exposes `exaggeration` (default 0.5) and `cfg_weight` (default 0.5). For dramatic speech it recommends lowering `cfg_weight` to about 0.3 and raising `exaggeration` to about 0.7 or more. Chatterbox-Turbo and Nano support tags such as `[laugh]`, `[chuckle]` and `[cough]`. All output carries a Perth watermark, and the repo is now marked retired, unmaintained and archived — [Chatterbox GitHub](https://github.com/resemble-ai/chatterbox)

### Inferences
Compact profile per tool. "Better than ours" compares with our pipeline: Blender toys plus beat list plus CC0 mocap, decal faces, local TTS, Wan 2.2 5B Shorts.

| Tool | Better than ours at | Likely technique ([C]=confirmed, [I]=inference) | Closest free reproduction |
|---|---|---|---|
| Flow Studio | Real human nuance (body, face, fingers) transferred to CG; matched camera; compositing passes | [I] Monocular 3D pose, hand and face estimation, temporal smoothing, retarget to rig, then video inpainting for clean plates and CG render passes for compositing. The export list mirrors a classic VFX breakdown done by ML stages | Act scenes out on a webcam, extract with MediaPipe (Apache), retarget to toy rig. The project already has a `video_to_motion` tool; check whether it captures hands and face |
| Cascadeur | Weight, ballistic jumps, balance | [C] Centre-of-mass parabola in flight, constant angular momentum, per-frame centre-of-mass and rotation correction | Write a centre-of-mass corrector in Blender Python (CPU). Cascadeur itself is excluded (free tier non-commercial) |
| DeepMotion | No foot sliding; ground contact on several levels | [C] Per-frame contact modes (lock, glide, ground). [I] Contact classifier plus IK pinning plus a physics-simulated character | Contact detection from foot height and speed, then IK pin with blend in and out |
| Move.ai s2 | Single-camera capture including fingers | [C] "AI and physics", Dex hand tracking. [I] Learned monocular pose plus physics refinement | MediaPipe Holistic: 21 points per hand, 478 face points, 52 blendshapes |
| Meshy / Tripo | Instant rigs for any mesh; big preset library | [C] Learned skeleton and skin-weight prediction (UniRig paper). [I] Library clips retargeted by Mixamo-style names | Our toys are procedural, so rigs are already exact. Copy the "library on a standard skeleton" idea |
| Mixamo | Real fingers in clips; huge library | [C] Humanoid auto-rig plus library | Free and royalty-free under Adobe terms (not an allowlist licence); humanoid-only |
| Uthana / Cartwheel | Motion from text, editable | [C, from exposed knobs] Diffusion (steps, CFG, seed) followed by a **foot IK** pass | Kimodo-SOMA-SEED (Apache code, NVIDIA OML weights) if it fits 4 GB; otherwise CC0 clips plus our planner |
| Kimodo (NVIDIA) | Text plus keyframes plus **hand and foot constraints** | [C] Kinematic motion diffusion with end-effector constraints; representation tuned against floating and foot skating | Same model, or copy the idea: treat hand and foot targets as hard constraints solved after any clip |
| Audio2Face-3D | Lip sync with tongue, jaw, eyes and emotion | [C] HuBERT plus emotion label plus diffusion, trained on under 10k hours of captured faces | Open SDK (MIT) and models (NVIDIA OML), or viseme plus prosody rules |
| MetaHuman Animator | Lip sync **and head movement** from audio alone | [C] Audio-to-face plus head motion. Internals not public | Excluded (unclear export rights, SMPL-X concerns). Copy the idea: drive head nods from audio prosody |
| Adobe Character Animator | (not researched; see Gaps) | — | — |
| Viggle JST | Fast motion transfer to any character with identity kept | [C, vendor] "3D-video foundation model". [I] An explicit 3D body proxy (the reported Gaussian-splat joint artefacts suggest splats) guiding video generation; JST-2 uses rule-based physics for objects | We already own the 3D proxy; a restyle pass is the analogue |
| Hedra Character-3 | Talking faces where expression, intonation and gesture agree | [C, vendor] Joint image, audio and text model with audio as the main driver. [I] Audio-conditioned video DiT like OmniHuman | Audio-driven face curves on our rig |
| OmniHuman 1/1.5 | Gestures that match the meaning of speech, not just the rhythm | [C] Omni-condition DiT; 1.5 adds MLLM planning | [I] An LLM reads the script and plans gesture and emotion beats (we already have an LLM director) |
| Runway Act-Two | Performance transfer incl. hands | [C] Driving video to character image; gestures toggle. [I] Implicit motion and face features from the driving video | Webcam acting to MediaPipe to curves |
| Wan-Animate | Open, commercially usable performance transfer | [C] Skeleton plus implicit face features plus relighting LoRA | Licence OK, but 14B is not 4 GB-feasible. Use Wan2.2-Fun-5B-Control instead |
| Kling O1 / 3.0 Omni | Consistency across shots from multi-angle refs; native audio; element voices | [C] Unified multimodal representation; Element reference packs | Our 3D characters are consistent by construction; for Shorts, keep reference turnarounds |
| Luma Ray3 Modify | Restyle while keeping timing and eye line | [C] Video-to-video with character refs and start/end frames | Blender render plus exact depth and line passes, into Wan2.2-Fun-5B-Control |
| Seedance 2.0 / Veo 3 / Sora 2 | Sound born with the picture; plausible physics, including failure | [C] Joint audio-video generation (Seedance report; Ovi's description of Veo). [I] Twin DiTs with cross-attention, as in Ovi | Event-driven Foley from our own beat list (exact timing, zero VRAM) |
| Toon Boom Ember | Masking, fill, upscale, script breakdown | [C] Partner APIs (Bria, Gemini, ElevenLabs) | Not a motion technique; nothing to copy for animation |
| ToonCrafter / AniSora | 2D in-betweening and anime motion | [C] Video diffusion fine-tuned for cartoons | Licence is grey (ToonCrafter) or OK (AniSora V2); VRAM unknown |
| ElevenLabs video-to-SFX | Sounds that match the visible action | [C] Frames to vision LLM to prompt to SFX model ("describe then generate") | We already know the events, so skip the vision step: map beat events to CC0 samples |
| Firefly SFX | Exact timing control via vocal imitation | [C] Voice as timing and intensity control | Contact-event timestamps from Blender serve the same purpose |

### Gaps
- No technical disclosures found for Flow Studio (Wonder) internals, Move.ai s2's architecture, Viggle JST, Hedra Character-3, Runway Act-Two, Kling's motion brush or lip-sync, Veo 3, or Sora 2 beyond system-card level. All technique lines for these remain inference.
- Not researched in this pass, for lack of tool-call budget: Rokoko Vision, Plask, Radical, Krikey AI, Adobe Character Animator (lip-sync technique), Hailuo/MiniMax, Pika, LTX Studio (and the LTX-2 open-weight licence), Higgsfield (camera presets), DomoAI (video-to-anime restyle), Animaker/Vyond, Runway Gen-4 References and Aleph internals, ElevenLabs SFX v3 details, Kokoro expressiveness.
- Flow Studio free-tier commercial terms not checked.
- The claim that Sora has been unavailable since 26 Apr 2026 is unverified.

## Q2. Cross-cutting patterns: which techniques recur

### Takeaway
Six patterns recur across the market:
1. A contact and constraint layer on top of kinematic motion (foot lock, hand and end-effector targets).
2. Physics correction of weight (centre-of-mass ballistics, momentum) or physics projection.
3. Learned motion priors from large mocap sets, with keyframe and end-effector constraints.
4. Performance signals (pose, implicit face features, audio) driving generation: keep the motion, regenerate the look.
5. Audio-driven faces and head motion using a speech encoder, with emotion or semantic planning on top.
6. Sound generated jointly with picture, or from a description of the picture, with timing taken from visual events.

Reference-conditioned consistency (multi-angle reference packs) is a seventh, but our 3D pipeline already has it by construction.

### Cited Findings
- **Contact layer:** DeepMotion ships explicit foot-lock and ground modes ([DeepMotion](https://deepmotion.com/article/foot-locking)). Uthana's older text-to-motion exposed a "foot IK" option next to diffusion steps and CFG ([Scenario/Uthana](https://help.scenario.com/articles/6720109441-uthana-motion-the-essentials)). Kimodo accepts hand and foot position and rotation constraints ([Kimodo](https://research.nvidia.com/labs/sil/projects/kimodo)). Runway tells users to keep hands visible because hands are tracked separately ([Runway help](https://help.runwayml.com/hc/en-us/articles/42311337895827)).
- **Physics correction:** Cascadeur corrects centre of mass and rotation per frame under ballistic and angular-momentum rules ([Cascadeur](https://cascadeur.com/help/category/200)). Move.ai cites "AI and physics" ([Move.ai](https://www.move.ai/gen-2)). PhysDiff (NVIDIA, ICCV 2023) projects denoised motion through a physics simulator with an imitation policy. It reports a large gain in physical plausibility (>78% across datasets) and finds the projection works better in late diffusion steps ([PhysDiff](https://arxiv.org/abs/2212.02500)). SimDiff notes that simulator projection is costly because it runs sequentially ([SimDiff](https://arxiv.org/html/2509.20927v1)). Kimodo leaves physics to downstream simulators ([Kimodo](https://research.nvidia.com/labs/sil/projects/kimodo)).
- **Learned motion priors:** Kimodo was trained on 288 h (SEED card) or 700 h (paper) of optical mocap ([Kimodo card](https://huggingface.co/nvidia/Kimodo-SOMA-SEED-v1.1), [Kimodo paper](https://arxiv.org/html/2603.15546v1)). Uthana and Cartwheel offer text-to-motion ([Uthana](https://uthana.com/product/text-to-motion), [Cartwheel](https://techcrunch.com/2024/06/05/cartwheel-generates-3d-animations-from-scratch-to-power-up-creators)).
- **Performance-driven generation / render-then-restyle:** Luma keeps the actor's motion, timing and eye line while changing the look ([Luma](https://lumalabs.ai/news/ray3-modify)). Wan-Animate drives generation from skeletons plus implicit face features and relights the inserted character ([Wan-Animate](https://arxiv.org/html/2509.14055v1)). Act-Two transfers a driving performance ([Runway](https://help.runwayml.com/hc/en-us/articles/42311337895827)). Flow Studio outputs CG character passes over clean plates ([Autodesk](https://www.autodesk.com/za/products/flow-studio/features)). Viggle claims a 3D-aware video model ([TechCrunch](https://techcrunch.com/2024/08/26/viggle-makes-controllable-ai-characters-for-memes-and-visualizing-ideas/)).
- **Audio-driven faces:** Audio2Face 3.0 uses HuBERT, an emotion label and diffusion to drive skin, tongue, jaw and eyes ([A2F card](https://huggingface.co/nvidia/Audio2Face-3D-v3.0)). MetaHuman Animator does lip sync plus head movement from audio ([Creative Bloq](https://www.creativebloq.com/3d/metahuman-just-broke-free-from-unreal-engine-5-why-everyone-can-now-create-lifelike-characters)). Hedra makes audio the core driver ([Hedra](https://www.hedra.com/video-models/hedra-character-3)). OmniHuman-1.5 adds MLLM-level semantic planning over audio-reactive motion ([OmniHuman-1.5](https://arxiv.org/html/2508.19209v1)).
- **Action-synced sound:** Seedance 2.0 generates audio and video jointly ([Seedance](https://arxiv.org/pdf/2604.14148)). Ovi uses twin DiTs with cross-modal attention ([Ovi](https://arxiv.org/html/2510.01284v1)). MMAudio aligns to frames with Synchformer features ([MMAudio](https://github.com/hkchengrex/MMAudio)). ElevenLabs uses vision to prompt to SFX ([ElevenLabs](https://elevenlabs.io/blog/how-to-add-sound-effects-to-your-video-with-elevenlabs-video-to-sound-generator)). Firefly uses vocal imitation to set timing ([Adobe](https://helpx.adobe.com/firefly/web/work-with-audio-and-video/work-with-audio/voice-to-sound-effects.html)).
- **Classic cartoon timing as signal processing:** the Cartoon Animation Filter (Wang, Drucker, Agrawala, Cohen, SIGGRAPH 2006) subtracts a smoothed, inverted, optionally time-shifted second derivative (a Laplacian-of-Gaussian kernel) from any motion signal. The kernel's negative lobes create **anticipation and follow-through**, and the filter also adds exaggeration and squash-and-stretch. It has essentially one user parameter (strength) and has been applied to mocap data — [Cartoon Animation Filter PDF](https://grail.cs.washington.edu/wp-content/uploads/2015/08/wang-2006-tca.pdf), [ACM DOI](https://www.doi.org/10.1145/1141911.1142010). A follow-up "Slow in and slow out" filter targets easing — [White, Loken, van de Panne](https://www.cs.ubc.ca/~van/papers/2006-siggraph-slowin.pdf)

### Inferences
- [I] The most consistent pattern is "kinematics first, then a cheap correction layer". Even research diffusion models (PhysDiff, Kimodo) and commercial products (Uthana's foot IK, DeepMotion's foot lock) end with a constraint or physics pass. This is exactly the step our scripted pipeline lacks, and it needs no ML.
- [I] For a 3D pipeline, the "render-then-restyle" pattern is cheaper than for live-action tools: we get **exact** depth, normals, line art, masks and pose from Blender, where they must estimate them. Generative restyling is where hands and identity melt, though, and the project already notes Wan "melt" the take check misses. Restyling suits sets and backgrounds better than characters.
- [I] Audio-driven faces split into two layers: (a) mouth from phonemes or audio features, and (b) brows, blinks, head nods and gaze from prosody and semantics. Layer (b) gives most of the "alive" look, and can be rule-based from pitch, energy and the script.
- [I] "Describe then generate" (ElevenLabs) is a workaround for not knowing what happens in the video. We do know, from the beat list and Blender contact frames, so deterministic event-to-sample Foley is both more accurate and free.

### Gaps
- No primary source confirms that any commercial video tool (Viggle, Act-Two, Hedra) uses an explicit 3D proxy or skeleton internally. That is inferred from product behaviour and the open analogues.
- I did not check whether the Cartoon Animation Filter is patented (Microsoft Research authorship). Check before relying on the exact published formulation, although generic spring or overshoot curves are an alternative.

## Q3. Closest free, commercial-safe reproduction per pattern (licences and 4 GB / CPU feasibility)

### Takeaway
Every pattern except joint audio-video generation has a free, allowlist-clean reproduction that runs on CPU or within 4 GB: Blender Python contact and physics passes, the Cartoon Animation Filter, MediaPipe (Apache) performance capture, and CC0 event Foley. Three useful models sit outside the allowlist and need an owner decision:
- NVIDIA Audio2Face-3D and Kimodo-SOMA-SEED: custom NVIDIA Open Model License, stated commercial-ready.
- Mixamo: Adobe terms, royalty-free.

Clear exclusions: Cascadeur Free (non-commercial), MMAudio weights (CC-BY-NC), HunyuanVideo-Foley (territory-restricted), MetaHuman Animator (unclear export rights, SMPL-X questions), and Kimodo's SMPL-X and RP checkpoints.

### Cited Findings
Licence and feasibility facts for each candidate:
- **MediaPipe Face Landmarker + Blendshape V2:** Apache 2.0 per the model card. It is an MLP-Mixer that maps 146 of the 478 FaceMesh landmarks to **52 blendshape coefficients** — [Blendshape V2 model card](https://storage.googleapis.com/mediapipe-assets/Model%20Card%20Blendshape%20V2.pdf), [Face Landmarker guide](https://developers.google.com/edge/mediapipe/solutions/vision/face_landmarker). Holistic combines pose, 21 hand keypoints per hand and face, with optional blendshapes — [Holistic guide](https://developers.google.com/edge/mediapipe/solutions/vision/holistic_landmarker)
- **NVIDIA Audio2Face-3D:** SDK MIT; models under NVIDIA Open Model License with "ready for commercial/non-commercial use"; Audio2Emotion usable only with A2F; TensorRT runtime; Ampere supported; CPU fallback in the SDK; no Blender plugin — [A2F card](https://huggingface.co/nvidia/Audio2Face-3D-v3.0), [A2F GitHub](https://github.com/NVIDIA/Audio2Face-3D)
- **Kimodo-SOMA-SEED:** code Apache-2.0, weights NVIDIA Open Model License, stated commercial-ready, SOMA skeleton (not SMPL). No VRAM figure given — [Kimodo card](https://huggingface.co/nvidia/Kimodo-SOMA-SEED-v1.1), [Kimodo page](https://research.nvidia.com/labs/sil/projects/kimodo)
- **Wan2.2-Fun-5B-Control** (depth, canny, pose control on the TI2V-5B base): listed Apache 2.0 on its workflow page, and the Wan2.2-Fun-Control family is documented as Apache 2.0 and commercially usable. It is reported to run on 5–6 GB with Q4_K_M GGUF (quality said to be close to FP8) and on 8 GB with ComfyUI native offloading — [Civitai 5B Fun Control](https://civitai.com/models/1912627), [ComfyUI docs (JA)](https://docs.comfy.org/ja/tutorials/video/wan/wan2-2-fun-control), [aistudynow low-VRAM guide](https://aistudynow.com/wan-2-2-fun-control-in-comfyui-on-low-vram/), [ComfyUI Fun Control docs](https://docs.comfy.org/tutorials/video/wan/wan2-2-fun-control)
- No 5B VACE variant was found; Wan2.2-VACE-Fun is built on A14B — [HF VACE Fun A14B](https://huggingface.co/qqceqqq/wan2.2-vace-fun-a14b)
- **Wan-Animate** is 14B, Apache 2.0 per secondary sources — [Comfy.org](https://comfy.org/workflows/use-cases/ai-character-replacement/)
- **Mixamo:** royalty-free commercial use, no raw-file redistribution, humanoid only — [Adobe FAQ](https://helpx.adobe.com/au/creative-cloud/faq/mixamo-faq.html)
- **Sound:** MMAudio weights are CC-BY-NC 4.0, so excluded ([MMAudio](https://github.com/hkchengrex/MMAudio)). HunyuanVideo-Foley excludes the EU, UK and KR, so excluded ([NOTICE](https://huggingface.co/tencent/HunyuanVideo-Foley/blob/main/NOTICE)). ThinkSound is tagged Apache-2.0 with no VRAM figure ([ThinkSound HF](https://huggingface.co/FunAudioLLM/ThinkSound)).
- **Cascadeur Free** is non-commercial ([agreement](https://cascadeur.com/agreement)). **UniRig** needs at least 8 GB and its licence is unconfirmed ([UniRig](https://github.com/VAST-AI-Research/UniRig)).
- **ToonCrafter** is tagged Apache-2.0 but framed as research ([HF](https://huggingface.co/Doubiiu/ToonCrafter), [GitHub](https://github.com/ToonCrafter/ToonCrafter)). **Index-AniSora** is tagged apache-2.0 ([HF](https://huggingface.co/IndexTeam/Index-anisora/tree/main)).
- **Chatterbox** is MIT; for dramatic delivery use exaggeration ≥0.7 and cfg_weight ≈0.3; Turbo has `[laugh]`/`[chuckle]` tags; the repo is archived — [Chatterbox](https://github.com/resemble-ai/chatterbox)

### Inferences
Recipe per pattern (all [inference]: engineering proposals built from the evidence above):

| Pattern / our weakness | Free reproduction | Licence verdict | 4 GB / CPU | Effort |
|---|---|---|---|---|
| **Contact layer** (props pasted to hands, interpenetration, foot slide) | Blender Python post-pass. (1) Classify contact windows from the beat list (grab, hold, release, sit, push) and from geometry (foot height < ε and speed < v). (2) Pin IK targets during windows with 2–3 frame blends, as in DeepMotion's lock and glide. (3) Props: IK the hand to a "handle" empty on the prop before the grab; at the grab frame key a Child Of constraint (prop to hand grip bone) from influence 0 to 1 with inverse set; at release, bake the world transform and hand the prop to Blender rigid body for drops and bounces. (4) Per-frame depenetration with `mathutils.bvhtree` overlap tests between body and prop meshes, pushing IK targets or root along the separation direction; fail QC above a threshold. Builds on the project's existing contact layer (hands reach, arms clear bodies) | Our own code, so clean | CPU, seconds per shot | 3–5 days |
| **Non-human mitten hands** | A 4-finger cartoon hand (thumb plus 3) with per-finger curl drivers, and a grip-pose library per prop class (cylinder wrap, pinch, flat palm, point, wave) blended in at contact windows. Optionally record real hand poses with MediaPipe hand landmarks (21 points, Apache) and convert them to curl angles | Apache / own code | CPU | 2–3 days (rig change for each toy) |
| **Physics plausibility** (floaty jumps, weightless landings) | Cascadeur rules re-implemented. Compute the toy's centre of mass from per-part mass; for airborne frames, fit a parabola with g = 9.81 m/s² and correct root translation; keep the spin rate constant mid-air; add landing compression (squash) frames. PhysDiff-style simulator projection is not needed at our scale | Own code | CPU | 2 days |
| **Stiff motion, no anticipation or overshoot** | Cartoon Animation Filter on F-curves: x*(t) = x(t) − k·(x ∗ LoG_σ)(t), with σ around 2–4 frames at 24 fps (to tune), strength k per beat type (bigger for jump, surprise, throw), applied to root, spine, head and IK-target curves. Add a damped-spring follow-through pass on ears, antennae, tails and props. **Run the filter before the contact pass**, because it re-introduces foot sliding and penetration | Algorithm from paper (patent unchecked); own code | CPU, milliseconds | 1–2 days |
| **Learned motion prior** | Keep CC0 clips plus the planner. Optionally test Kimodo-SOMA-SEED for text plus hand and foot constraints, retargeted from SOMA to the toy rig. Mixamo humanoid clips have real finger animation | Kimodo: custom NVIDIA OML (owner decision). Mixamo: Adobe terms (owner decision) | Kimodo VRAM unknown, must test; Mixamo n/a | 1–2 days to trial |
| **Decal faces → audio-driven faces** | Replace decal swaps with shape keys or bones (jaw, lip corners, brows, lids) so curves are continuous. Mouth: visemes from forced alignment (the project already has `align_words`/`lipsync` tools). Upper face: rules from audio prosody (brow raise on pitch peaks, blink on phrase boundaries, head nod on stressed syllables, gaze shifts at sentence ends) plus LLM-planned emotion beats from the script (the OmniHuman-1.5 idea). Upgrade: Audio2Face-3D blendshape output, mapped onto our shape keys. Alternative: act lines on a webcam and capture 52 MediaPipe blendshapes | Rules: own code. MediaPipe: Apache. A2F: MIT SDK plus custom NVIDIA OML models | Rules and MediaPipe: CPU. A2F: 180M params, Ampere supported; the 3050 4 GB is not in the tested list, so test it; CPU fallback exists | Rules 3–4 days; A2F trial 2 days plus mapping |
| **Flat sets** | Render-then-restyle of **sets only**. (a) Static plates: render Blender depth and Freestyle line passes, generate a painted plate with Z-Image or FLUX.2 klein, and camera-project it back onto set geometry (stable, no flicker). (b) Moving shots: Wan2.2-Fun-5B-Control Q4 GGUF with **exact** Blender depth or line passes as the control video, low strength, characters masked out and composited back from EEVEE. The project already exposes `forge-comfy` texture, background and restyle_frames tools and `forge-plates` depth tools, which fit (a) | Apache 2.0 (Fun Control, Wan) | (a) fine. (b) reported at 5–6 GB, so 4 GB is tight and needs aggressive offload and short clips | (a) 2 days; (b) 3+ days, risky |
| **Flat voices** | Chatterbox at exaggeration about 0.7 and cfg_weight about 0.3 for excited lines; Turbo paralinguistic tags (`[laugh]`, `[chuckle]`) for kids' reactions; a per-line emotion tag from the episode doc chooses settings. Note the repo is archived, so pin the version | MIT | Already running | 1 day |
| **No action-synced sound** | Event-driven Foley. Every contact event from the contact pass (footstep, grab, drop, bounce, squeak, whoosh on fast limb motion via angular speed) becomes a sound class, then a CC0 sample with ±pitch and gain jitter placed at the exact frame. Add an ambience loop per set and a music duck under dialogue. Optional later: ThinkSound for ambience beds once its VRAM is known | CC0 samples (each pack must be checked); own code | CPU | 1–2 days |
| **Joint audio-video generation** (Veo, Sora, Seedance) | Not reproducible free on 4 GB. Ovi-style twin DiTs are research-scale. Event Foley gets most of the perceived benefit for cartoons | — | No | — |

Reading the licence verdicts:
- Allowlist-clean: MediaPipe (Apache), Wan2.2-Fun-5B-Control (Apache, from secondary sources plus family docs), Chatterbox (MIT), A2F SDK code (MIT), Kimodo code (Apache), own Blender code.
- Owner decision (custom but commercial-permitted): A2F models and Kimodo-SOMA-SEED weights (NVIDIA Open Model License), Mixamo (Adobe terms).
- Exclude: Cascadeur Free, MMAudio weights, HunyuanVideo-Foley, MetaHuman Animator output, Kimodo SMPL-X and RP checkpoints, UniRig (until its LICENSE is confirmed), ToonCrafter (research framing, unless legal review says Apache governs).

### Gaps
- No primary-source VRAM figures for Kimodo, ThinkSound, AniSora or Audio2Face-3D on an RTX 3050 4 GB laptop. These need local tests.
- The licence of the BONES-SEED dataset itself was not retrieved (only "publicly available").
- The MediaPipe GitHub repo LICENSE file was not fetched. The Apache 2.0 claim rests on the Blendshape V2 model card and HF mirrors.
- The Wan2.2-Fun-5B-Control licence rests on a Civitai workflow page and ComfyUI family docs, not the model's own HF card. Verify against the alibaba-pai model card before shipping.
- The full text of the NVIDIA Open Model License was not reviewed. Its conditions (attribution, guardrail and termination clauses) need a read before commercial use.
- CC0 status of specific sound packs (for example Kenney, Freesound CC0 filter) was not re-verified in this pass.

## Q4. Which 2–3 techniques give the biggest visible jump in two weeks, for free?

### Takeaway
1. A **contact and physics post-pass** in Blender: foot lock, hand IK reach, Child Of attach with rigid-body release, BVH depenetration, centre-of-mass ballistics, plus 4-finger grip poses.
2. The **Cartoon Animation Filter** plus spring follow-through on all motion curves.
3. **Event-driven CC0 Foley** fed by the contact events from technique 1.

All three are CPU-only, allowlist-clean (own code plus CC0), touch every shot, and directly hit five of the eight listed weaknesses: props pasted, interpenetration, stiff motion, no synced sound, and partly the hands. Runner-up: an audio-prosody face layer replacing decals. Avoid this fortnight: generative restyling of characters, because of the melt risk at 4 GB.

### Cited Findings
- The market leaders in 3D treat contact as its own product feature: DeepMotion's four foot-lock modes ([DeepMotion](https://deepmotion.com/article/foot-locking)), Kimodo's hand and foot constraints ([Kimodo](https://research.nvidia.com/labs/sil/projects/kimodo)), Uthana's foot IK ([Scenario/Uthana](https://help.scenario.com/articles/6720109441-uthana-motion-the-essentials)).
- Cascadeur's weight comes from simple, documented rules (centre-of-mass parabola, constant angular momentum, per-frame correction) that are reproducible in code — [Cascadeur](https://cascadeur.com/help/tools/physics_tools/autophysics)
- Anticipation and follow-through can be added to existing motion with a single-parameter filter, already shown on mocap — [Cartoon Animation Filter](https://grail.cs.washington.edu/wp-content/uploads/2015/08/wang-2006-tca.pdf)
- Commercial sound tools put their effort into timing (Firefly's voice-timed SFX, ElevenLabs' vision prompting, joint generation in Seedance and Veo), which shows that sync is the valued property — [Adobe](https://helpx.adobe.com/firefly/web/work-with-audio-and-video/work-with-audio/voice-to-sound-effects.html), [ElevenLabs](https://elevenlabs.io/blog/how-to-add-sound-effects-to-your-video-with-elevenlabs-video-to-sound-generator), [Seedance 2.0](https://arxiv.org/pdf/2604.14148)
- The open generative Foley models with the best sync (MMAudio, HunyuanVideo-Foley) are not commercial-safe — [MMAudio](https://github.com/hkchengrex/MMAudio), [HunyuanVideo-Foley NOTICE](https://huggingface.co/tencent/HunyuanVideo-Foley/blob/main/NOTICE)
- Low-VRAM Fun Control is reported at 5–6 GB, above our 4 GB — [aistudynow](https://aistudynow.com/wan-2-2-fun-control-in-comfyui-on-low-vram/)

### Inferences
[I] Proposed two-week order. Each step feeds the next, and the effort figures are estimates:
1. **Days 1–5, contact and physics pass** (`contact_pass.py`, run after motion assembly):
   - classify contact windows from beats and geometry;
   - foot-lock IK pins;
   - hand reach to prop handle empties;
   - Child Of attach with keyed influence, then bake and hand to rigid body on release or drop;
   - BVH depenetration loop;
   - centre-of-mass parabola fix on airborne frames;
   - 4-finger grip-pose library blended at contact.
   It emits a contact-event list (frame, type, body part, prop, impact speed) and a QC report (max penetration depth, foot slide in cm).
2. **Days 6–7, cartoon timing pass**: the Cartoon Animation Filter on root, spine, head and IK-target curves, with strength per beat type, plus a damped-spring pass on appendages and carried props. Re-run the contact pass afterwards (the order is filter, then contact), so the filter's overshoot cannot break contacts.
3. **Days 8–9, event Foley**: map contact events to CC0 sample classes, with impact speed setting gain and sample choice; whooshes from limb angular speed peaks; ambience bed per set; mix through the existing `forge-audio` mix and master tools.
4. **Days 10–14, runner-up, choose one**:
   - (a) **Face layer**: shape-key mouth, brows and lids on one hero toy, with visemes from the existing alignment plus prosody rules (pitch peaks raise brows, phrase ends blink and shift gaze, stressed syllables nod the head). A2F-3D is an optional upgrade once its licence is approved and a 4 GB test passes.
   - (b) **Set plates**: projection-painted set textures from depth-guided Z-Image or FLUX.2 klein stills.
   - Plus a half-day voice tweak: Chatterbox exaggeration and cfg_weight per emotion tag, and `[laugh]` tags.

Why not the alternatives:
- Character restyling with Wan Fun Control or Wan-Animate is VRAM-marginal or infeasible and risks melted hands and identity drift.
- Kimodo and Audio2Face need licence sign-off and hardware tests first.
- Generative Foley lacks a commercial-safe, 4 GB-proven model.

Expected visible change:
- props visibly gripped and released, landing with weight;
- no feet skating or limbs inside bodies;
- every action wound up before it happens and settling after;
- every contact heard on the exact frame.

These are the properties viewers read as "professional" in TV cartoons.

### Gaps
- No measured evidence (A/B viewer tests) for which of these improvements viewers notice most. The ranking is engineering judgment.
- I did not test whether the Cartoon Animation Filter's default parameters suit toy-proportion characters at 24 fps; σ and k need tuning on our shots.
- Whether the existing `video_to_motion` and `lipsync` tools already implement parts of this (MediaPipe hands and face, visemes) was not checked against the code in this research pass.
