# Explore: one face and one voice per character (gamestry × avis × advisory)

Status: EXPLORATION for review. Nothing built. Written 2026-12-19. Companion to `MASTERPLAN-voice-table.md`.

## 0. The request, verbatim

> so one voice per character and one image per character is a thing i wantto explore as a parallle agent in the background, we could save reference images of characters and their voices and use them in generating scenes and their audiovisuals. howncould this work, do our visuals generation acceot existing images?

> ok so these properties of npcs as coices amd imahes should be stored in the lores and the database its building in an unified way. expkore how avus could do it for comfyui. and what are the knobs that could tune the xtts voices withiut using the predefined ones?

| # | Goal | From |
|---|---|---|
| I1 | Each character (PC + NPC) has one approved reference image | "one image per character" |
| I2 | Each character has one voice; quoted lines are spoken in it | "one voice per character" |
| I3 | Scene images reuse the references ("existing images") | "use them in generating scenes" |
| I4 | Face/voice live in lore + gamestry DB, one model | "stored in the lores and the database … unified" |
| I5 | avis gets generic reference conditioning for ComfyUI | "how avis could do it for comfyui" |
| I6 | Voices tunable beyond XTTS's 58 built-in speakers | "knobs … without using the predefined ones" |

## 1. Findings

### 1.1 Does image generation accept existing images today?
**API: no. Engine: yes, with zero downloads.**
- avis `workflows.py`: every image builder starts from an empty latent (`EmptyLatentImage`, `EmptyFlux2LatentImage`,
  `EmptySD3LatentImage`), `denoise: 1.0`. Only `wan22_ti2v` takes `start_image` (via `comfy.stage_input` → ComfyUI
  `input/`). `serve_job.IMAGE_KEYS` has no image key, so `POST /v1/jobs` cannot pass a reference for `kind:image`.
- ComfyUI v0.49.0 core (no custom node needed) already has: `LoadImage`, `VAEEncode`, `VAEEncodeForInpaint`,
  `SetLatentNoiseMask` (img2img/inpaint), `ReferenceLatent` + `ReferenceMultiLatent` (`comfy_extras/nodes_edit_model.py`),
  `FluxKontextMultiReferenceLatentMethod` (`nodes_flux.py`), `LoraLoader(ModelOnly)`, `ControlNetApplyAdvanced`,
  `CLIPVisionLoader/Encode`, `StyleModelApply` (Redux), `TextEncodeQwenImageEditPlus`.
- **FLUX.2 consumes reference latents natively**: `comfy/model_base.py` class `Flux2` (l.1125) reads
  `reference_latents` into `ref_latents` (l.1145-1164). So **klein (installed) can do multi-reference editing /
  subject reference today**; only an avis builder is missing.
- Custom nodes: only `ComfyUI-GGUF`. Model dirs `loras/ controlnet/ clip_vision/ style_models/ photomaker/
  model_patches/` are empty; no `ipadapter/` dir. Z-Image "omni/edit" hooks exist in core (`model_base.py` l.1603)
  but the installed `z-image-turbo-Q8_0.gguf` is text-to-image only.

| technique | state | needs | fits 1080 Ti 11 GB? |
|---|---|---|---|
| img2img / inpaint (sdxl, klein, zimage) | core nodes | builder only | yes |
| **FLUX.2 klein reference edit, 1-3 refs** | core nodes + installed model | builder only | yes (GGUF Q8, TE offloads) |
| SDXL IP-Adapter Plus-Face | missing | `ComfyUI_IPAdapter_plus` (GPL-3.0) + CLIP-ViT-H (2.5 GB) + ip-adapter-plus-face_sdxl (0.85 GB) | yes, tight beside nothing (SDXL fp32 7.4 GB) |
| SDXL IP-Adapter FaceID PlusV2 | missing | above + faceid model/LoRA (~1.9 GB) + insightface antelopev2 (**non-commercial**) | tight |
| InstantID (SDXL) | missing | node + ip-adapter.bin 1.7 GB + ControlNet 2.5 GB + insightface (**non-commercial**) | over budget at fp32 |
| PuLID-FLUX / Redux | FLUX.1-dev only | 12B model | no |
| per-character LoRA training | none | kohya; Pascal has no fast fp16/bf16 → fp32 | SD1.5 only (~1 h); SDXL/FLUX.2 4B: no |

