# Guide: Claude as the Director, and the camera's new vocabulary

Read this after `GUIDE_DEMO_SPRINT.md`. It explains why the films were limited by the story model, what changed when
Claude took over that job, how to switch it on, and the new shot types that let a storyboard use the camera like a film
crew does.

---

## 1. Why the story model was the ceiling

Everything after the storyboard is automatic: Blender builds the people and the set, the motion library animates them,
Kokoro speaks the lines. So the storyboard is the **only creative decision** a film gets. If it says "everyone stands and
talks", the best renderer in the world renders people standing and talking.

The local model (qwen3:4b, 4 billion parameters, running on your 4 GB GPU) could fill in the storyboard form, but it
could not *direct*. We saw the same faults in every film: one camera distance throughout, listeners who never react,
story objects that never change hands, and plots that only made sense if you listened to the dialogue. We patched many
of those with rules, but a rule can only fix a mistake we have already seen.

## 2. What Claude does differently

Claude is a much larger model, so instead of a list of rules it gets the brief a senior animator would give a new story
artist (`services/story/director.py`):

* **The silent-film test.** With the sound off, the audience must still understand the story. Dialogue adds flavour;
  actions carry the plot.
* **A hero object with an arc.** The coins, the soup, the letter: introduced, wanted, handed over or lost on screen,
  paid off at the end.
* **Acting is reacting.** The listener nods, folds their arms, flinches. "Stand there" is the absence of acting.
* **Shot grammar.** Open wide, move closer as tension rises, a close-up right after the big moment, back out for the end.
* **Exactly what our engine can show.** Every action word with what it looks like on screen, the six things a character
  can do with an object, the accessories the 3D models can wear. A brilliant idea the renderer cannot perform is
  useless, so the prompt is honest about the limits.
* **One worked example.** A storyboard we actually rendered and reviewed (the soup film), so it sees the format and the
  level of craft we expect.

Two safety nets make sure the answer always fits the pipeline:

1. **Structured output.** Claude's reply is forced into the exact storyboard shape, and every choice (action, emotion,
   camera, framing) is limited to the words our engine understands. It cannot answer with broken JSON or an action we
   cannot animate.
2. **The story review** (`services/story/craft.py`). Our code reads the draft the way a head of story would and writes
   notes: "nothing changes hands on screen", "shots 2-5: everyone only talks", "the close-up is about Rose, who is not
   in that shot", "too much talk for 24 seconds". If there are notes, Claude gets them and revises once. We keep the
   version with fewer notes. The notes are saved next to the story (`story/story_v1_review.json`) so you can see what
   was fixed.

**"Training", honestly:** we cannot fine-tune Claude. What we have is better and cheaper to change: the director's
brief, the worked example, the schema and the review checks are all versioned code. When a film shows a new kind of
mistake, we add a note to the review or a sentence to the brief, and every future story benefits.

## 3. The camera's new vocabulary

Until now every shot used the same camera: 35 mm lens, about 5.5 metres away, everyone in frame. That is why the films
felt like a stage play filmed from the back row. A storyboard shot can now say:

| `shot` | What you see | Used for |
|---|---|---|
| `wide` | The whole place, everyone small | The opening, the ending, after a big change |
| `two_shot` | Both characters, closer | A hand-over, an argument, a shared laugh |
| `medium` | One character, waist up | Gestures and handling objects |
| `close_up` | One face, head and shoulders | Reactions, decisions, emotion |
| `over_shoulder` | Past the listener's shoulder onto the speaker | Conversations |

…plus `subject` (whose shot it is) and `angle`: `low` makes someone look big (pride, triumph), `high` makes them look
small (defeat, loneliness). A child's close-up is filmed from a child's eye height, not from above.

