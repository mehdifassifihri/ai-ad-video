# Fixtures

Test media used by tests and hand-written timelines. **Add these yourself** (free licenses only).

| Folder        | What                                                                                  |
|---------------|---------------------------------------------------------------------------------------|
| `clips/`      | 5–10 vertical stock clips from [Pexels](https://www.pexels.com/videos/) — **1080×1920**, 5–15 s each. Name them by content, e.g. `running_shoe_closeup.mp4`, `runner_park.mp4`, `shoe_lacing.mp4`. Include at least one clear "product" shot. |
| `music/`      | 1 royalty-free track (Pixabay Music / YouTube Audio Library), `.mp3` or `.wav`, ≥ 60 s. |
| `sfx/`        | Short sound effects (`whoosh.wav`, `pop.wav`).                                          |
| `voice/`      | Test voiceovers (macOS `say`): `sample_vo.wav` (12.9 s), `vo_gym.wav` (16.9 s), `vo_trail.wav` (20.4 s). |
| `transcripts/`| Word timings for each VO (Whisper, brand name hand-capitalized).                       |
| `library/`    | `index.json`: what each clip shows (description, tags, usable window, `product` flag) for the edit agent. |
| `timelines/`  | Hand-written timeline JSONs (from M1).                                                  |
| `briefs/`     | Sample briefs (from M5).                                                                |

`music/placeholder_upbeat.m4a` and `sfx/*.wav` are synthetic placeholders made by
`uv run python fixtures/generate_placeholder_audio.py`. Swap in real files any time
(timelines only reference the paths).

Keep total size small (prefer Pexels "HD" downloads, trim long clips).

## Check a clip is 1080×1920

```
for f in fixtures/clips/*.mp4; do
  echo "$f $(ffprobe -v error -select_streams v:0 -show_entries stream=width,height,r_frame_rate -of csv=p=0 "$f")"
done
```

Expected per line: `1080,1920,<fps>`. Clips at another size still work (the renderer scales/crops from M1), but 1080×1920 avoids quality loss.