### 1.2 Real tests (avis serve job API, klein, GPU otherwise idle)
- T1 `vanna_portrait` (klein, 640×640, seed 11) ran **~21 min and never reached sampling**: ComfyUI log stuck at
  `Requested to load Flux2` (after the 7.7 GB qwen_3_4b TE staged), GPU util 0-1 %, host iowait 72 %, load avg 25,
  swap 8 GB used. I cancelled it to give production XTTS back. Cold start, not sampling, dominates on this host.
- T2 (text-only scene, same description) was **cancelled** to keep the shared GPU short; avis unloaded production
  XTTS for T1 (policy: klein ~8.2 GB > free 7.7 GB), advisory fell back to Piper meanwhile.
- A reference-conditioned test is **not possible through the API** (1.1). No output files were produced.

### 1.3 Voices today (advisory sidecar `server/tts/xtts/server.py`, avis facade on 8742)
- One voice per `/synth` request (`voice` field). `conditioning(voice)`: built-in speaker name → precomputed latents
  from `speakers_xtts.pth` (58 speakers; `gpt_cond_latent` (1,32,1024), `speaker_embedding` (1,512,1)); else
  `<voices_dir>/<voice>.wav` → `get_conditioning_latents(ref_wav)` with **defaults**, cached per (path, mtime);
  else `Damien Black`. No `voices/*.wav` exist yet in `data/` or `data-dev/`.
- Request knobs exposed: `speed`, `temperature` (0.65), `repetitionPenalty` (10). Fixed: `top_k`, `top_p`,
  `length_penalty`, all conditioning params, `stream_chunk_size=20`.
- advisory `speech.say({voice})` already accepts a **per-line voice override** (`speech.js` `newLine` →
  `voiceFor(lang, override)`), and `spoken_lines.voice` stores it. The narrator never passes one: it splits the answer
  by size (`narrator/stream.js` `createAnswerSplitter`) and uses the per-language voice (`tts.voiceEn`). Markup
  precedent: `[[quiet]]`, `[[say]]…[[/say]]` (`narrator/normalize.js`).
- ffmpeg here has `rubberband`, `asetrate`, `atempo`, `equalizer`, `aecho`, `chorus`, `vibrato`; no sox.
- Licence: XTTS-v2 weights and built-in speakers are **Coqui CPML (non-commercial)**. Fine for home play.

### 1.4 Storage (branch `storage-sqlite`, `gamestry-wt-storage`)
- `storage.py`: every campaign file is a path routed to a table (`ROUTES`); line files become LINES tables with
  parsed columns (`EXTRA_COLS`); files → DB → files is byte-lossless. `media/index.jsonl` → `media`; `lore/facts.jsonl`
  → `lore_fact`; other `lore/*` → `lore_doc`. Media bytes stay files.
- `lore/store.py`: entities `{id: {name, type, aliases, blades_id}}` (`lady_vanna_strell` → `npcs.lady_vanna_strell`);
  facts with supersession; `SINGLE` attrs already include **`eyes, hair, build, attire, age, voice, pronouns`**.
  lantern_tide has 30 entities, 69 facts, no appearance facts yet; state `npcs` has only `desc`.

## 2. XTTS knobs that shape a voice without the built-ins (I6)
| layer | knob | where | effect |
|---|---|---|---|
| reference | which wavs, how many, clean speech 6-30 s each | `get_conditioning_latents(audio_path=[...])` | several refs: audio concatenated for GPT latent, speaker embeddings **averaged** |
| conditioning | `gpt_cond_len` (6; config 12), `gpt_cond_chunk_len` (6; config 4), `max_ref_length` (30), `sound_norm_refs`, `librosa_trim_db`, `load_sr` | same | longer len + small chunks = steadier prosody; norm/trim = cleaner timbre |
| latent ops | weighted mix of `gpt_cond_latent` (delivery/prosody) and `speaker_embedding` (timbre, re-L2-normalise) across refs; **split mix** (timbre from A, delivery from B); small seeded Gaussian perturbation (σ≈0.01-0.03) for "a cousin of A" | new code, shapes are fixed so mixing is safe | **new voices with no recordings** |
| sampling | `temperature` (0.65-0.85), `top_k` (50), `top_p` (0.85), `repetition_penalty` (2-10), `length_penalty`, `speed` (0.8-1.2), `do_sample`, `enable_text_splitting` | `inference_stream(...)` | lower temp = flatter, steadier; higher = more expressive, more glitches |
| post-fx | `rubberband=pitch=…:formant=preserved` (±2 st safe), `equalizer`, `aecho` (room), `chorus/vibrato` (uncanny), `atempo` | ffmpeg on the PCM stream | age/size/space; formant-preserved pitch keeps it human |
| seed voice | text-described voice from another TTS (e.g. Parler-TTS mini, Apache-2.0, not installed) → clone | offline | "gravelly old dockhand" from words |

