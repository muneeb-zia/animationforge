# Free, commercial-safe TTS and voice tools for expressive cartoon voices on a 4 GB GPU (research notes, 2026-11-24)

Scope: open TTS and voice-conversion options for two young children, a puppy, adults and a warm narrator. Targets: an RTX 3050 4 GB or CPU on Windows 11. Licences for code and weights were checked. Current engine: Chatterbox (MIT), about 3.8 GB VRAM and 25-30 s per line, with Kokoro (Apache) as backup.

Licence key used below: **SAFE** = MIT/Apache/BSD/CC-BY for both code and weights, with nothing else attached. **FLAG** = commercial use is probably allowed, but an extra clause or a conflicting signal needs a human decision. **EXCLUDE** = non-commercial, a research-only licence, or a custom licence with revenue or user gates that we would have to watch.

## Key question 1: Current (2025-2026) open TTS models, exact licences, VRAM/CPU fit, emotion and non-verbal control, cloning, child-voice suitability

### Takeaway
Three things changed in 2026. Chatterbox was retired in August 2026: it is still MIT, but only as an archive. Chatterbox-Turbo (350M, about 2.3 GB) and Nano (110M, CPU) add native `[laugh]`/`[chuckle]`/`[cough]` tags. And small permissive models now do voice design from a text description plus non-verbal tags: Ming-3.0-tts-0.5B (MIT) and Qwen3-TTS (Apache). The most expressive models with rich tags either don't fit in 4 GB or carry licence flags: Dia (4.4 GB, "research and educational" wording), Orpheus (Llama base), Maya1 (3.3B), Step-Audio-EditX (12 GB) and IndexTTS2 (bilibili licence).

### Cited Findings

