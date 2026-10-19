# Demo briefs

Paste the **Brief** into the UI and copy the settings. Each one targets a different environment, character
type, format or feature. Only #1 has been run end-to-end by me; the rest are tuned to what the renderer
supports but are untested, and the story text depends on your local LLM.

## 1. Coffee rush (tested) — cafe, robot + human
- Name: `Coffee Brand Ad` · Length: 15 s · Format: 16:9
- Brief: A cheerful barista robot saves a busy morning with fast coffee for a rushed customer.
- Style: Friendly 3D-cartoon, warm · Brand colours: on (#FF7A00, #2B2D42)

## 2. Space rescue — space, creature + robot
- Name: `Lost Little Alien` · Length: 20 s · Format: 16:9
- Brief: A small alien creature is lost in space and a friendly robot guides it back to its home planet. They celebrate at the end.

## 3. Park picnic — park, two humans
- Name: `Picnic Surprise` · Length: 15 s · Format: 16:9
- Brief: Two friends have a picnic in the park. One of them forgot the sandwiches, but the other has a surprise cake in a box.

## 4. Startup pitch (vertical / social) — office, 9:16
- Name: `Launch Day` · Length: 12 s · Format: **9:16 Vertical**
- Brief: A founder in glasses and a tie nervously prepares in the office, then their laptop demo works perfectly and the team cheers.

## 5. Night street delivery — street, night
- Name: `Midnight Delivery` · Length: 15 s · Format: 16:9
- Brief: A delivery robot brings a package to a sleepy customer on a quiet street at night, and they thank each other.

## 6. Science lab — lab, creature
- Name: `Bubbling Experiment` · Length: 15 s · Format: 1:1 **Square**
- Brief: A curious scientist in glasses and a small creature assistant try an experiment in the lab. It bubbles over, surprises them, then works.

## Feature checks (what to try on any brief)

| Test | How | Expect |
|---|---|---|
| Fast smoke test | Tick **Auto-approve everything**, 480p, Draft quality, 8 s | MP4 in about 30 s, no review stops |
| Storyboard edit | At the story stop, change a dialogue line, **Save edits**, then Approve | Your line is spoken and subtitled |
| Request changes | Reject the story with "make it funnier" | New version (`story_v2.json`), new draft |
| Character options | At the character stop, switch between options 1, 2 and 3 | Chosen colours and hair appear in every shot |
| No voice | Untick Voice-over | Silent film with music and subtitles |
| Template fallback | Stop Ollama, then generate | Yellow chip "AI story: template" plus a notice |
| Resume | Close the server window mid-render, relaunch, open the project | "Interrupted", then **Resume** continues |
| Vertical / square | Use brief #4 or #6 | 720×1280 / 720×720 output |
| API | Open http://127.0.0.1:8000/docs | Try `POST /api/v1/projects` |

## Things that look off? Good feedback to collect
- Stories that ignore your setting (the environment word list is: cafe, office, street, home, park, space, lab, city).
- Characters overlapping each other or props in awkward places.
- Voice timing: lips moving without sound, or subtitles out of sync.
- Anything that makes a step fail. The message in the red box tells you what broke, and `animationforge/data/` plus the console window have the details.