**Voice spec** (stored by gamestry, compiled and cached by avis; advisory still just sends `voice: "<id>"`):
```json
{"id": "lt.lady_vanna_strell.v2",
 "refs": [{"speaker": "Claribel Dervla", "w": 0.6}, {"wav": "voices/src/vanna_seed.wav", "w": 0.4}],
 "mix": {"emb": "weighted", "gpt": "weighted", "perturb": {"seed": 7, "sigma": 0.02}},
 "cond": {"gpt_cond_len": 12, "gpt_cond_chunk_len": 4, "max_ref_length": 30, "sound_norm_refs": true},
 "gen": {"temperature": 0.7, "top_k": 50, "top_p": 0.85, "repetition_penalty": 6.0, "speed": 0.95},
 "fx": {"pitch_st": -1.5, "eq": [{"f": 200, "g": 2}], "room": "small"}}
```
Compiled to `<voices_dir>/presets/<id>.pth` `{gpt_cond_latent, speaker_embedding, gen, fx, spec_sha256}`.
`conditioning(voice)` order: built-in → preset → wav → default. `gen` fills only fields the request omitted. Unknown
ids keep today's fallback, so the protocol is unchanged (backwards compatible).

## 3. Recommended design

### 3.1 avis (generic; no game words)
1. **Job params** (images): `init_image` + `denoise` (img2img), `refs: [{image, weight, kind: subject|face|style}]`,
   `mask` (inpaint). Paths must sit under `AVIS_SERVE_OUT_ROOTS` (same check as `out_dir`); `comfy.stage_input`
   copies them into `ComfyUI/input/` under a **content hash name** (today it keys by basename: collisions).
2. **Builders** (`workflows.py`): `flux2_klein` grows optional `LoadImage → ImageScale (≤0.4 MP) → ReferenceMultiLatent`
   on the positive conditioning; `init_image` → `VAEEncode` replaces the empty latent with `denoise<1`. sdxl/zimage get
   img2img only. `weight` maps to ref scale where the model supports it; klein ignores it (document). Unsupported
   `kind` → clear error, listed in `avis models list` as a capability (`"refs": ["subject"]`).
3. **`kind: character`** job: one prompt → N portrait candidates (seeds) or a 3-view sheet (front, ¾, full body) via
   klein reference edit from candidate 1. Returns files; picking is the caller's job.
4. Later, opt-in sets in `models.json`: `ipadapter-sdxl` (node + 3.4 GB), never insightface by default (licence).
5. **Speech facade**: `POST /v1/voices` `{spec}` → compile preset (needs XTTS loaded; queued like speech), `GET /v1/voices`,
   `DELETE /v1/voices/<id>`, `POST /v1/voices/preview`. fx applied in avis on the PCM stream (ffmpeg pipe), so the
   advisory sidecar only needs the preset loader. Preset cache = files; latents load in ms.

### 3.2 advisory core (generic, opt-in, backwards compatible)
1. **Sidecar**: load `presets/*.pth`; accept optional `topK, topP, lengthPenalty` in `/synth`; list presets in `/voices`
   (`preset: true`). Old clients unchanged.
2. **Multi-voice segments**: narrator recognises `[[voice:<id>]]…[[/voice]]` (same family as `[[say]]`), cuts the
   answer splitter at tag boundaries, and calls `speech.say({..., voice})` per segment (the override already exists).
   Ids resolve through a **voice map** setting `tts.voiceMap` `{id: voice}` that a client may set over the service
   route (C2). Renderers strip the tags. No map / no tag = today's behaviour.
3. Pipelining: synthesize segment n+1 while n plays (avoids a first-chunk gap per quote).

### 3.3 gamestry (game knowledge)
1. **Character card = lore entity + current facts + current approved assets** (one model, §4). Appearance facts
   (`hair, eyes, build, attire, age, mark`) compose the identity prompt; `voice` fact holds the voice description.
2. Tools (MCP + `just`): `character card <name>`, `character portrait <name> [--n 4]`, `character approve <asset>`,
   `character voice <name> --spec|--like "<speaker>"|--describe "…"`, `character upload <name> <file>`.
3. `scene_art(prompt, cast=[ids])`: ≤3 cast → klein with their approved references at ~0.25-0.4 MP each,
   prompt = `IMAGE_STYLE + scene + "; " + "<name>: <identity prompt>"` per cast member; >3 or no refs → text only.