**Chatterbox family (Resemble AI): SAFE (MIT), but retired**
- Status: "As of August 2026, Chatterbox is retired research and is no longer maintained." The code stays public as an archive under MIT, with no support or updates. Resemble now focuses on deepfake detection. — [GitHub resemble-ai/chatterbox](https://github.com/resemble-ai/chatterbox)
- Variants: original (500M, English, CFG and exaggeration tuning), Multilingual V3 (500M, 23+ languages, better speaker similarity and fewer hallucinations than V2), a Single Language Pack (six 500M fine-tunes), Turbo (350M, English, speech-token-to-mel decoder distilled from 10 steps to 1), and Nano (110M, English, same architecture as Turbo, built for CPU). — [GitHub resemble-ai/chatterbox](https://github.com/resemble-ai/chatterbox)
- Turbo model card: "License: mit"; paralinguistic tags `[cough]`, `[laugh]`, `[chuckle]` "and more" (no full list); reference clip about 10 s in the example; English only; collection updated Dec 15, 2025. — [HF ResembleAI/chatterbox-turbo](https://huggingface.co/ResembleAI/chatterbox-turbo)
- Turbo VRAM: NVIDIA's ACE model card gives about 2.3 GB for Turbo TTS alone. Independent users report about 4.5-5 GB, and one RTX 3060 test reports 1.8x faster than real time. These are secondary figures and they conflict. — [NVIDIA NVIGI Chatterbox model card](https://docs.nvidia.com/ace-for-games/chatterbox-tts/nvigi-chatterbox-model-card.html), as summarised in search results; other figures from [codersera](https://codersera.com/blog/chatterbox-turbo-run-and-install-locally-free-elevenlabs-alternative-2026) and [growwstacks](https://growwstacks.com/blog/local-ai-voice-model-beats-paid-tts-chatterbox-turbo/). The codersera article is internally inconsistent, so treat it as unreliable.
- Nano: MIT, 110M, "3x faster than realtime on 8 cores", `device="cpu"` supported, the same tags as Turbo, cloning from a reference clip. — [HF ResembleAI/chatterbox-nano](https://huggingface.co/ResembleAI/chatterbox-nano)
- Delivery guidance for the original model: defaults are exaggeration 0.5 and cfg_weight 0.5. For expressive speech try cfg_weight about 0.3 and exaggeration about 0.7 or higher. Higher exaggeration speeds speech up, which a lower cfg_weight offsets. Set cfg_weight to 0 when the reference language differs from the target. — [GitHub resemble-ai/chatterbox](https://github.com/resemble-ai/chatterbox)
- Every output carries Resemble's imperceptible PerTh watermark, which survives MP3 compression and editing. The repo ships voice conversion (`example_vc.py`, `gradio_vc_app.py`) and was tested on Python 3.11. — [GitHub resemble-ai/chatterbox](https://github.com/resemble-ai/chatterbox)
- Turbo's card does not document exaggeration or cfg controls; only the original model's section gives them. — [HF ResembleAI/chatterbox-turbo](https://huggingface.co/ResembleAI/chatterbox-turbo)

**Kokoro-82M (hexgrad): SAFE (Apache-2.0)**
- "This is an Apache-licensed model"; v1.0 (2025-01-27) has 54 voices in 8 languages. It was trained "exclusively on permissive/non-copyrighted audio data" plus synthetic audio from closed providers, with two CC-BY sources (Koniwa CC BY 3.0, SIWIS CC BY 4.0). The card mentions no emotion control and no child voices. — [HF hexgrad/Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M)
- No cloning; preset voices only. — [Yaps blog, 2026-10-10](https://www.yaps.ai/blog/best-local-tts-models)

**Dia (1.6B) / Dia2 (1B, 2B), Nari Labs: FLAG**
- Dia code is under Apache 2.0, and the GitHub README states no separate weights licence. Its tags: (laughs), (clears throat), (sighs), (gasps), (coughs), (singing), (sings), (mumbles), (beep), (groans), (sniffs), (claps), (screams), (inhales), (exhales), (applause), (burps), (humming), (sneezes), (chuckle), (whistles). The README warns that tags "might result in unexpected output" and that overuse "may cause weird artifacts". — [GitHub nari-labs/dia](https://github.com/nari-labs/dia)
- Dia VRAM is about 4.4 GB in bf16/fp16 and about 7.9 GB in fp32 (RTX 4090), at 2.1x real time compiled. It has been "tested on only GPUs" and CPU support is "to be added". Cloning needs a 5-10 s clip plus its transcript. Inputs under about 5 s of audio sound unnatural, and over about 20 s make speech unnaturally fast. English only. "Intended for research and educational use." — [GitHub nari-labs/dia](https://github.com/nari-labs/dia)
- Dia2: code "Licensed under Apache 2.0"; 1B and 2B; needs CUDA 12.8+; [S1]/[S2] speakers; prefix-audio conditioning with Whisper transcription; English; 2 min cap. It is "intended for research and educational use" and prohibits audio resembling real people without permission. — [GitHub nari-labs/dia2](https://github.com/nari-labs/dia2)
- A licence-check article says Dia2's weights are tagged Apache 2.0 but its "model card limits use to research and educational purposes". — [Cekura, 2026-11-20](https://www.cekura.ai/blogs/open-source-tts)

**Orpheus TTS 3B (Canopy Labs): FLAG (Llama base)**
- The HF card says "License: apache-2.0", but the base model is meta-llama/Llama-3.2-3B-Instruct and the repo is gated. — [HF canopylabs/orpheus-3b-0.1-ft](https://huggingface.co/canopylabs/orpheus-3b-0.1-ft)
- Tags: `<laugh>`, `<chuckle>`, `<sigh>`, `<cough>`, `<sniffle>`, `<groan>`, `<yawn>`, `<gasp>`. Voices: tara, leah, jess, leo, dan, mia, zac, zoe (adults; no children). The 1B/400M/150M sizes are still unticked roadmap items. A llama.cpp path needs no GPU, and the standard path is vLLM (pinned 0.7.3). Fine-tuning gives decent results from about 50 examples and the best from about 300 per speaker. — [GitHub canopyai/Orpheus-TTS](https://github.com/canopyai/Orpheus-TTS)
- 6-8 GB VRAM recommended (secondary source). — [LocalClaw guide](https://localclaw.io/blog/local-tts-guide-2026)
- "Card lists Llama-3.2-3B-Instruct as the base model, so Llama terms may also apply." — [Cekura](https://www.cekura.ai/blogs/open-source-tts); also [Yaps](https://www.yaps.ai/blog/best-local-tts-models)

**Sesame CSM-1B: FLAG (Llama backbone, gated)**
- "License: apache-2.0"; Llama backbone plus an audio decoder that emits Mimi codes. Gated. Not trained on any one voice; no cloning feature or emotion control is described. It prohibits mimicking real people without "explicit consent". — [HF sesame/csm-1b](https://huggingface.co/sesame/csm-1b)

**Kyutai TTS 1.6B and Pocket TTS 100M: SAFE (CC-BY 4.0 weights), with clauses**
- TTS 1.6B: "Model weights are licensed under CC-BY 4.0". About 1.8B parameters in total. English and French. Cloning is restricted to "pre-computed voice embeddings" from Kyutai's tts-voices repo. No watermark. — [HF kyutai/tts-1.6b-en_fr](https://huggingface.co/kyutai/tts-1.6b-en_fr)
- Pocket TTS: cc-by-4.0, 100M parameters, about 6x real time on an M4 CPU using 2 cores, clones from a WAV. It prohibits "voice impersonation or cloning without explicit and lawful consent". — [HF kyutai/pocket-tts](https://huggingface.co/kyutai/pocket-tts)
- Pocket TTS code is MIT. Some bundled voices (Expresso, EARS) are non-commercial only, and the model has no emotion tags. — [Cekura](https://www.cekura.ai/blogs/open-source-tts)

**Higgs Audio v2 / v3 (Boson AI): EXCLUDE**
- v2 is licensed under the "BOSON HIGGS AUDIO 2 COMMUNITY LICENSE AGREEMENT", "derived from Meta Llama 3", with the Meta licence "incorporated herein by reference". An expanded licence is required above "100,000 annual active users". The "Built with Higgs Materials licensed from Boson AI USA, Inc." attribution is mandatory. Outputs may not be used to improve other LLMs. — [HF higgs-audio-v2 LICENSE](https://huggingface.co/bosonai/higgs-audio-v2-generation-3B-base/blob/main/LICENSE)
- v2 is 6B in total (3.6B LLM plus 2.2B audio FFN), so far beyond 4 GB. The GitHub repo's code LICENSE is Apache-2.0, but the weights carry the community licence above. — [HF model card](https://huggingface.co/bosonai/higgs-audio-v2-generation-3B-base); [GitHub LICENSE](https://github.com/boson-ai/higgs-audio/blob/main/LICENSE)
- v3 (4B, 2026) is under the "Boson Higgs TTS 3 Research and Non-Commercial License" with a Creator Use Grant. That grant allows free use, including monetised podcasts and videos, if credited as "This audio was created with Boson AI's Higgs Audio". "Embedding it in an application" and production use need a commercial licence. It offers 21 emotion tags and sound effects (laughter, cough, cry, sigh). — [HF bosonai/higgs-audio-v3-tts-4b](https://huggingface.co/bosonai/higgs-audio-v3-tts-4b)

**VibeVoice (Microsoft): EXCLUDE (research only)**
- Microsoft "removed the VibeVoice-TTS code" on Sept 5, 2025, after misuse. VibeVoice-Realtime-0.5B was open-sourced on Dec 3, 2025. The repo is MIT, but "We do not recommend using VibeVoice in commercial or real-world applications" and it "is intended for research and development purposes only". — [GitHub microsoft/VibeVoice](https://github.com/microsoft/VibeVoice)

**IndexTTS2 / IndexTTS-2.5 (bilibili): FLAG, treat as EXCLUDE under our constraint**
- Licence: "bilibili Model Use License Agreement". A separate licence is needed above "100 million monthly active users" or "RMB 1 billion" of annual revenue (§2.2). The model may not be used "to improve any AI model" (§3.4c). It is governed by PRC law with Shanghai arbitration (§6), and the Chinese text prevails (§9). — [GitHub index-tts LICENSE](https://github.com/index-tts/index-tts/blob/main/LICENSE)
- The README also says "For commercial usage and cooperation, please contact indexspeech@bilibili.com". IndexTTS-2.5 was released 2026-08-10. Emotion control is the richest seen: an emotion reference clip with `emo_alpha`, an 8-value vector (happy, angry, sad, afraid, disgusted, melancholic, surprised, calm) and emotion from text. RTF is 0.21 in bf16 for 2.5 and 0.33 in fp16 for 2 (RTX 4090). DeepSpeed is hard on Windows and can be skipped. — [GitHub index-tts](https://github.com/index-tts/index-tts)
- Conflict: Yaps reads the terms as "commercial use requires contacting bilibili" and gives 2.5 as 0.8B — [Yaps](https://www.yaps.ai/blog/best-local-tts-models). The LICENSE text itself only requires contact above the thresholds. The README line and the licence disagree in spirit.

**Qwen3-TTS (Alibaba Qwen): SAFE (Apache-2.0)**
- Released 2026-01-22. Models: 1.7B VoiceDesign, 1.7B and 0.6B CustomVoice, 1.7B and 0.6B Base, plus a 12 Hz tokenizer. VoiceDesign takes a natural-language `instruct`. The README's examples include "a childlike, high-pitched voice with a playful, clingy delivery" and a 17-year-old male tenor. Instructions also set emotion ("very angry tone", "Very happy"). 3-second cloning with `ref_text`. FlashAttention is recommended. The README mentions no non-verbal sounds. — [GitHub QwenLM/Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS)
- The technical report releases the tokenizers and models under Apache 2.0, and the HF cards carry the apache-2.0 tag. VRAM figures come only from third-party guides (4-6 GB for 0.6B, 6-8 GB for 1.7B) and conflict with each other. — [arXiv 2601.15621](https://arxiv.org/html/2601.15621); [HF card](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice/blob/main/README.md)

**Ming-3.0-tts-0.5B (inclusionAI / Ant Group): SAFE (MIT), new**
- "Released under the MIT license". 0.5B on a Qwen2.5-0.5B backbone, with metadata showing 1B parameters. Explicit emotion, speed, pitch and volume control; a `VOICE_DESIGN` task from a natural-language description; 14 inline non-verbal tags (breath, cough, sigh, laughter, hesitation, surprise, question and confirmation sounds); zero-shot cloning from a reference WAV and its transcript. Seven languages. Tested only on H800/H20 GPUs. `flash-attn` is optional and falls back to SDPA. The card itself lists weaker speaker similarity, multi-event paralinguistic stability and pitch accuracy as limitations. — [HF inclusionAI/Ming-3.0-tts-0.5B](https://huggingface.co/inclusionAI/Ming-3.0-tts-0.5B)
- "Ming-3.0-tts" ranks 4th among open-weight models on the Artificial Analysis arena (Elo 1179, Oct 2026). The listing doesn't say which variant was rated. — [Artificial Analysis open-weights leaderboard](https://artificialanalysis.ai/text-to-speech/leaderboard/open-weights)

**Maya1 (Maya Research): SAFE (Apache-2.0) but too big unquantised**
- "License: apache-2.0". 3.3B parameters in a Llama-style `LlamaForCausalLM`; the card names no base checkpoint. 16 GB+ VRAM recommended. Voices are designed from a natural-language description, with no reference needed. 20 tags: angry, appalled, chuckle, cry, curious, disappointed, excited, exhale, gasp, giggle, gulp, laugh, laugh_harder, mischievous, sarcastic, scream, sigh, sing, snort, whisper. 12 quantised derivatives are listed. Released Oct-Nov 2025. — [HF maya-research/maya1](https://huggingface.co/maya-research/maya1)
- Arena Elo 1047. — [Artificial Analysis](https://artificialanalysis.ai/text-to-speech/leaderboard/open-weights)

**Step-Audio-EditX (StepFun): FLAG, doesn't fit**
- "The code ... is licensed under the Apache 2.0 License"; the card says this covers the code, not necessarily the weights. 3B (metadata says 4B). 12 GB optimal; memory-efficient mode 6-8 GB; AWQ 4-bit 8-10 GB. Style tags include child, girl, sweet, exaggerated and act_coy. Paralinguistic tags: [sigh], [inhale], [laugh], [chuckle], [exhale], [giggle], [breath], [Surprise-oh], [Surprise-wa] and more. It edits emotion and style of existing audio; the paper tested it on outputs from other TTS systems. — [HF stepfun-ai/Step-Audio-EditX](https://huggingface.co/stepfun-ai/Step-Audio-EditX)
- Arena Elo 1100 (2nd-tier open weights). — [Artificial Analysis](https://artificialanalysis.ai/text-to-speech/leaderboard/open-weights)

**CosyVoice 3 (Fun-CosyVoice3-0.5B-2512): FLAG**
- "License: apache-2.0", 0.5B, released 2025/12. Instructions set language, dialect, emotion, speed and volume. The `[breath]` tag is shown, and the full tag list lives in source files. Zero-shot cross-lingual cloning. The card also says: "The content provided above is for academic purposes only and is intended to demonstrate technical capabilities." — [HF FunAudioLLM/Fun-CosyVoice3-0.5B-2512](https://huggingface.co/FunAudioLLM/Fun-CosyVoice3-0.5B-2512)

**Zonos v0.1 (Zyphra): SAFE licence, doesn't fit**
- "License: apache-2.0", 2B, "6GB+ VRAM", emotion controls (happiness, anger, sadness, fear), pitch and rate. "This repository only supports Linux systems." About 2x real time on an RTX 4090. — [HF Zyphra/Zonos-v0.1-transformer](https://huggingface.co/Zyphra/Zonos-v0.1-transformer)

**VoxCPM2 (OpenBMB): SAFE, doesn't fit**
- "Released under the Apache-2.0 license, free for commercial use". 2B, about 8 GB VRAM. Voice design via a parenthesised description such as "(A young woman, gentle and sweet voice)". RTF 0.30 on an RTX 4090. — [HF openbmb/VoxCPM2](https://huggingface.co/openbmb/VoxCPM2)

**NeuTTS Air (Neuphonic): SAFE (Apache-2.0)**
- apache-2.0. 0.7B in total on a Qwen 0.5B backbone. Q4/Q8 GGUF builds "run on CPU in real-time". Clones from 3-15 s of audio. No emotion control. PerTh watermark on all outputs. — [HF neuphonic/neutts-air](https://huggingface.co/neuphonic/neutts-air)

**Phonon 31M (Gradium, released 2026-10-20): SAFE only for the 31M English model**
- "Phonon 31m is Apache 2.0. Phonon 40m and Phonon 40m multilingual are CC BY-NC." 37 built-in voices (25 plus 12 "characters"). Starts speaking in 7 ms on an M5 CPU and runs 3.7x real time on a Raspberry Pi 5. The blog mentions no emotion or non-verbal control, and cloning and voice design run in Gradium's hosted Studio. — [Gradium blog](https://gradium.ai/blog/release-phonon-open-weight)
- Arena Elo 1108, above Kokoro (1060) and Chatterbox (1019). — [Artificial Analysis](https://artificialanalysis.ai/text-to-speech/leaderboard/open-weights)

**Supertonic 3 (Supertone): FLAG (OpenRAIL-M)**
- Sample code is MIT and the model is "released under the OpenRAIL-M License". About 99M parameters, ONNX, fast on CPU. Tags include `<laugh>`, `<breath>`, `<sigh>`. Preset voice styles only; custom styles needed the separate Voice Builder. — [HF Supertone/supertonic-3](https://huggingface.co/Supertone/supertonic-3)
- Released Apr 29, 2026, with 10 inline tags. The repo was archived in Sept 2026 and the Voice Builder closed Aug 31, 2026. — [Yaps](https://www.yaps.ai/blog/best-local-tts-models)

**Magpie-Multilingual 357M (NVIDIA): FLAG**
- Ready for commercial use under the NVIDIA Open Model License. I didn't read the licence text itself. — search summary of [HF nvidia/magpie_tts_multilingual_357m](https://huggingface.co/nvidia/magpie_tts_multilingual_357m) and the [build.nvidia.com card](https://build.nvidia.com/nvidia/magpie-tts-multilingual/modelcard). Arena Elo 1064. — [Artificial Analysis](https://artificialanalysis.ai/text-to-speech/leaderboard/open-weights)

**Piper: FLAG (engine now GPL-3.0)**
- The maintained engine, OHF-Voice/piper1-gpl, is GPL-3.0; voice licensing is in a separate LICENSING.md. — [GitHub OHF-Voice/piper1-gpl](https://github.com/OHF-Voice/piper1-gpl)
- The original MIT repo was archived Oct 6, 2025, and each voice has its own licence. — [Yaps](https://www.yaps.ai/blog/best-local-tts-models)

**StyleTTS2: FLAG**
- Code is MIT. The pre-trained models require you to "inform the listeners that the speech samples are synthesized" and to use only "voices whose speakers grant the permission". This applies only "if you use the pre-trained models and the voices are NOT in the training set". Inference depends on a GPL package. — [GitHub yl4579/StyleTTS2](https://github.com/yl4579/StyleTTS2)
- Arena Elo 887, near the bottom. — [Artificial Analysis](https://artificialanalysis.ai/text-to-speech/leaderboard/open-weights)

**Excluded (non-commercial or gated-commercial weights)**
- Spark-TTS 0.5B: "cc-by-nc-sa-4.0", changed from Apache 2.0; "The model can only be used for non-commercial purposes." — [HF SparkAudio/Spark-TTS-0.5B](https://huggingface.co/SparkAudio/Spark-TTS-0.5B)
- F5-TTS: code MIT, weights CC BY-NC. XTTS-v2: Coqui Public Model License (non-commercial). ChatTTS: weights CC BY-NC 4.0. OmniVoice: weights CC BY-NC. — [Yaps](https://www.yaps.ai/blog/best-local-tts-models); [Cekura](https://www.cekura.ai/blogs/open-source-tts)
- Voxtral TTS (Mistral, Mar 2026): "We release the model weights under a CC BY-NC license." — [arXiv 2603.25551](https://arxiv.org/abs/2603.25551); [Mistral news](https://mistral.ai/news/voxtral-tts/)
- Fish Audio S2 Pro: Fish Audio Research License; commercial use needs a paid licence; at least 24 GB. — [Cekura](https://www.cekura.ai/blogs/open-source-tts)
- Fish Audio Drama 3 (Oct 13, 2026): 35B MoE (about 3B active). Custom Community License: free commercial use under US$500k annual revenue, "Built with Fish Audio" required, about 48 GB GPU recommended. — [MarkTechPost](https://www.marktechpost.com/2026/10/14/fish-audio-drama-3-open-weight-tts-model/); [oflight guide](https://www.oflight.co.jp/en/columns/fish-audio-drama-3-requirements-license-guide-2026) (secondary)
- Breeze TTS 2: its weights are non-commercial, per a secondary search summary. — [Cekura search result](https://www.cekura.ai/blogs/open-source-tts)

**Leaderboard context (general speech quality, not cartoon expressiveness)**
- Artificial Analysis open-weights arena (Nov 2026 snapshot): Fish Drama 3 1277; Breeze TTS 2 1228; Ming-3.0-tts 1179; Phonon 31M 1108; Fish S2 Pro 1101; Step Audio EditX 1100; Voxtral 1094; Magpie 357M 1064; Kokoro 1060; Maya1 1047; Higgs V3 1035; Chatterbox 1019; Zonos 1000; OpenVoice v2 954; VibeVoice 1.5B 954; XTTS v2 914; StyleTTS 2 887. — [Artificial Analysis](https://artificialanalysis.ai/text-to-speech/leaderboard/open-weights)

### Inferences
- **What fits 4 GB (bf16 weights take about 2 bytes per parameter, before codec and activation overhead):** Chatterbox-Turbo (350M, about 0.7 GB of weights; NVIDIA says about 2.3 GB in use), Ming-3.0-tts-0.5B (about 1-2 GB), Qwen3-TTS 0.6B (about 1.2 GB), Kokoro, NeuTTS Air and Phonon (CPU). Qwen3-TTS-1.7B-VoiceDesign is about 3.4 GB of weights alone, so it's borderline: run it once offline (CPU or `device_map` offload is fine) to make reference clips, not per line. Maya1, Orpheus, Step-Audio-EditX, Dia, Zonos, VoxCPM2 and Higgs don't fit unquantised. Dia at 4.4 GB leaves no room on a 4 GB card that also drives a display.
- **Child voices:** nothing in a model card claims a child voice, but the Qwen3-TTS VoiceDesign README shows a "childlike, high-pitched" example, and Step-Audio-EditX has a `child` style tag. Voice-design models (Qwen3-TTS VoiceDesign, Ming VOICE_DESIGN, Maya1) are the most promising way to get an original child timbre without cloning a real child.
- **Chatterbox's retirement isn't a licence problem:** MIT code and weights stay usable. It is a maintenance risk, so pin the wheel and snapshot the HF files under `models/chatterbox` (already the cache location).
- **Llama-derived weights (Orpheus, CSM):** the Llama 3.2 Community License does allow commercial use under 700M MAU, with "Built with Llama" attribution and Meta's Acceptable Use Policy. I didn't fetch that licence in this session, so this is a flag, not a verified finding. Maya1 uses only the Llama architecture, and its card names no Meta base checkpoint, so it appears clean. Confirm on the card's "base_model" field before shipping.

### Gaps
- **Not verified this session:** MaskGCT's weights licence (Amphion code is MIT; I believe the weights are CC-BY-NC because of the Emilia dataset), Parler-TTS's weights licence and VRAM, and Kani-TTS, Soprano, MOSS-TTSD and SoulX-Podcast (only a secondary snippet: Apache, [laughter]/[sigh]/[breath], 1.7B).
- **Chatterbox-Turbo tags:** the full list is unpublished ("and more"), and it's unclear whether Turbo accepts the `exaggeration` argument.
- **No VRAM measured for the RTX 3050:** Ming-3.0-tts, Qwen3-TTS, Turbo and IndexTTS have no first-party 4 GB or Windows figures.
- **Licence texts not read:** the NVIDIA Open Model License (Magpie), OpenRAIL-M's use restrictions (Supertonic) and the Llama 3.2 licence.
- **Still unclear:** whether Qwen3-TTS 0.6B CustomVoice accepts emotion instructions (the README examples use 1.7B), and the licences of Phonon's 12 "character" voices.

## Key question 2: Voice conversion for cartoon timbres; making original voices without cloning a real person; ethics and legal

### Takeaway
The cheapest voice-conversion path is already installed: Chatterbox's own VC (MIT). For trained character voices, RVC (MIT, base trained on CC-BY-4.0 VCTK) is commercial-safe if we train only on our own synthetic or consenting voices. Seed-VC is GPL-3.0 and archived. OpenVoice v2 (MIT) and kNN-VC (MIT) are permissive but older. The legal line is consent and disclosure. Licences for Dia, CSM, Pocket TTS and Higgs forbid cloning real people without consent. From Aug 2, 2026, the EU AI Act Art. 50 requires machine-readable marking (provider side), and a fictional cartoon only needs a non-intrusive disclosure such as end credits.

### Cited Findings
- **Chatterbox VC:** the MIT repo includes `example_vc.py` and `gradio_vc_app.py`. — [GitHub resemble-ai/chatterbox](https://github.com/resemble-ai/chatterbox)
- **RVC WebUI:** MIT code ("MIT协议暨相关引用库协议"). The base model was trained on "nearly 50 hours" of VCTK, and the authors say there are no copyright concerns. Training a voice needs at least 10 min of low-noise speech, and it trains fast "even on relatively weak graphics cards". Windows supported (Python 3.12, CUDA 11.8 or 12.8, DirectML). — [GitHub RVC-Project](https://github.com/RVC-Project/Retrieval-based-Voice-Conversion-WebUI)
- **VCTK licence:** the dataset card lists CC-BY-4.0, and the v0.92 README (2019) says CC BY 4.0. An older README says ODC-By v1.0, which conflicts. — [HF CSTR-Edinburgh/vctk](https://huggingface.co/datasets/CSTR-Edinburgh/vctk)
- **Seed-VC:** code under the "GPL-3.0 license", with no weights licence stated. Zero-shot from 1-30 s references. V2 (`--convert-style`) converts accent and emotion. 430 ms latency in real-time mode, benchmarked on an RTX 3060 Laptop. "Archived by its owner on Nov 21, 2025." — [GitHub Plachtaa/seed-vc](https://github.com/Plachtaa/seed-vc)
- **OpenVoice V1/V2:** "MIT Licensed" since April 2024, "Free for both commercial and research use". Tone-colour cloning with control of emotion, accent, rhythm, pauses and intonation. No updates since V2 (Apr 2024). — [GitHub myshell-ai/OpenVoice](https://github.com/myshell-ai/OpenVoice). As TTS its arena Elo is 954. — [Artificial Analysis](https://artificialanalysis.ai/text-to-speech/leaderboard/open-weights)
- **kNN-VC:** MIT (Stellenbosch University, 2023), plus a non-standard added sentence. It replaces each WavLM source frame with the mean of its k nearest target frames, then vocodes with HiFi-GAN; only the vocoder is trained. "The improvement in quality diminishes beyond 5 minutes of reference speech." — [GitHub bshall/knn-vc](https://github.com/bshall/knn-vc); [LICENSE](https://raw.githubusercontent.com/bshall/knn-vc/master/LICENSE)
- **Pitch and formant tools:** the WORLD vocoder is modified-BSD ("no patent in all algorithms"). pyworld splits speech into F0, spectral envelope (CheapTrick) and aperiodicity, then resynthesises with `pw.synthesize(f0, sp, ap, fs)`. It needs at least 16 kHz audio. — [GitHub mmorise/World](https://github.com/mmorise/World); [pyworld on PyPI](https://pypi.org/project/pyworld/)
- **How human actors make child voices:** they front and raise the tongue for consonants and vowels and raise the hyoid, which may shorten the vocal tract: "multiple different strategies to make your vocal tract sound smaller". Not all actors can make a believable child voice. A preliminary study of 6 actors. — [Acoustics.org, Colette Feehan](https://acoustics.org/2pscb4-the-science-of-voice-acting-colette-feehan/)
- **Why adults voice children in animation:** child labour hour limits, puberty voice changes, and the need for a voice that stays stable over a long series. These are community sources, not industry studies. — [TV Tropes "Children Voicing Children"](https://tvtropes.org/pmwiki/pmwiki.php/Main/ChildrenVoicingChildren); [Cheatsheet on Rugrats](https://www.cheatsheet.com/news/rugrats-every-baby-even-the-male-characters-was-voiced-by-a-woman.html)
- **Model-licence consent clauses:** Dia and Dia2 prohibit "identity misuse" (audio resembling real people without permission) — [GitHub nari-labs/dia](https://github.com/nari-labs/dia). CSM bars mimicking real people without "explicit consent" — [HF sesame/csm-1b](https://huggingface.co/sesame/csm-1b). Pocket TTS prohibits "voice impersonation or cloning without explicit and lawful consent" and "presenting generated content as genuine recordings of real people" — [HF kyutai/pocket-tts](https://huggingface.co/kyutai/pocket-tts). Higgs v3 forbids "voice cloning without consent" — [HF higgs v3](https://huggingface.co/bosonai/higgs-audio-v3-tts-4b).
- **EU AI Act Art. 50:**
  - Obligations took effect Aug 2, 2026. Providers must mark synthetic audio in a machine-readable, detectable way (watermarks, metadata and so on). Free and open-source systems "remain within the scope".
  - A deepfake must resemble existing persons, objects or events and "falsely appear authentic". For "evidently artistic, creative, satirical, fictional" works, deployers may disclose "in a way that does not hamper" enjoyment, for example in end credits.
  - Transition for pre-Aug 2026 systems ends Dec 2, 2026. Fines up to EUR 15M or 3% of turnover.
  - Source: [DLA Piper, 2026-08-10](https://www.dlapiper.com/en-gb/insights/publications/2026/08/the-eus-new-guidelines-on-ai-transparency)

### Inferences
- **Original voices without cloning a real person ("design, then clone"):** generate a 10-15 s reference per character with a voice-design model, such as Qwen3-TTS VoiceDesign ("a 6-year-old girl, bright, giggly, slightly breathy...") or Ming-3.0-tts VOICE_DESIGN. Lock it as that character's reference clip and drive all lines through Chatterbox or Turbo cloning. That reference is synthetic, so no real person's identity is involved, and the voice stays consistent across episodes. This matches the "stable voice over a long run" reason studios cast adults as children.
- **Child timbre from an adult or synthetic voice:** the Feehan finding (a smaller vocal tract) translates to raising formants, not just F0. With pyworld, scale the spectral envelope's frequency axis up about 10-20% (formants up) and F0 up a few semitones, then resynthesise. This avoids the chipmunk effect of `asetrate`, which raises both together by the same ratio. The memory notes say the current pipeline already resamples 24 kHz audio before `asetrate`. The envelope-warp method is my inference from WORLD's API; no source demonstrates it.
- **Puppy (Biscuit):** non-verbal yips, whines and pants are better as a cartoon-sound layer or a TTS model with tags (Maya1, Dia) than as cloned speech. If Biscuit speaks, use a designed voice plus a stronger formant raise and faster rate.
- **RVC is the training route** if a fixed character model is wanted (about 10 min of the designed voice → an RVC model). It is MIT, and its base model's data is CC-BY 4.0 VCTK. Never use community RVC models downloaded from the internet: those are often unlicensed celebrity clones.
- **Seed-VC is GPL-3.0, not AGPL.** It is usable internally as a separate tool, but archived and unmaintained, so prefer Chatterbox VC or RVC.
- **Compliance:** Chatterbox and NeuTTS outputs already carry the PerTh watermark (marking). For a fictional cartoon, add an end-card line such as "Voices created with AI text-to-speech" to cover the Art. 50(4) disclosure, even though original fictional voices likely fall outside the deepfake definition.

### Gaps
- No primary legal text was read: the EU OJ text, the US NO FAKES Act status or state laws (Tennessee ELVIS Act). Only one law-firm summary is cited.
- The WavLM licence (kNN-VC's dependency) wasn't checked, and the RVC v2 pretrained data mix wasn't confirmed beyond "VCTK".
- No source tested formant-shifted synthetic child voices with children or parents, so believability is unknown.
- YouTube "made for kids" synthetic-content disclosure rules weren't researched.

## Key question 3: Cartoon voice craft and how to drive TTS for it

### Takeaway
Animated voices read through exaggerating a few traits consistently: register and pace that match personality (high and fast for excitable), clear emotional turns, and efforts such as laughs, gasps and breaths. Modern shows are more conversational than "wacky". In TTS terms: pick a highly animated reference clip, push exaggeration and lower CFG, put non-verbals in tags or as separately rendered inserts, keep lines short, and do timbre work (formants) in post rather than through the model.

### Cited Findings
- "Many character and animation voices are an exaggeration of specific vocal characteristics or attitudes." Consistency: "When you find the character's voice, lock it into your memory." Modern animation "has moved to a more conversational style". — [O'Reilly, The Art of Voice Acting, ch. 14 "Character Copy"](https://oreilly.com/library/view/the-art-of/9780240812113/xhtml/ch0014.xhtml) (via search snippet)
- "A high-pitched, fast-paced voice might suit an excitable character, while a slower, deeper voice could be perfect for a villain." Pitch-sweep warm-ups build range. — [Cal Poly blog (SEO-style, low authority)](https://grandavehousing.calpoly.edu/blog/become-a-cartoon-voiceover-pro-tips-and-tricks-1764796841); exaggeration as a way to get "out of their heads and in their bodies" — [voices.com podcast](https://www.voices.com/podcasts/voiceoverexperts/?p=26)
- Professional cartoon voices are mostly unprocessed; actors change their own voices. — [Adobe community forum](https://community.adobe.com/t5/audition-discussions/cartoon-character-voice/m-p/11073344/highlight/true)
- Chatterbox levers: exaggeration ≥0.7 with cfg_weight about 0.3 for expressive delivery; higher exaggeration speeds speech up. — [GitHub resemble-ai/chatterbox](https://github.com/resemble-ai/chatterbox)
- Tag syntaxes:
  - Turbo/Nano: `[laugh]`, `[chuckle]`, `[cough]` — [HF chatterbox-turbo](https://huggingface.co/ResembleAI/chatterbox-turbo)
  - Dia: `(laughs)`, `(gasps)`, use sparingly, keep lines between 5 and 20 s of audio — [GitHub nari-labs/dia](https://github.com/nari-labs/dia)
  - Maya1: `<giggle>`, `<gasp>`, `<laugh_harder>`, `<mischievous>`, `<whisper>` — [HF maya1](https://huggingface.co/maya-research/maya1)
  - Orpheus: `<gasp>`, `<yawn>`, `<sniffle>` — [GitHub Orpheus](https://github.com/canopyai/Orpheus-TTS)
  - Ming: 14 tags incl. laughter, breath, surprise — [HF Ming-3.0-tts-0.5B](https://huggingface.co/inclusionAI/Ming-3.0-tts-0.5B)
  - Step-Audio-EditX: `[giggle]`, `[Surprise-wa]` plus `child`/`exaggerated` styles — [HF Step-Audio-EditX](https://huggingface.co/stepfun-ai/Step-Audio-EditX)
- Instruction-style control: Qwen3-TTS `instruct` ("Very happy", a childlike playful voice) — [GitHub Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS). IndexTTS2 emotion vectors and emotion text — [GitHub index-tts](https://github.com/index-tts/index-tts). VoxCPM2 parenthesised style "(slightly faster, cheerful tone)" — [HF VoxCPM2](https://huggingface.co/openbmb/VoxCPM2)
- The reference clip carries the delivery as well as the timbre in Chatterbox (cfg and exaggeration act on the reference style). Fast-speaking references need a lower cfg. — [GitHub resemble-ai/chatterbox](https://github.com/resemble-ai/chatterbox)

### Inferences
- **Recipe for our engine:**
  1. Give each character 2-3 reference clips by mood (giddy, sad, sleepy), each already animated, made through design-then-clone. A flat reference gives flat output whatever the exaggeration setting.
  2. Map `delivery.py` feelings to exaggeration 0.6-0.9 and cfg 0.25-0.4 for kids, and 0.4-0.5 and 0.5 for the narrator.
  3. Keep lines to one breath (about 2-8 s).
  4. Render laughs, giggles and gasps as separate Turbo calls with `[laugh]`/`[chuckle]` on the same reference, then splice them at the line head or tail. This makes them controllable and re-takeable.
  5. In post: formant raise for the kids and puppy, a wider F0 contour (pyworld F0 × a small expansion factor around the mean) for the "sing-song" kids' read, and slight speed-up for excitable lines.
  6. Keep the narrator unprocessed and slower.
- **Use multiple takes plus selection:** generate 3 takes per line with different seeds and pick by `hear.py`/whisper WER plus pitch-variance score. Higher pitch variance is a usable proxy for "playful". This is my suggestion, not a sourced finding.
- **Efforts** (reaction sounds such as oofs, gasps, giggles, breaths) are typically recorded as their own session in animation. Building an "efforts bank" per character, generated once via tags, mirrors that practice. I didn't find a citable source for studio efforts practice, so treat this as practitioner knowledge.

### Gaps
- No authoritative source covered efforts sessions, walla, or pitch ranges in semitones for preschool shows; the craft sources found are mostly SEO blogs and one book chapter (only the snippet was read).
- No study on which TTS settings children aged 3-7 prefer.
- The full Chatterbox-Turbo tag list wasn't found, so it's unknown whether `[giggle]`/`[gasp]` work in Turbo; this needs testing.

## Key question 4: Biggest quality jump on 4 GB with least integration effort (we already run Chatterbox in its own Python 3.11 venv)

### Takeaway
1. Switch line rendering to Chatterbox-Turbo in the existing venv: same package, MIT, about 2.3 GB, one-step decoder, native `[laugh]`/`[chuckle]`/`[cough]`.
2. Replace the reference clips with designed, animated child voices from Qwen3-TTS-VoiceDesign (Apache) or Ming-3.0-tts (MIT).
3. Add a pyworld formant/F0 post step.

Then trial Ming-3.0-tts-0.5B in its own venv as a direct generator with emotion and 14 non-verbal tags. Keep Kokoro and Phonon 31M (Apache) as CPU backups. Everything richer (Maya1, Dia, Step-Audio-EditX, IndexTTS) either doesn't fit 4 GB or carries licence flags.

### Cited Findings
- Turbo and Nano share the Chatterbox repo and package; Turbo cuts decoder steps from 10 to 1, with "lower compute and VRAM" — [GitHub resemble-ai/chatterbox](https://github.com/resemble-ai/chatterbox). About 2.3 GB for Turbo TTS per NVIDIA's card, other users report 4.5-5 GB, 1.8x real time on an RTX 3060 — [NVIDIA NVIGI card](https://docs.nvidia.com/ace-for-games/chatterbox-tts/nvigi-chatterbox-model-card.html) (search summary); [growwstacks](https://growwstacks.com/blog/local-ai-voice-model-beats-paid-tts-chatterbox-turbo/)
- Current baseline: Chatterbox needs 3.8 GB of 4 GB and 25-30 s per line (project memory, 2026-11-03). Chatterbox's arena Elo is 1019 — [Artificial Analysis](https://artificialanalysis.ai/text-to-speech/leaderboard/open-weights)
- Qwen3-TTS VoiceDesign shows a childlike, playful example and is Apache 2.0 — [GitHub Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS); [arXiv 2601.15621](https://arxiv.org/html/2601.15621)
- Ming-3.0-tts-0.5B: MIT, VOICE_DESIGN, emotion, pitch, 14 non-verbal tags, flash-attn optional (SDPA fallback) — [HF Ming-3.0-tts-0.5B](https://huggingface.co/inclusionAI/Ming-3.0-tts-0.5B); Elo 1179 — [Artificial Analysis](https://artificialanalysis.ai/text-to-speech/leaderboard/open-weights)
- CPU options: Nano at 3x real time on 8 cores — [HF chatterbox-nano](https://huggingface.co/ResembleAI/chatterbox-nano); Phonon 31M (Apache) at 7 ms to first audio on a laptop CPU, 37 voices — [Gradium](https://gradium.ai/blog/release-phonon-open-weight); NeuTTS Air in GGUF, real time on CPU — [HF neutts-air](https://huggingface.co/neuphonic/neutts-air); Kokoro (Apache) — [HF Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M)
- Windows friction: Zonos is Linux only — [HF Zonos](https://huggingface.co/Zyphra/Zonos-v0.1-transformer); IndexTTS DeepSpeed is hard on Windows — [GitHub index-tts](https://github.com/index-tts/index-tts); Qwen3-TTS recommends FlashAttention — [GitHub Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS); Dia2 needs CUDA 12.8+ — [GitHub dia2](https://github.com/nari-labs/dia2); Orpheus's standard path is vLLM 0.7.3 (Linux-oriented; the Windows WebUI was reported on WSL) — [GitHub Orpheus](https://github.com/canopyai/Orpheus-TTS)

### Inferences

**Ranked shortlist (cartoon expressiveness × 4 GB fit × licence × integration effort)**

| Rank | Option | Licence verdict | 4 GB / CPU fit | Expressive and non-verbal | Integration path | Effort |
|---|---|---|---|---|---|---|
| 1 | **Chatterbox-Turbo** (350M) for lines and efforts | SAFE (MIT); retired Aug 2026 → pin | Yes (about 2.3 GB reported) | `[laugh]` `[chuckle]` `[cough]`+; cloning | Same `tools/voice` venv; add a Turbo class switch and tag passthrough in `delivery.py` | Hours to 1 day |
| 2 | **Design-then-clone references** via Qwen3-TTS-1.7B-VoiceDesign | SAFE (Apache-2.0) | Borderline on GPU; fine as an offline one-off (CPU or offload) | Instruction-driven timbre and emotion; childlike example | New small venv; script `make_voice_refs.py` v2 writes per-mood clips | 1-2 days |
| 3 | **pyworld formant + F0 post** for kids and puppy | SAFE (modified BSD) | CPU | Timbre, not emotion | Add to `services/audio` after TTS, before mix | 1 day |
| 4 | **Ming-3.0-tts-0.5B** as a direct generator (trial) | SAFE (MIT) | Probably (0.5-1B), unverified | Emotion, pitch, voice design, 14 tags | Own venv; compare A/B against Turbo on 10 lines | 2-4 days |
| 5 | **Chatterbox VC** to unify timbre across engines | SAFE (MIT) | Yes | Timbre only | Already in the venv (`example_vc.py`) | Hours |
| 6 | **Qwen3-TTS 0.6B Base/CustomVoice** | SAFE | Probably (third-party 4-6 GB) | Instruction emotion (1.7B confirmed; 0.6B unclear) | Same venv as #2 | 1-2 days |
| 7 | **CPU backups:** Kokoro (narrator), Phonon 31M, Chatterbox-Nano, NeuTTS Air | SAFE (Nano MIT; others Apache) | CPU | Kokoro and Phonon flat; Nano has tags | Kokoro already wired | Low |
| 8 | **RVC** fixed character models trained on designed voices | SAFE (MIT; VCTK CC-BY 4.0 base) | Yes | Timbre | Separate WebUI or CLI; about 10 min of data per character | 2-3 days |
| Watch | Maya1 (best tag set, voice design) | SAFE licence | Only if a 4-bit quant fits; unverified | 20 tags incl. giggle and gasp | Separate venv | Medium-high |
| Flag | Dia/Dia2, Orpheus, CSM, CosyVoice3, IndexTTS2/2.5, Supertonic 3, Magpie, Piper, Seed-VC, StyleTTS2 | See KQ1 | Mostly no (Dia 4.4 GB; Orpheus 6-8 GB) | Varies | Only after a licence decision | — |
| Exclude | F5, XTTS-v2, Spark, Voxtral, Fish S2/Drama 3, Higgs v2/v3, VibeVoice, ChatTTS, OmniVoice, Breeze TTS 2, Phonon 40M | NC, research-only or gated | — | — | — | — |

**Two-week plan sketch**
- **Days 1-2:** Turbo swap plus an efforts bank. Measure VRAM and seconds per line on the 3050.
- **Days 3-5:** designed references for the two kids, the puppy, the adults and the narrator (3 moods each), plus pyworld post.
- **Days 6-9:** Ming-3.0-tts trial, with an A/B by whisper WER, pitch variance and the user's ear.
- **Days 10-14:** lock per-character presets, re-voice one episode, and add the AI-voice end-card disclosure.

**Expected speed win:** Turbo's 1-step decoder (vs 10) should cut per-line time sharply from 25-30 s. No 3050 figure exists, so measure it.

**Risk notes:** Chatterbox is unmaintained (pin versions). Turbo's exaggeration control is unclear, so keep original Chatterbox for big emotional lines if Turbo is flatter. Ming-3.0-tts is a fresh Oct 2026 release with no Windows/4 GB reports.

### Gaps
- No first-hand or third-party benchmark on an RTX 3050 4 GB for any candidate.
- No head-to-head for cartoon or child expressiveness; arena Elo measures general naturalness, not playfulness.
- Unknown whether Ming-3.0-tts or Qwen3-TTS run on Windows without flash-attn at acceptable speed.
- Unknown whether Turbo keeps quality with highly exaggerated, designed child references; this needs an ear test, since Claude can't listen.