**How it works:** `services/ir/from_storyboard.py` turns the words into a lens and a camera position measured from the
subject's own eye height. The camera also gets a list of who must be in frame; before, the camera always pulled back
until *everyone* fitted, which made a real close-up impossible. The 3D render and the quick previs use the same code,
so the previs you approve frames the shot exactly like the final film.

**Nothing old changed:** a storyboard without these words (every Ollama story, every old project) gets exactly the
camera it always had, byte for byte.

## 4. Switching Claude on (about 5 minutes)

1. Create a key at https://console.anthropic.com → Settings → API keys, and add a little credit (billing).
2. Install the SDK (small, once):
   `.venv\Scripts\python -m pip install -e .[claude]`
3. In `.env`, set:
   ```
   CLAUDE_ENABLED=true
   ANTHROPIC_API_KEY=sk-ant-...
   ```
4. Restart the app (`run.bat`). Open http://127.0.0.1:8000/health: `claude` should say healthy. This check is free: it asks the API
   about the model and is not billed as tokens.

To switch it off, set `CLAUDE_ENABLED=false`. Nothing else changes, and Ollama writes the stories again.

**What it costs:** each story is one request, plus one revision if the review found something. The run report
(`models_used` in the project state, and `story_vN_review.json`) records the token counts and an *estimated* cost. The
Anthropic console shows the real bill. For a 30-second film, expect a few US cents to a few tens of cents, depending
on `CLAUDE_EFFORT` and whether a revision runs. **UNVERIFIED:** no real request has been made yet (there was no key on
this machine), so treat this as an estimate until the first real run.

**What stays free:** everything else. The MCP servers (Blender, motion, audio, assembly, previs, ComfyUI) are unchanged,
free and local, and they never see the key: they start with a cleaned environment that only contains an allow-list of
harmless settings.

**If Claude is unavailable** (no key, no internet, the API down, a refusal), the story step falls back to Ollama, then
to the built-in template, and a warning says why. A film is always made.

## 5. What was verified, and what was not

* **Verified with tests (no network, no cost):**
  * the exact request Claude receives;
  * that the review notes go back for a revision in the same conversation;
  * that every failure falls back to Ollama;
  * that switched off, it never touches the network;
  * that the schema is strict and matches the engine's vocabulary, and the worked example passes it;
  * the camera maths for every shot type and angle;
  * that the classic camera is unchanged.
* **Verified on real renders:** the shot types in Blender, on the soup film rendered with the new framing (see the
  verification status in `ARCHITECTURE.md`).
* **UNVERIFIED:** a real Claude story. It needs your API key. The first run will show the real quality, speed and cost.
  Please review that film critically. The review notes in `story_v1_review.json` are the place to start tuning.

## 6. Director mode: Claude directs from a chat, with no API key

The API is billed separately from a Claude subscription. Until the product needs Claude to run unattended, the same
directing can happen in a Claude Code session: you give the brief, and Claude drives the pipeline gate by gate with
`scripts/director.py`, while every MCP server does the work locally and for free:

| Step | Command | Which server does the work |
|---|---|---|
| Start, run to the story gate | `director.py new "brief" --seconds 30` | orchestrator |
| Storyboard written to the director's brief, then the story review | `director.py check story.json` | (offline) |
| Put the storyboard in and run on | `director.py story <pid> story.json` | forge-comfy (concepts), forge-blender |
| Look at the characters / scenes / preview / final | `director.py look <pid> [what]` | (files) |
| Check single shots with today's code | `director.py stills <pid> 3,4` | forge-motion (plan + foot QC), forge-blender (stills) |
| Pick a character option, approve, reject with notes | `select` / `approve` / `reject` | orchestrator |

The important part is `look` and `stills` at the preview gate. Every serious flaw this project has had (a missing bowl,
a sinking car, cropped close-ups) was visible only in the frames, and catching it here costs seconds instead of a
25-minute final render. Example: the first close-ups cropped the characters' heads (our cartoon heads are large); a
`stills` check found it and the distances were corrected before any other film used them.