4. GM markup: the GM writes `[[voice:lady_vanna_strell]]"Marr does coin."[[/voice]]`; gamestry pushes the voice map
   `{entity id → preset id}` to advisory at session start and when a voice is approved. Narration log stores the
   tagged text verbatim, so `just recall` keeps speaker attribution.

## 4. Unified data model (lore + DB, one source)
- **Key:** lore entity id (`lady_vanna_strell`); state npcs/characters link through `blades_id`; PCs get entities too.
- **Descriptive facts** stay `lore/facts.jsonl` (`lore_fact` table), with supersession and retcons for free.
- **Assets:** new append-only `lore/assets.jsonl` → new LINES route `character_asset` with `EXTRA_COLS`
  `aid, entity, kind, version, status, file, sha256, job_id`. Row JSON:
  `{aid, entity, kind: portrait|reference|sheet|voice|voice_spec|lora|leitmotif, version, status: draft|approved|retired,
  file (relative to campaign media/), sha256, params {prompt, model, seed, refs, spec}, job_id, ts, supersedes}`.
  Current = latest `approved` per (entity, kind). Files: `media/characters/<entity>/<kind>-v<n>.<ext>`.
- **FileStorage** = the jsonl + media files (git-diffable); **SqliteStorage** = same rows, queryable; export/import
  lossless by construction (same routing as `media`). No front-matter files needed: the lore here is JSON/JSONL.
- `media/index.jsonl` keeps job records; an asset row references its `job_id`.

## 5. Phases
| phase | scope | repo |
|---|---|---|
| P0 | appearance facts for main cast; card view (`character card`) | gamestry |
| P1 | avis `init_image/denoise/refs` + klein `ReferenceMultiLatent`, hash staging, tests with dry-run graphs | avis |
| P2 | portraits + approve flow + `character_asset` route; scene_art with cast | gamestry |
| P3 | sidecar presets + extra sampling knobs; avis `/v1/voices` compile + fx | advisory, avis |
| P4 | `[[voice:…]]` segments + voice map + pipelining | advisory, gamestry |
| P5 | leitmotifs; optional IP-Adapter set; LoRA via cloud only | avis, gamestry |

## 6. Music (brief)
- No reference-audio conditioning in sa3. A **leitmotif** asset = prompt fragment (instrument, mode, tempo:
  "solo cello, D minor, slow waltz, 70 bpm") + seed. Scene music prompt = scene mood + lead NPC's motif. Same seed +
  fragment gives a recognisable colour, not a melody. ACE-Step audio2audio/repaint could vary a stored motif clip;
  worth one experiment, not a phase.

## 7. Measurements
- T1 klein portrait 640×640: cancelled after ~21 min in model load (disk-bound; see 1.2). Reference numbers from
  avis docs: klein ~3.4 min / 1024×768 (models.json), SDXL 768×512 193 s per job incl. start (serve.md).
- Consequence: avis starts ComfyUI per job and loads weights from disk each time. For character work (portrait
  candidates, sheets, cast scenes) **batch several images into one ComfyUI session** (`comfy.run` already accepts a
  job list) or keep ComfyUI warm between queued image jobs; otherwise load time swamps the ref overhead.

## 8. Risks
- klein-4B distilled identity hold is weaker than IP-Adapter FaceID; expect "same costume, similar face". Mitigate
  with strong appearance prompts + approved reference + retake.
- Refs add tokens: one 0.4 MP ref ≈ +1600 tokens to a 768×512 image's 1536 → ~2-3× step time; 3 refs ~4-6×.
- Every image job unloads production XTTS (klein 8.2 GB, sdxl 7.4 GB vs ~7.7 GB free): speech drops to Piper for the
  job. More character images = more Piper time. Smaller sizes, batching at scene start, or a second GPU.
- Latent mixing can produce muddy/unstable voices; keep weights ≥0.2, preview before approve.
- Short quoted lines (<1 s) in XTTS often glitch; merge tiny segments into the narrator voice or pad.
- insightface-based methods: non-commercial weights; GPL node. Keep out of the default install.

## 9. Open questions
1. Approve flow in the book UI (thumbnail picker) or `just` only for now?
2. PCs: player-uploaded portrait allowed (img2img to house style) or generated only?
3. Voice per NPC for every minor NPC, or a pool of ~8 stock presets assigned by type?
4. Should narration (non-quoted) use a fixed narrator preset distinct from advisory's default?
