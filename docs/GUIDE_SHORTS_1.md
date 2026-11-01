# Guide: Shorts phase 1, the "Shorts look"

This phase turns our films into vertical kids' Shorts. It doesn't change the characters yet; phase 2 does that. It
changes how the film is **framed, cut, coloured, captioned and heard**: the things a viewer notices in the first
second. Everything here is free, open-source and runs on the RTX 3050.

## 1. How to make a Short

A 9:16 brief is a Short. The style defaults to `vinyl_toy`, and cut grammar, captions and the busy stereo soundtrack switch on automatically:

```
scripts\\director.py new "Pip finds the last cookie and shares it" --seconds 26 --format 9:16
scripts\\director.py story <project> story.json        # the director's storyboard, with a caption per shot
scripts\\director.py approve <project>                 # characters, scenes, preview ...
```

The 16:9 films and the vehicle films are unchanged; their tests still pass.

## 2. Cutting every two seconds without breaking the animation

The reference Shorts cut every 1.5–3 seconds. Our motion system plans one continuous action per storyboard shot,
for example "Pip walks over and gives the cookie". Splitting that into separate shots would restart the walk at every
cut. So instead, a shot is **covered by several camera set-ups**, the way a TV crew covers a scene.

`services/ir/shorts.py` plans them:
- **Opening:** the first shot opens on an establishing wide.
- **Who to show:** whoever speaks gets a medium or close-up; the size mix runs about half medium, a third close-up, the rest wide or two-shot.
- **Gags:** a gag (drop, hand-over, throw, grab) is shown, then the other character's **reaction close-up**.
- **Hero moments:** a cheer or jump is filmed from a **low angle**.
- **No jump cuts:** two cuts in a row never show the same framing of the same person.

Each cut becomes two camera keys a frame apart: the camera jumps instantly and the bodies keep moving underneath.
Every key carries its own lens (50 mm close-up, 40 mm medium, 24 mm wide). On close-ups the focus gets shallower.

**Framing in a tall frame:**
- The camera distance is computed from how much of the character must be visible, for example "a close-up shows half the body" for our big-headed toys, and from the *vertical* field of view.
- In 9:16 the sensor lies along the tall side, so a 16:9 distance would leave a tiny figure.
- The camera stands **in front of the face**: three-quarters between the person they talk to and us. The first test showed the back of a head; that's how this was found.

## 3. The Shorts QC

`qc_shorts` checks every film before it renders, measuring the camera exactly as the renderer will fit it:
- **Hook:** a caption on screen within the first second.
- **Cut length:** no cut longer than 4 s, unless the storyboard marks the shot `one_take` (the hold is the joke).
- **Fill:** in every non-establishing cut, the subject fills at least 30% of the frame height.

The results show up as warnings at the gate and in the manifest.

## 4. The vinyl_toy look

`vinyl_toy` in `forge_blender_runtime/styles.py` makes the look bright and toy-like:
- **Materials:** glossy plastic (roughness 0.35 plus a light clear coat), with colours pushed 25% more saturated.
- **Lights:** brighter and warmer, and a cartoon-blue sky outdoors.
- **Grade:** AgX "Punchy".
- **Motion blur**, so fast moves read as motion.
- **A compositor pass** with soft bloom and a small saturation lift.

## 5. Kinetic captions

The story is told by a big caption at the top. Each storyboard shot has one `caption`. `services/render/kinetic_captions.py`, called through forge-assembly's new `captions.burn` tool, draws it:
- **Font:** Luckiest Guy (Apache-2.0), upper case.
- **Look:** white fill, a thick dark outline and a soft shadow.
- **Layout:** wrapped to 90% of the width.
- **Animation:** it **pops in** with an overshoot, settles, and fades out at the end of its beat.

Burning 24 seconds of video takes about 6 seconds.

## 6. A busy, loud, stereo soundtrack

`services/audio/shorts_audio.py` and forge-audio's new `audio.mix_shorts` tool build it:
- **Music:** a real track chosen by the storyboard's mood, from free CC0 / CC-BY tracks, looped to length, and ducked under voices.
- **Sound effects:** found by tag in free packs (Kenney CC0 and other CC0 / CC-BY packs). Sparkle, slide whistle, drumroll and splash are synthesised in code.
- **Cues from the film:**
  - a soft whoosh on every cut;
  - a pop when a caption lands;
  - slide-whistle-down and a splash on a drop;
  - a ding on a hand-over;
  - a boing on a jump;
  - cheers and sparkles on a celebration;
  - footsteps on an entrance;
  - a jingle at the end;
  - plus the director's own cues (`"sfx": [{"at": 2.4, "tag": "boing"}]`).
- **Mix:** stereo (effects panned a little), normalised to −14 LUFS, YouTube's loudness.

FreePD (the music site we planned to use) closed in 2025, so the music comes from OpenGameArt. Every licence was
read on its page and is recorded in `docs/LICENSING.md`. CC-BY tracks put their credit into the film's
`LICENSES.json`, so it can go in the video description.

## 7. What the first real Short taught us

- **Blank frames.** The first render had three empty brown or grey moments, all on low-angle cuts. The renderer fits
  the camera so that a walking character's *start* point is also in frame, pulling it back along the camera's line of
  sight. From a low angle that line points down, so the camera ended up under the floor. The fixes:
  - a Shorts cut frames where the subject *is* and lets them walk in;
  - a fitted camera never goes below 25 cm;
  - the Shorts QC flags a camera at floor level.

  The Godot preview didn't show the bug, because it doesn't fit start points. Only the real frames found it.
- **The "cookie" was a cake.** Our prop vocabulary filed "cookie" under cakes. Cookies now have their own model, a big
  chocolate-chip cookie, and a "cookie jar" is still a jar.
- **A missing music credit.** The music track used wasn't recorded for `LICENSES.json`, because the server's reply
  nests it under `outputs`. That's fixed; the first test Short's credit is in `demo_shorts/CREDITS.txt`.

## 8. Measured on the RTX 3050

| | |
|---|---|
| A 26 s Short, brief to final MP4 (characters, scenes, preview, final render, audio, assembly) | 759 s (12.7 min) |
| Final render + audio + assembly alone | 588 s (9.8 min) |
| GPU memory peak during the final render (two Blender processes) | 2,605 of 4,096 MiB |
| Cuts / mean cut length | 13 / 2.0 s |
| Output | 720×1280, 24 fps, H.264 + stereo AAC, QC pass |
