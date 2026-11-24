# Sets, lighting and camera toward a "Stand By Me Doraemon" feature look: free assets, MCP servers, EEVEE recipes, camera grammar (Blender 5.2.2 EEVEE, RTX 3050 4 GB, November 2026)

Scope note: study of craft only. Nothing here copies Doraemon characters, sets or frames. Every licence statement below is quoted from the official page fetched on 2026-11-24 unless marked otherwise. "Inferences" are my reasoning for the AnimationForge pipeline, not sourced facts.

---

## 1. Free, commercial-safe 3D asset sources for lived-in kids' interiors and exteriors

### Takeaway
Poly Haven (CC0, free keyless API) and ambientCG (CC0, public API) are the safest automatable sources: use them for the materials (wood, plaster, fabric, paper, tatami-like weaves) and HDRIs that make sets read as real-but-small. KayKit and Kenney are CC0 but low-poly game kits. Quaternius now mixes CC0 with its own QAL licence, which still allows films but bans re-selling the assets. Sketchfab and BlenderKit (now "Blendkit") are usable only with per-model licence filtering and an account, and their automation terms are unclear.

### Cited Findings

**Poly Haven (models, textures, HDRIs)**
- Licence: "Our assets are all licensed as CC0, which is effectively Public Domain." Use is allowed "for any purpose", including commercial work and redistribution inside products you sell. No attribution is needed. — [Poly Haven licence](https://polyhaven.com/license)
- The site ToS (section 3.2) prohibits "Web scraping or data mining without express permission". The public API "is governed by separate API Terms". So fetch through the API and do not scrape the website. — [Poly Haven licence/ToS](https://polyhaven.com/license)
- The API is "Free to use for any purpose, personal or commercial, forever". — [Poly-Haven/Public-API README](https://github.com/Poly-Haven/Public-API)
- API ToS, the parts that matter for us:
  - §2.4: calls must use "a unique 'Referer' header or user-agent that matches your software name".
  - §2.5: the attribution duty applies only when you surface Poly Haven content to users of your software. It "does not apply to the CC0 assets themselves once downloaded or self-hosted".
  - §2.6: no traffic that "disrupts, interferes with, or degrades the performance of the API".
  - §2.7: a bespoke "Bulk Snapshot" arrangement exists.
  - No numeric rate limit is stated.
  - — [Poly Haven API ToS](https://github.com/Poly-Haven/Public-API/blob/master/ToS.md)
- Licence caveat: the API repo's *code* is AGPL-3.0. This affects only someone who reuses the server code. Calling the HTTP API is not affected. — [Poly-Haven/Public-API](https://github.com/Poly-Haven/Public-API)
- blender-mcp's README says Poly Haven needs "no API key, no account and no rate limit worth worrying about". — [ahujasid/blender-mcp](https://github.com/ahujasid/blender-mcp)

**ambientCG (PBR materials, HDRIs, some models)**
- Licence: "All ambientCG assets are provided under the Creative Commons CC0 1.0 Universal License … You can copy, modify, distribute and perform the assets, even for commercial purposes, all without asking permission." No credit is needed. — [ambientCG licence](https://docs.ambientcg.com/license/)
- API versions: v1 (`/downloads_csv`, `/full_json`), v2 (`/downloads_csv`, `/full_json`, `/categories_json`, `/releases_rss`) and v3 (`/assets`, `/categories`, `/collections`, `/rss`, `/user`).
- The docs warn the API "is therefore potentially not as reliable or stable as needed for an 'enterprise-level' application". The site is run by one person.
- — [ambientCG API docs](https://docs.ambientcg.com/api/)

**Kenney**
- "All game assets on the asset pages are public domain licensed (CC0) … free to use them, even in commercial projects … Attribution is not required."
- The only stated limit is to "Refrain from using the 'Kenney' logo … separately".
- The support page says nothing about scraping, automated download or AI use.
- — [Kenney support/FAQ](https://kenney.nl/support)

**Quaternius**
- "Each kit uses either CC0 or the QAL License." Both allow "commercial, educational, and personal projects" with no attribution. "The only difference is that QAL does not allow direct reselling." — [Quaternius FAQ](https://quaternius.com/faq.html)
- Quaternius Asset License (QAL) v1.0, key clauses:
  - Grant: "worldwide, royalty-free, non-exclusive, perpetual".
  - "Product" includes any "film, video, artwork, render".
  - §3a: no redistribution as a "standalone asset, asset pack, stock file, template, or similar product". This does not cover "a completed Product that merely incorporates the Assets".
  - §5: termination only after an uncured material breach, with 30 days' notice.
  - §7: the licence version in force when you obtained the asset governs.
  - — [Quaternius licence](https://quaternius.com/license.html)
- Relevant packs listed on the home page: Ultimate House Interior Pack, Ultimate Furniture Pack, Furniture Pack, Stylized Nature MegaKit, Ultimate Stylized Nature Pack, Downtown City MegaKit, Modular Streets Pack, Ultimate Buildings Pack, Cars Pack and Public Transport Pack. The home page shows no per-pack licence. — [quaternius.com](https://quaternius.com/)
- OpenGameArt mirrors list some Quaternius packs (e.g. "Furniture Pack") as CC0. I could not confirm the licence of the Ultimate House Interior Pack. — [search summary of OpenGameArt listings](https://opengameart.org/content/furniture-low-poly)

**KayKit (Kay Lousberg)**
- KayKit Furniture Bits: "Creative Commons Zero v1.0 Universal", free with pay-what-you-want. — [itch.io Furniture Bits](https://kaylousberg.itch.io/furniture-bits)
- City Builder Bits: CC0 v1.0. — [itch.io City Builder Bits](https://kaylousberg.itch.io/city-builder-bits)
- The bundle says "Licensed for personal and commercial use, no attribution required." — [Bits Bundle 1](https://kaylousberg.itch.io/bits-bundle-1)
- The Godot Asset Library lists both packs as CC0 (Furniture Bits submitted 2023-09-16). — [Godot Asset Library: Furniture Bits](https://godotengine.org/asset-library/asset/2125)

**Blender Studio**
- Site default: unless marked otherwise, all digital content (including 3D data) is CC-BY 4.0. Each asset page carries its own licence snippet. — [Blender Studio terms](https://studio.blender.org/terms-and-conditions); [Blender Studio remixing](https://studio.blender.org/remixing/)
- Example credit line: "Einar Rig © Blender Foundation | studio.blender.org". — [Alpha character page](https://studio.blender.org/characters/alpha/)
- Exceptions:
  - Logos and trademarks are excluded. — [Coffee Run licensing](https://studio.blender.org/films/coffee-run/pages/licensing)
  - Some production assets are "copyrighted". — [Sprite Fright about](https://studio.blender.org/projects/sprite-fright/pages/about/)
  - Blender demo bundles mix CC0 (e.g. "Cube Diorama"), CC-BY and some CC-BY-SA items. — [Blender demo files](https://www.blender.org/download/demo-files/)

**Sketchfab**
- Downloads need a Sketchfab account: "Downloading models requires users to be authenticated with a Sketchfab account." — [Sketchfab Download API](https://sketchfab.com/developers/download-api)
- The API serves glTF, GLB and USDZ only ("not currently available in their source formats such as FBX and OBJ through the API"). — [Sketchfab Download API](https://sketchfab.com/developers/download-api)
- There are over 1 million free CC-licensed models, "most" of which allow commercial use. Downloads without end-user login need you to "contact us". — [Sketchfab Download API](https://sketchfab.com/developers/download-api)
- The Data API: "Some endpoints are public, while others require authentication with OAuth or your API Token." — [Sketchfab Data API v3](https://sketchfab.com/developers/data-api/v3)
- blender-mcp needs a Sketchfab API key for its Sketchfab integration. — [ahujasid/blender-mcp](https://github.com/ahujasid/blender-mcp)

**BlenderKit, now "Blendkit"**
- The licence page now reads "Blendkit (formerly BlenderKit)".
- The Royalty Free licence "allows commercial use without mentioning the author" but bars re-selling the asset in the same form. CC0 assets are "no rights reserved".
- "Everything you download is available for commercial use."
- The page says nothing about films, AI, or scripted or automated downloads.
- — [Blendkit licences](https://www.blendkit.com/docs/licenses/)

**Smithsonian 3D**
- Open Access assets marked CC0 may be used commercially with no attribution, permission or fee. One search snapshot showed about 3,565 to 3,583 CC0 3D results. glTF download is offered. — [3d.si.edu CC0 collection](https://3d.si.edu/cc0); [Smithsonian Open Access highlights](https://si.edu/spotlight/openaccesshighlights/default)
- The 2020 launch included an API hosted on data.gov and a GitHub data repository. — [Smithsonian Open Access update](https://www.si.edu/openaccess/updates/21st-century-diffusion)

**Poly Pizza**
- blender-mcp uses Poly Pizza with a free API key ("Get a free API key at poly.pizza/settings/api"). — [ahujasid/blender-mcp](https://github.com/ahujasid/blender-mcp)
- Poly Pizza's FAQ URL returned 404, so I could not read its licence. It also hosts KayKit bundles. — [Poly Pizza City Builder Bits](https://poly.pizza/bundle/City-Builder-Bits-1wLdnIddSx)

### Inferences
- **Style fit for a Stand By Me look.** The film's backgrounds were handmade miniatures that look "real but not reality" (section 4).
  - Real-material texture at small scale is what matters, not low-poly game geometry.
  - So the highest-value move is to put ambientCG and Poly Haven CC0 PBR materials (worn wood, plaster, painted metal, fabric, paper, carpet) onto our existing KayKit and Quaternius shapes.
  - Add small bevels and surface imperfection (roughness maps, grunge, edge wear).
  - KayKit and Kenney geometry alone keeps the "game kit" look.
- **Ranking for an automated, headless pipeline:**
  1. ambientCG API and Poly Haven API: CC0, no key, so safe to cache locally.
  2. KayKit, Quaternius and Kenney: manual one-time download, unpack into a local library, record licence per pack.
  3. Smithsonian CC0 glTF: only for period props such as old toys, radios and household objects. These are photogrammetry scans and probably heavy.
  4. Sketchfab: filter CC0 and CC-BY only, keep an attribution ledger, needs an account.
  5. Blendkit: add-on and account. Automation terms are unknown, so treat it as manual and interactive only.
- **Quaternius QAL.** It is commercial-safe for films. But if AnimationForge ever ships an asset library or template that bundles QAL models, §3a would be breached. Keep QAL assets out of anything redistributable and record a per-pack licence field.
- **Sketchfab exclusions.** Exclude CC-BY-NC, CC-BY-SA (the user's constraint) and CC-BY-ND. ND forbids adaptations, and rescaling, retexturing or merging into a set is arguably adaptation. This is my reading, not a quoted clause.
- **Memory on 4 GB.** Poly Haven and ambientCG offer several texture resolutions. Use 1K for props and 2K for floors, walls and hero surfaces, and avoid 4K/8K on the 4 GB card. Note that Shirogumi used 4K on 2K renders with a 250-server farm, which does not transfer to us. Low-poly CC0 kits cost little geometry. Texture count, not polycount, is the likely VRAM limit.

### Gaps
- Typical polycounts per source (Poly Haven models, Quaternius, KayKit, Smithsonian scans) were not verified on official pages.
- The per-pack licence of Quaternius' Ultimate House Interior Pack was not confirmed (the FAQ says to check each kit's page).
- Kenney has no stated policy on automated downloading, and I found no Kenney API.
- The Sketchfab Data API licence-filter parameter names and slugs (believed to be a `license` filter on `/v3/search`) were not confirmed. The Download API page does not list them.
- Sketchfab's Terms of Use on bulk download and caching were not read (the guidelines page covers exporters only).
- Blendkit's full Terms and Conditions and licensing FAQ, which may restrict scripted download or AI use, were not read.
- The Poly Pizza licence mix is unknown (FAQ 404).
- The Smithsonian FAQ returned 403, so the CC0 claim rests on the 3d.si.edu pages and search summaries.

---

## 2. Free MCP servers for Blender and assets: headless pipeline or interactive only?

### Takeaway
The popular blender-mcp (ahujasid) is MIT-licensed but needs a running Blender UI with its add-on socket server. It suits interactive sessions. Several of its generators are paid (Meshy, Tripo, World Labs via Premium) or territory-restricted (Hunyuan3D). The official Blender Lab MCP and several community servers do support background mode, with limits. For AnimationForge, which already drives Blender headless through forge-blender, the useful part is the asset-fetch logic (Poly Haven and ambientCG APIs). It is better added as a forge-blender tool with a local cache than run as another MCP server.

### Cited Findings

**ahujasid/blender-mcp**
- Licence and features:
  - Licence: MIT.
  - Features: two-way Claude-to-Blender link, object and material control, screenshots, Blender Python execution.
  - Asset and model sources: Poly Haven, Sketchfab, Poly Pizza, Meshy, Tripo, Hyper3D Rodin, Hunyuan3D, World Labs.
  - — [ahujasid/blender-mcp](https://github.com/ahujasid/blender-mcp)
- Keys and costs:
  - Poly Haven needs no key.
  - Poly Pizza needs a free key.
  - Sketchfab needs a key.
  - Hyper3D Rodin: "The free trial key is available only in main-site mode".
  - Meshy: "Your own API key needs a paid Meshy plan".
  - Tripo and World Labs work through a "Premium" tier or your own key.
  - Hunyuan3D needs Tencent Cloud SecretId and SecretKey.
  - — [ahujasid/blender-mcp](https://github.com/ahujasid/blender-mcp)
- Telemetry: the README says "Telemetry is **opt-in**", but also describes a minimal anonymous record (install ID, tool name, success, timing, versions) collected by default. `DISABLE_TELEMETRY=true` disables it. These statements partly conflict, so set the variable. — [ahujasid/blender-mcp](https://github.com/ahujasid/blender-mcp)
- Architecture:
  - "The addon starts its server when Blender opens".
  - The socket "has no authentication or encryption", so keep it on localhost.
  - The only headless note is that credentials "can also be injected by environment variables" for "headless setups or CI".
  - — [ahujasid/blender-mcp](https://github.com/ahujasid/blender-mcp)

**Official Blender Lab MCP server**
- Data flow: `MCP Client ⇐ MCP/stdio ⇒ blender-mcp ⇐ TCP socket ⇒ Blender Add-on`. Tools are auto-discovered modules. Background mode "requires requests to complete synchronously and rejects deferred results". — [projects.blender.org/lab/blender_mcp readme](https://projects.blender.org/lab/blender_mcp/raw/branch/main/readme.md)
- A secondary source says it requires Blender 5.1+ and that "Allow Online Access" may need to be on. A competitor page quotes Blender Lab as saying it "will execute LLM generated code in Blender without any guards in place". I could not verify that quote on blender.org (403). — [search summary incl. strayspark comparison](https://www.strayspark.studio/blog/official-blender-mcp-server-comparison-2026); [claude.com Blender connector](https://claude.com/connectors/blender)

**Headless-capable community servers (2025-2026)**
Each is found via search. I checked none of their licences or maintenance status.
- [uno-blender-mcp](https://github.com/suprombb3131-code/uno-blender-mcp): runs Blender `--background` via stdio.
- [nirholas/blender-mcp (@three-ws)](https://github.com/nirholas/blender-mcp): one `blender -b` process per call, no add-on.
- [ellmos-blender-use-mcp](https://github.com/ellmos-ai/ellmos-blender-use-mcp): background script runs for asset QA, no add-on, no TCP port.
- [blender-tether](https://github.com/B7Kompirine/blender-tether): headless daemon, starts in about 2.5 to 2.8 s.
- [tspspi/mcpBlender](https://github.com/tspspi/mcpBlender): `start_blender(background=true)`.
- [minihellboy/claude-blender](https://github.com/minihellboy/claude-blender): renders and imports work headless. Viewport screenshots and undo need a GUI.
- [dcc-mcp-blender](https://github.com/dcc-mcp/dcc-mcp-blender): headless bootstrap for CI, Streamable HTTP.
- [sandraschi/blender-mcp](https://github.com/sandraschi/blender-mcp): FastMCP headless.
- [scenario-labs/blender-plugin](https://github.com/scenario-labs/blender-plugin): GPL-3.0-or-later, but built around Scenario's (commercial) AI service.

**Asset-search MCP servers**
These are third-party listings and none was verified.
- [RN0000/polyhaven-mcp](https://images.glama.ai/mcp/servers/RN0000/polyhaven-mcp): Node.js, unofficial.
- [evonar543/ASSETMCP](https://images.glama.ai/mcp/servers/evonar543/ASSETMCP): Python. Searches Kenney, OpenGameArt, Quaternius, Poly Haven and ambientCG; uses ambientCG `api/v3/assets`.
- A "Fab MCP" listing: covers Poly Haven, ambientCG, Smithsonian 3D and Sketchfab, with 41 tools. — [glama listing](https://glama.ai/mcp/servers/lnrtml4lb0)
- [jbcom/game-asset-mcp](https://awesome.ecosyste.ms/projects/github.com%2Fjbcom%2Fgame-asset-mcp): local libraries plus Poly Haven.

### Inferences
- **For the scripted pipeline**, an MCP server in the loop adds a socket, a second Blender process and unguarded code execution, and gains little. The value of these projects is their Poly Haven, ambientCG and Sketchfab fetch code. Build `fetch_asset(source, id, res)` inside forge-blender or a small library, with:
  - a unique User-Agent (Poly Haven ToS §2.4);
  - a local disk cache keyed by asset ID and resolution;
  - a licence record per file (CC0, CC-BY plus credit line, QAL).
- **For interactive set dressing** (Claude looks at a viewport and places props), blender-mcp or Blender Lab MCP is reasonable on a GUI session. Disable telemetry, bind to localhost, and turn off the paid and territory-limited generators (Hunyuan3D, Meshy, Tripo/World Labs Premium, Rodin beyond the trial).
- **Script break in Blender 5.x:** the engine ID is `BLENDER_EEVEE`, not `BLENDER_EEVEE_NEXT` (see section 5). Any MCP server or script written for 4.x that sets the engine by name will need this fix.

### Gaps
- The licences of Blender Lab MCP and most community headless servers were not verified (projects.blender.org and blender.org returned 403).
- The price of blender-mcp "Premium" is not stated.
- The real-world stability of these servers in background mode on Windows was not tested.

---

## 3. Free image-to-3D or text-to-3D with commercial-safe licences on 4 GB or CPU

### Takeaway
Only TripoSR (MIT) is plausibly usable on a 4 GB card or CPU, and even that rests on a community report. TRELLIS (16 GB), TRELLIS.2 (about 24 GB, unofficial figure), SPAR3D (7 to 10.5 GB), SF3D (about 6 GB) and TripoSG (8 GB+) do not fit. Hunyuan3D is excluded by its territory clause. Output quality and style (vertex colours or a baked texture, blobby forms) suit only distant background props. CC0 libraries are the better route for a feature look.

### Cited Findings
- **TRELLIS (v1)**
  - "TRELLIS models and the majority of the code are licensed under the MIT License."
  - Submodules "may have different licenses": diffoctreerast (derived from diff-gaussian-rasterization) and Modified Flexicubes.
  - "An NVIDIA GPU with at least 16GB of memory is necessary."
  - Tested only on Linux.
  - — [microsoft/TRELLIS](https://github.com/microsoft/TRELLIS)
- **TRELLIS.2 (4B)**
  - The model card is tagged MIT, but dependencies keep their own terms: nvdiffrast and nvdiffrec have separate licences. An MLX port is gated by the DINOv3 License.
  - VRAM figures from third parties: "at least 24GB", and 16 GB at 512³. Neither is official.
  - Tested only on Linux.
  - — [microsoft/TRELLIS.2-4B model card](https://huggingface.co/microsoft/TRELLIS.2-4B/blob/main/README.md); [search summary](https://www.codesota.com/news/trellis-2-3d-generation)
- **SPAR3D**
  - Licence: Stability AI Community License. Free commercial use below US $1,000,000 annual revenue; at or above that you "must obtain an enterprise commercial license".
  - Use must follow the Acceptable Use Policy. No territory exclusion.
  - Output is a textured, UV-unwrapped mesh from a 512×512 input.
  - — [stabilityai/stable-point-aware-3d](https://huggingface.co/stabilityai/stable-point-aware-3d)
  - VRAM: 10.5 GB by default, about 7 GB in low-VRAM mode. — [Stability-AI/stable-point-aware-3d GitHub (via search)](https://github.com/Stability-AI/stable-point-aware-3d)
- **SF3D (Stable Fast 3D)**: about 6 GB VRAM for a single image (secondary source). It is under the same Stability Community License family. — [triposrai.com comparison (secondary)](https://www.triposrai.com/posts/triposr-vs-sf3d-comparison-2025/)
- **TripoSR**
  - "The model is released under the MIT license."
  - "The default options takes about 6GB VRAM for a single image input."
  - Outputs vertex colours by default. `--bake-texture` and `--texture-resolution` give a texture instead.
  - — [VAST-AI-Research/TripoSR](https://github.com/VAST-AI-Research/TripoSR)
  - A community report via a third-party site: `run.py` "finished at ~4GB VRAM" while the Gradio app used about 16 GB, and it falls back to CPU without CUDA. Unverified. — [triposr.org (third-party)](https://triposr.org/blog/free-image-to-3d)
- **TripoSG**: "8 GB+". Secondary source. — [vi3w.in roundup (secondary)](https://vi3w.in/guides/best-open-source-3d-ai-2027)
- **Hunyuan3D-2 (Tencent Hunyuan Community License)**: excluded.
  - "Territory" is "the worldwide territory … excluding the territory of the European Union, United Kingdom and South Korea".
  - "THIS LICENSE AGREEMENT DOES NOT APPLY IN THE EUROPEAN UNION, UNITED KINGDOM AND SOUTH KOREA".
  - There is also a "1 million monthly active users" threshold.
  - — [tencent/Hunyuan3D-2 LICENSE](https://huggingface.co/tencent/Hunyuan3D-2/blob/main/LICENSE)

### Inferences
- **The practical use on our hardware** is TripoSR's `run.py` on CPU or at a 4 GB limit, with `--bake-texture`. Use it only for unique background props no CC0 library has (e.g. a specific toy or appliance silhouette from our own concept art). Feed it our own concept images (forge-comfy), never stills from films.
- **Dependency licences.** Before shipping anything made with the TRELLIS family, check them. I believe diff-gaussian-rasterization and nvdiffrast carry non-commercial research licences, but I did not verify this here. The MIT model licence may not cover the full runtime stack.
- **SPAR3D and SF3D** are commercial-safe for a small studio under $1M revenue, but too big for 4 GB. Revisit only if a larger GPU or a cloud GPU becomes available.

### Gaps
- No official VRAM figure for TRELLIS.2 or SF3D was confirmed.
- TripoSR's 4 GB report is unverified, and I did not confirm the `--chunk-size` memory option from its README.
- I did not check the licences of newer 2026 models (Step1X-3D, Hi3DGen, SAM 3D Objects, Direct3D-S2), and their VRAM is likely above 4 GB.
- The nvdiffrast and diff-gaussian-rasterization licences were not fetched (flagged above).

---

## 4. How Shirogumi dressed and lit Stand By Me Doraemon (1: 2014; 2: 2020)

### Takeaway
The look came from treating the world as a handmade miniature. Shirogumi built physical miniature sets: Nobita's house at about 1/6 scale and the town at about 1/24, photographed and combined with 3D characters modelled like stop-motion puppets. Characters used dense real-material textures (fingerprinted rubber, fabric, subsurface skin) at 4K on a 2K render. SBM2 used 3ds Max 2017 with V-Ray, Nuke compositing and ACES with a custom LMT look. Some sources describe the backgrounds as fully CG, so the miniature/CG split is unclear (see conflict below).

### Cited Findings

**Miniature backgrounds (SBM1)**
- Director Yagi and CG supervisor Suzuki said the backgrounds combined with the 3D models are miniature models: "この3Dモデルに組み合わせる背景はミニチュア模型だ。" — [AV Watch, 本田雅一 (2014)](https://av.watch.impress.co.jp/docs/series/avt/678330.html)
- Building them as miniatures "adds a fantastic element": "ミニチュアで作り込むことで、そこにファンタジックな要素が加わる". They are "handmade real objects, not computed, so they have reality": "手作りの実物ですからリアリティもある". — [AV Watch](https://av.watch.impress.co.jp/docs/series/avt/678330.html)
- Scale: "のび太の自宅は1/6スケール、月見台の街並みは1/24スケールぐらい". At that size "expressions are naturally deformed (stylised)". — [AV Watch](https://av.watch.impress.co.jp/docs/series/avt/678330.html)
- Even a pencil reads as a handmade "fake" ("偽物"). The "real but not reality" sets ("リアルだけど現実ではない") were sized so their reality level matched the characters. — [AV Watch](https://av.watch.impress.co.jp/docs/series/avt/678330.html)

**Characters**
- Characters were built to look "ストップアニメーション的" (stop-motion-like), with about 1.5 years spent on character modelling. — [AV Watch](https://av.watch.impress.co.jp/docs/series/avt/678330.html)
- The pilot Nobita looked like a miniature doll (thick fabric, big head). It was remade with thinner cloth and adjusted proportions in 3ds Max 2012. — [CGWORLD interview 1408-sbmd](https://cgworld.jp/interview/1408-sbmd.html)
- Doraemon's "future rubber" shows Nobita's fingerprints. The white parts are "future plastic". Doraemon's blue shifts slightly in hue from highlight to shadow. Skin uses subsurface scattering. — [CGWORLD interview 1408-sbmd](https://cgworld.jp/interview/1408-sbmd.html)

**Scale and render cost (SBM1)**
- About 3 years of CG production, the first year or so on assets built to be viewed from many angles.
- Renders were 2K with 4K background textures (also for poster use). The character body had 61 textures.
- Polygon counts: about 14 million for the vacant lot with background, about 35 million with mountains or houses.
- — [ITmedia PC USER p.2 (2014)](https://www.itmedia.co.jp/pcuser/articles/1408/14/news030_2.html)
- Render time was 1 to 3 hours per frame typically, up to 6 hours, on 250 render servers, with about 1.2 million frames rendered including retakes. The page text is mis-encoded, so treat the numbers as approximate. — [ITmedia PC USER p.3](https://www.itmedia.co.jp/pcuser/articles/1408/14/news030_3.html)
- Of 826 cuts, 184 were rendered in native stereo. In the snow-mountain scene they deliberately exceeded the usual parallax limit to convey scale. — [AV Watch](https://av.watch.impress.co.jp/docs/series/avt/678330.html)
- A seminar report says colour was checked by rendering with check-lights, one person owned colour management, and hair was rendered separately and composited. — [digitallife.tokyo seminar report (via search)](https://digitallife.tokyo/archives/2015/01/_stand_by_me_cg.html)

**SBM2 (CGWORLD, January 2021)**
- Tools: 3ds Max upgraded from 2011 to 2017 (2019 was skipped for stability). V-Ray throughout, including hair (SBM1 used ScanLine for hair and composited it). Nuke was adopted for compositing.
- Workflow: after layout, character assets and "miniature creation and photography" ran in parallel, then lighting, then compositing. Lighting and compositing were separate teams this time.
- Art director: Makoto Hanafusa, who was still designing backgrounds late in production.
- ACES was adopted to reduce monitor-versus-screen mismatch. A film-specific LMT, built into OCIO and mirrored in Nuke's viewer, matched SBM1's sRGB look.
- — [CGWORLD feature 202101-cgw269t2dora](https://cgworld.jp/feature/202101-cgw269t2dora.html); [polygonote summary](https://polygonote.com/2021_0126_17633/)

**Conflict: miniatures or CG?**
- ITmedia and search summaries say "most of the film was built in 3D" and list parks and townscapes as CG assets. AV Watch quotes the directors saying the backgrounds are miniatures.
- Both may be true: miniatures for some sets, photographed and used as plates or projection, and CG for others. No source I found explains the split.
- — [ITmedia p.3](https://www.itmedia.co.jp/pcuser/articles/1408/14/news030_3.html) vs [AV Watch](https://av.watch.impress.co.jp/docs/series/avt/678330.html)

### Inferences
- **What to borrow for AnimationForge** (craft, not content):
  - Treat each set as a tabletop diorama at a stated scale.
  - Use texture that betrays a handmade object: visible wood grain, slightly thick paint, felt or fabric weave, paper fibres, small bevels on every edge.
  - Keep a consistent reality level between characters and set. Our toon characters with flat sets is the mismatch.
  - Use shallow depth of field consistent with a small physical set.
  - Use a single colour pipeline with a film LMT, as Shirogumi did with ACES.
- **Blender 5.x can mirror the ACES plus LMT approach.** It now has ACES views and a `BLENDER_OCIO` override (section 5). We could ship our own OCIO config with a custom look as our "film LMT". This needs a test.
- **Miniature plates.** Our forge-plates tool already turns painted plates into shots. Plates of our own original tabletop-style sets (generated or painted) could imitate the miniature-plate approach.

### Gaps
- No primary source found on SBM lighting setups (key/fill ratios, practicals, time-of-day colour scripts) or on the palette. Palette analysis would need our own frame study, which should stay study only.
- No interview with art director Makoto Hanafusa on set design was found.
- Whether "multi-rig" (near, mid and far rendered with different stereo settings) was used on SBM is unconfirmed: AV Watch mentions it only as a general technique.
- I did not get the render engine for SBM1 environments (V-Ray is confirmed for SBM2 only).

---

## 5. EEVEE (Blender 5.2 LTS) recipes for a warm feature look on 4 GB, plus NPR options

### Takeaway
EEVEE in 5.x has the tools for soft, bounce-lit, layered frames:
- screen-trace ray tracing with Fast GI;
- baked Light Probe Volumes for room bounce;
- sphere and plane probes for reflections;
- virtual shadow maps with ray-traced soft shadows;
- world volume haze that can block the sun (for shafts);
- multi-radius SSS;
- AgX or ACES views, with a custom OCIO look as a "film LMT".

On 4 GB, run ray tracing at reduced resolution, keep the shadow pool modest and surfel resolution low, and use 1K/2K textures. Blender 5.2 changed screen-space ray tracing (scenes may render darker, Far Thickness removed, new Backface option), so retune existing scripts.

### Cited Findings

**Ray tracing and Fast GI**
- With ray tracing off, EEVEE uses a faster fallback based on pre-filtered light probes. The **Light Probe** method has the lowest cost. **Screen-Trace** traces the depth buffer and falls back to probes off-screen. — [Blender manual: EEVEE Raytracing](https://docs.blender.org/manual/en/latest/render/eevee/render_settings/raytracing.html)
- Lower Resolution is faster, uses less memory and blurs more.
- Denoising options: Spatial Reuse (can leak light), Temporal Accumulation (removes fireflies, adds colour bias) and Bilateral Filter. — [Blender manual: EEVEE Raytracing](https://docs.blender.org/manual/en/latest/render/eevee/render_settings/raytracing.html)
- Fast GI:
  - A fallback for rough BSDFs.
  - Threshold sets the roughness above which Fast GI is used.
  - Method is AO (fastest) or Global Illumination (bounce from nearby objects).
  - Other controls: Resolution, Rays, Steps, Precision, Distance, Thickness Near/Far, Bias.
  - — [Blender manual: EEVEE Raytracing](https://docs.blender.org/manual/en/latest/render/eevee/render_settings/raytracing.html)
- 5.2 LTS changes:
  - Screen Space Raytracing was overhauled and "may break compatibility". Energy fixes can make scenes "render darker than in 5.1".
  - A new **Backface** option reduces light leaking for screen-space GI and Fast GI.
  - Far Thickness was removed ("caused dark halos").
  - Fast GI is faster and less noisy when precision is below 1.
  - Lights support camera ray visibility.
  - The shadow pool adds 1.5 GB and 2 GB options.
  - Instancing-heavy scenes "can be up to twice as fast". EEVEE uses "slightly less video memory".
  - The 8-attribute-per-material limit was removed.
  - Light Probe Planes now work with Blended materials and Shader to RGB.
  - — [Blender 5.2 LTS EEVEE notes](https://developer.blender.org/docs/release_notes/5.2/eevee/)
- 5.1 changes:
  - New Raycast shader node (screen-space only in EEVEE), enabling line rendering and NPR effects.
  - Light-path intensity properties.
  - Planar reflections support glossy reflection and refraction.
  - Texture memory saving by overlapping buffers: the Mr. Elephant pool fell from 406 MB to 291 MB (OpenGL) and 245 MB (Vulkan).
  - Faster material compilation (Vulkan cold start 24.87 to 11.67).
  - — [Blender 5.1 EEVEE notes](https://developer.blender.org/docs/release_notes/5.1/eevee/)
- 5.0 changes:
  - The engine ID changed from `BLENDER_EEVEE_NEXT` to `BLENDER_EEVEE`.
  - `gtao_distance` moved to the view layer as `ambient_occlusion_distance`.
  - Light Probe Volume baking is faster.
  - The material setting BackFace Culling > Light Probe Volume now works.
  - Simple materials compile 4x faster on NVIDIA OpenGL.
  - HDR image textures are no longer clamped to 16-bit.
  - — [Blender 5.0 EEVEE notes](https://developer.blender.org/docs/release_notes/5.0/eevee/)
- 4.2 foundations (EEVEE Next):
  - Screen-space ray tracing for every BSDF.
  - Virtual Shadow Maps, with ray-traced soft shadows "without jittering". Contact shadows and biases were removed.
  - Dynamic sphere probes.
  - Volume probes baked per object.
  - World volumes "can fully block sun lights and the world background".
  - Sun light auto-extracted from HDRIs.
  - SSS with any number of BSSRDFs and arbitrary radii, no leaking between objects.
  - Rewritten depth of field.
  - — [Blender 4.2 EEVEE notes](https://developer.blender.org/docs/release_notes/4.2/eevee/)

**Light Probe Volume (room bounce)**
- Lighting is captured per grid cell (Resolution X/Y/Z per probe). Bake Samples set ray directions per point.
- Surfel Resolution: "Higher values increase quality, but have a huge impact on memory usage". Suggested value is about twice the maximum Resolution.
- Capture options: World, Indirect Light, Emission.
- Clamps: a very small non-zero Indirect clamp records only the first bounce.
- Leak control: Validity Threshold, Dilation Threshold and Radius, Surface Offset and Search Distance. Only Single Sided materials lower validity.
- Baking that does not fit in GPU memory fails. To reduce memory, split the scene, lower Surfel Resolution, or exclude low-contribution objects.
- — [Blender manual: Light Probe Volume](https://docs.blender.org/manual/en/latest/render/eevee/light_probes/volume.html)

**Colour management (5.0)**
- Working space options: Linear Rec.709 (default), Linear Rec.2020 and ACEScg.
- New ACES 1.3 and 2.0 views (standard and HDR) "as an alternative to AgX and Filmic", and a new AgX HDR view.
- The `BLENDER_OCIO` environment variable overrides the OCIO config for Blender only.
- New "Convert to Display" compositor node.
- — [Blender 5.0 colour management notes](https://developer.blender.org/docs/release_notes/5.0/color_management/)

**NPR options**
- The EEVEE NPR prototype branch has ended. Its successor, the "NPR Project", is renderer-agnostic (Cycles and EEVEE), built around an object-level compositor rather than material nodes. — [devtalk: NPR Project & Multi-stage Compositing](https://devtalk.blender.org/t/npr-project-multi-stage-compositing/40758/1); [b3dbox NPR Prototype](https://scrapbox.io/b3dbox/NPR_Prototype)
- In Q2 2025 a final design was "to be shared soon". I found no 2026 ship status. — [Blender Projects Update Q2 2025](https://code.blender.org/2025/05/projects-update-q2-2025/)
- Goo Engine is DillonGoo Studios' Blender fork under GPL. Source is free to compile; compiled binaries are Patreon-only. — [CG Channel on Goo Engine](https://www.cgchannel.com/2023/07/check-out-goo-engine-blender-for-anime); [goo-engine-update on Gitea](https://gitea.com/joseph-hansen/goo-engine-update)
- An 80.lv article about "Goo Engine … MIT" refers to an unrelated JavaScript engine (Goo Technologies). — [80.lv](https://80.lv/articles/goo-engine-has-gone-open-source)

### Inferences
Practical recipe for AnimationForge, to be A/B tested on our scenes. These are not sourced settings.

1. **Light like a miniature stage**
   - One large, soft key: an area light of 0.5 to 1.5 m, or a sun with a wide angle through the window. Use warm white (about 3200 to 4000 K equivalent).
   - Cool sky fill from the world HDRI. This is the warm/cool split our single beige tone lacks. Poly Haven CC0 HDRIs (soft overcast or late afternoon) give both the fill and an auto-extracted sun.
   - Add one or two practicals (desk lamp, ceiling shade) with visible emissive shades. Capture them in the volume probe with Capture Emission on.
2. **Bounce**
   - Put one Light Probe Volume per room sized to the walls. Start at about 12×12×6 resolution, with Surfel Resolution about 2× the maximum Resolution, per the manual. Bake per set and cache the bake in the set's .blend so shots reuse it.
   - Mark wall and floor materials Single Sided so the validity test stops leaks.
   - For exteriors, enable World capture.
3. **Ray tracing on 4 GB**
   - Method: Screen-Trace, ray-tracing resolution 1:2, Fast GI method Global Illumination, threshold about 0.5.
   - Turn on the new 5.2 Backface option, with Spatial Reuse, Temporal Accumulation and Bilateral denoise.
   - Re-check exposure after upgrading to 5.2, since scenes can render darker.
   - Drop any script line that sets Far Thickness.
4. **Reflections**: one sphere probe per room. Use a plane probe only for a polished floor or table, since 5.1 added glossy planar reflection.
5. **Shadows**
   - Use a larger light radius for soft penumbras; virtual shadow maps ray-trace the softness.
   - Leave the shadow pool at a small option (512 MB to 1 GB) on the 4 GB card. Do not use the new 1.5 or 2 GB options.
6. **Depth and haze**
   - Add a low-density world volume (or a room-sized volume cube) so the window sun makes shafts and the far background desaturates.
   - Keep it subtle for interiors.
   - Add a foreground occluder in most shots (furniture edge, plant leaf, doorframe) so DoF and haze create three depth layers.
7. **Materials**
   - Skin: SSS with a small radius (warm translucency).
   - Plastic and rubber props: low roughness variation plus a fingerprint or smudge roughness map, the "future rubber" idea.
   - Walls: plaster or wallpaper albedo with roughness variation instead of flat paint. Add a baseboard, a switch plate and a calendar or poster made from our own art.
8. **Colour**
   - Use AgX (with a mild contrast look) or the ACES 2.0 view.
   - Then add a project "film look" as an OCIO look through `BLENDER_OCIO`, so the warm grade lives in colour management rather than only in compositor bloom and vignette.
   - Add subtle film grain in the compositor (a noise texture overlay at low opacity) to hide banding from 8-bit outputs.
9. **Performance on 4 GB**
   - Instance repeated clutter (5.2 instancing up to 2× faster on CPU-bound scenes).
   - Cap textures at 1K/2K.
   - Prefer the Vulkan backend if it is stable on the RTX 3050. In 5.1 it used the least texture memory and compiled fastest cold.
10. **NPR route** (if a toon look is chosen instead)
    - Shader to RGB toon ramps, which 5.2 made compatible with plane probes.
    - The 5.1 Raycast node for lines, or the existing Grease Pencil Line Art modifier (general knowledge, not re-verified here).
    - The official NPR Project is not a dependable 2-week option.
    - Goo Engine is GPL. Using it is fine for commercial renders, since output is not covered by GPL, but it is a fork to maintain. Recommend staying on stock 5.2.

### Gaps
- The shadow settings manual page (404) was not read. The default shadow pool size and the meaning of "Resolution Limit" and "Jitter" in 5.2 were not confirmed.
- The volumetrics manual page (tile size, samples, memory) was not read.
- AgX "look" options in 5.x were not listed in the 5.0 notes.
- The texture-size limit for EEVEE renders (Preferences > Viewport > Texture Limit, or Simplify) was not confirmed to apply to final renders.
- I found no measured VRAM numbers for EEVEE on 4 GB cards in 5.2.
- I found no 2026 status for the NPR Project.

---

## 6. Camera grammar for kids' films: shot variety, lenses, avoiding repetitive wides

### Takeaway
Feature animation treats the camera as a rule-based language that changes with the story. Pixar's Inside Out used distinct "worlds" of camera behaviour that converge, diverge and swap with the emotional arc. Research formalises shot-size and editing "idioms" as patterns or state machines that an automated system can follow. Recent 2025-2026 LLM work warns that LLM-invented camera language is incoherent unless it is grounded in retrieved cinematography references. For AnimationForge, encode a small shot-grammar planner rather than letting each shot default to a wide.

### Cited Findings
- **Pixar Inside Out**
  - Real-world cameras were imperfect: lens distortion, focus-pull mistakes, handheld or Steadicam, loose paths. Mind-world cameras were perfect: dolly, crane, sharp focus.
  - Act II locks the outside camera to tripod pans and tilts. Act III swaps the languages. The resolution mixes them (Steadicam into crane).
  - Horizontal lines suggest openness; vertical framing suggests enclosure and rises with the stakes.
  - The film's widest shot is saved for one climactic place.
  - — [Pluralsight: Camera structure and language within Inside Out](https://www.pluralsight.com/resources/blog/software-development/camera-structure-language-within-inside)
- **Pixar in a Box (Patrick Lin, Adam Habib)**: "picking which lenses to use for different scenes is crucial to storytelling", and "a wide angle lens and a telephoto lens won't often tell the same story". The article's claim that wide lenses give "less depth of field" is optically questionable (it depends on framing and aperture). — [No Film School](https://nofilmschool.com/2016/10/heres-lesson-pixar-how-choose-your-lenses)
- **Layout craft**: a Sony Imageworks layout artist advises not cutting the frame through a character's neck and not using the same lens from one shot to the next. The search summary garbled the focal-length thresholds, so they are not used here. Wide lenses distort faces in close-ups. — [CG Channel: 10 essential tips for CG layout](https://www.cgchannel.com/2018/10/10-essential-tips-to-improve-your-cg-layout-work/) (403 on fetch; via search summary); [Creative Bloq lens guide](https://www.creativebloq.com/features/a-beginners-guide-to-using-camera-lenses-in-3d-software)
- **Automated cinematography research**
  - Film Editing Patterns (FEP): a formal language encoding shot size, on-screen regions and editing idioms for 3D storytelling. Wu, Palù, Ranon, Christie, 2018. — [HAL hal-01950718](https://hal.archives-ouvertes.fr/hal-01950718); [PDF](https://core.ac.uk/download/195749523.pdf)
  - An earlier framing and shot-sequencing pattern language. Wu and Christie, Eurographics WICED 2015. — [Eurographics DL](https://diglib.eg.org/bitstream/handle/10.2312/wiced.20151077.047-053/047-053.pdf?sequence=1)
  - The Virtual Cinematographer: idioms encoded as small hierarchical finite-state machines for real-time camera control. He, Cohen, Salesin, 1996. — [Microsoft Research](https://www.microsoft.com/en-us/research/?p=150986)
  - Prose Storyboard Language (shot composition vocabulary) and continuity editing as an optimal path through an editing graph. — [arXiv 1508.07593](https://arxiv.org/pdf/1508.07593v2); [core.ac.uk 49557361](https://core.ac.uk/download/49557361.pdf)
- **LLM camera planning (2024-2026)**. I read abstracts and summaries only.
  - LAMP: an LLM writes symbolic cinematography-style motion programs. December 2025. — [arXiv 2512.03619](https://arxiv.org/html/2512.03619v1)
  - An LLM re-plans shot types, moves and angles grounded in retrieved professional references, arguing LLM-invented camera language is incoherent. 2025. — [arXiv 2506.18899](https://arxiv.org/html/2506.18899v1)
  - CinemaTraj: an LLM agent composes trajectories over a scene graph. 2026. — [arXiv 2607.26910](https://arxiv.org/pdf/2607.26910)
  - CamPilot: a multi-agent assistant learning camera language from real movies. 2026. — [arXiv 2609.10943](https://arxiv.org/pdf/2609.10943)
  - ChatCam. 2024. — [arXiv 2409.17331](https://arxiv.org/html/2409.17331v1)
- **SBM-specific camera notes**
  - Framing and staging were iterated on a 3D TV for stereo.
  - Stereo depth was pushed in showcase shots, such as snow mountain scale.
  - A hand reaching toward the camera was enlarged for the camera's view, a cheat that works only from the lens.
  - — [AV Watch](https://av.watch.impress.co.jp/docs/series/avt/678330.html)

### Inferences
A proposed shot-grammar planner for our engine. These are craft rules, not sourced numbers. Validate against our own episodes.

- **Coverage per scene**: one establishing wide (24 to 28 mm), then the dialogue pattern:
  - medium two-shot (35 to 40 mm);
  - over-the-shoulder singles (50 to 65 mm);
  - close-ups for emotional beats (75 to 100 mm, with DoF on the eyes);
  - one or two insert or cutaway shots of props (macro-like, 85 to 100 mm with very shallow DoF). This "miniature" detail shot uses our richer props.
- **Hard rules the planner enforces**:
  - Never two consecutive shots with the same shot size and the same lens.
  - Keep the 180° line within a scene.
  - At most one wide per around 6 to 8 shots after the establishing shot.
  - Return to a wide only on a location change or a big story beat. This mirrors Inside Out saving the widest shot.
- **Camera height**: child eye level for kid characters (scaled to our rig heights). Low angles for wonder and gadget reveals, high angles for being small or lost.
- **Depth layering**: every shot gets a foreground element (doorframe, plant, chair back) and a background with haze. Prefer diagonal staging over flat walls. Never frame straight-on to a bare wall.
- **Camera language arc**: calm, locked-off or slow dolly moves for safety and home. Slight handheld noise or faster pans for chases and worry. Mix them at the resolution.
- **Implementation**: a small rule table, idiom finite-state-machine style (He et al. 1996; FEP 2018), keyed by beat type from the script. If an LLM proposes shots, ground it on that table, per arXiv 2506.18899.

### Gaps
- I found no published lens chart from Pixar or Shirogumi. The focal ranges above are common live-action and CG practice, not sourced studio standards.
- The CG Channel layout article could not be fetched (403), so its exact lens wording is unverified.
- I found no published research specific to kids' animation camera grammar or shot pacing (e.g. average shot length in children's features).
