<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/logo-dark.svg">
    <img alt="AutoClip Studio" src="docs/logo-light.svg" width="440">
  </picture>
</h1>

<p align="center">
  <a href="https://autoclip-connect.thihodev.workers.dev"><b>Website</b></a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="docs/API.md">API</a> ·
  <a href="CHANGELOG.md">Changelog</a> ·
  <a href="CONTRIBUTING.md">Contributing</a> ·
  <a href="LICENSE">MIT</a>
</p>

<p align="center">
  <a href="https://github.com/openyard-cloud/autoclip-studio/stargazers"><img alt="GitHub stars" src="https://img.shields.io/github/stars/openyard-cloud/autoclip-studio?style=flat&logo=github"></a>
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/github/license/openyard-cloud/autoclip-studio?style=flat"></a>
  <a href="https://github.com/openyard-cloud/autoclip-studio/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/openyard-cloud/autoclip-studio/actions/workflows/ci.yml/badge.svg?branch=main"></a>
  <a href="https://openyard.cloud/p/autoclip-studio#check"><img alt="OpenYard code check" src="https://openyard.cloud/badge/autoclip-studio.svg"></a>
</p>

<p align="center">
  <a href="https://autoclip-connect.thihodev.workers.dev/#made"><img src="website/public/media/made/autoclip-demo-preview.gif" alt="AutoClip Studio's demo, made by AutoClip from its own GitHub repo: turn any GitHub repo into a finished short video" width="288"></a>
</p>
<p align="center"><sub>Made by AutoClip from its own GitHub repo — a 29-second Short, one Claude Motion run on Opus 5.5: 19 minutes and 29.2M tokens, almost all of them cache reads (about $21 at API prices).<br><a href="https://autoclip-connect.thihodev.workers.dev/#made">Watch it with sound</a> · <a href="#made-with-autoclip">more videos made with AutoClip</a></sub></p>

**Open-source studio that turns a topic, a website or a GitHub repo into a finished short video — planned with you, then written, voiced, designed and animated by Claude and edited by you. Paste a TikTok or YouTube link and it makes yours in the same format; turn the videos you like into templates for a whole series, made from a sheet of episodes. A web UI for everything.**

Make YouTube Shorts, TikToks, Facebook Reels or 16:9 YouTube videos; approve the idea — title, hook and scene list — before anything is made; learn the format of a video you like from its link; review them frame by frame; let Claude apply your comments; change any text, image, caption, font or color yourself, checked for layout and readability before each render; save a video as a template — or start from one in the gallery — and make the next episodes from a list or a sheet (a row per episode, a column per text, number and image), in minutes and without designing again; share a template as a file; make the same video in the other formats (9:16, 16:9, 1:1) without making it again; dub it into another language — voice, captions and on-screen texts — without remaking the picture; export the video — or its layers for CapCut, Premiere and DaVinci — with a caption, hashtags and a cover. It runs on your own computer and uses your own Claude account (subscription or API key). No `.env`, no Docker: every connection is made from the UI.

<p align="center">
  <img src="website/public/shots/composer.webp" alt="Describe the video: topic, engine, format, video type, style and sound" width="49%">
  <img src="website/public/shots/review.webp" alt="Review: comments pinned to frames, applied by Claude" width="49%">
</p>
<p align="center">
  <img src="website/public/shots/design.webp" alt="The Design tab: the animated video plays live; click a text, an image or a caption to change it" width="49%">
  <img src="website/public/shots/templates.webp" alt="A template: what changes in each episode, new episodes typed one per line" width="49%">
</p>
<p align="center">
  <img src="website/public/shots/sheet.webp" alt="A sheet of episodes: one row per planet, its texts, numbers and picture matched to the template's columns" width="49%">
  <img src="website/public/shots/gallery.webp" alt="The template gallery: Planet facts, with its columns and a Use this template button" width="49%">
</p>
<p align="center">
  <img src="website/public/shots/plan.webp" alt="The idea to approve: title, what it's about, opening line and scenes, all editable" width="49%">
  <img src="website/public/shots/reference.webp" alt="Learned from a video: the format Claude wrote down from a TikTok, beat by beat" width="49%">
</p>
<p align="center">
  <img src="website/public/shots/formats.webp" alt="Other formats: the same video made in 16:9 and 1:1 as versions, each with its own download" width="98%">
  <img src="website/public/shots/dub.webp" alt="Dub: a Vietnamese video dubbed into English and Thai as versions, with the language, the voice and the caption written in English" width="98%">
</p>
<p align="center"><sub>Describe it · approve the idea · review it frame by frame · change it yourself · make the series from a sheet · get every format · dub it — see the <a href="https://autoclip-connect.thihodev.workers.dev">website</a> for a tour.</sub></p>

```
 topic · website · GitHub repo · your files · a video you like (TikTok/YouTube link or file)
        │
        ▼
 plan first (optional): title · hook · scenes ─► you edit and approve
        │
        ▼
 Claude (Agent SDK) ── video type (structure) + visual style (look) + brand kit + hook
        │
        ├─ Claude Motion: designs and animates every scene as code (HyperFrames)   ~10–20 min
        └─ Quick: voice-over + word captions over stock clips or animated backgrounds  ~1 min
        │
        ▼
 voice (ElevenLabs / free edge-tts) · music bed (ducked) · sound effects · captions
        │
        ▼
 review: comment on a moment, a range or a spot ─► Claude applies the round ─► next version
        │
        ▼
 design (Motion, live: texts · images · captions · fonts · colors · pauses, quality check) · timeline editor ─► other formats: 9:16 · 16:9 · 1:1 · dubs in other languages ─► export: MP4 · layers (CapCut, Premiere, DaVinci) · caption · cover
        │
        ▼
 save as template (or pick one in the gallery) ─► next episodes, one per line or one row of a sheet each: new words, numbers,
 images, voice and captions in the same design (~3 min, no design run; no Claude call when the sheet has the narration) ─► checked ─► ready
```

## Made with AutoClip

Every video here was made with AutoClip itself; the time and tokens are from the app's Usage page (Claude Code login on a plan, so no money was charged per token; the dollar figure is what the same tokens cost on the API). Watch them on the [website](https://autoclip-connect.thihodev.workers.dev/#made).

| Video | What it is | Settings | What it took |
|---|---|---|---|
| [The demo](website/public/media/made/autoclip-demo.mp4) | Claude Motion, 9:16, 29 s, from this repo | Plan first · any type, Claude's look · free edge-tts voice · composed music | 19 min, 29.2M tokens on Opus 5.5 (27.4M cache reads) ≈ $21 |
| [Before / after review](website/public/media/made/review-before-after.mp4) | One review round: 3 comments pinned to frames | Opus 5.5, high | 3 min 48 s, 5.8M tokens ≈ $2.30 |
| [16:9 version](website/public/media/made/autoclip-demo-16x9.mp4) | Other formats, fitted without re-layout | 16:9 | No Claude call, ~2½ min render |
| [Vietnamese dub](website/public/media/made/autoclip-demo-vi.mp4) | Dub: narration, on-screen texts, captions | Free Vietnamese voice | 2 Haiku 5.5 calls, 14K tokens, under $0.01 |
| [3 animal myths, busted](website/public/media/made/animal-myths.mp4) | Claude Motion, 9:16, 31 s, video type Myth vs fact | Plan first · style Pop Zine · free edge-tts voice · composed music | 21 min, 31.8M tokens on Opus 5.5 (30.9M cache reads) ≈ $14 |

To make one again, use the same settings in the composer; a Claude Motion video you like becomes a reusable design with **Save as template**.

## Quick start

```bash
git clone https://github.com/openyard-cloud/autoclip-studio.git && cd autoclip-studio
./start.sh          # Windows: start.cmd
```

The first run creates `.venv`, installs dependencies (with [uv](https://github.com/astral-sh/uv) when available, otherwise pip) and opens http://localhost:8000. After `git pull`, run `./start.sh` again — it reinstalls only when `requirements.txt` changed. Use `./start.sh --no-browser` on a server.

**Requirements:** Python 3.11+. For the Claude Motion engine also Node.js 22+ and FFmpeg (installed from the UI in one click: HyperFrames, its Chrome and the HyperFrames skills AutoClip bundles).

Then open **Connections** and connect Claude — the only required step.

## Updating

When a new version is out, a notice at the top of the app says what's new. To update, stop AutoClip (Ctrl+C) and, in its folder, run:

```bash
git pull
./start.sh          # Windows: start.cmd
```

Your videos and settings in `data/` stay as they are. What changed in each version is in [CHANGELOG.md](CHANGELOG.md) and on the [Releases](https://github.com/openyard-cloud/autoclip-studio/releases) page; the version you have is shown at the bottom of the sidebar and on the Connections page.

**How the check works.** At most once a day, while the app is open, AutoClip asks GitHub's public API for this repository's latest release (`api.github.com/repos/openyard-cloud/autoclip-studio/releases`). It's a plain request without your GitHub token, and nothing about you or your videos is sent. The answer and the time are kept in `data/update-check.json`, so restarting doesn't ask again. Drafts and pre-releases are ignored. Offline, or GitHub slow? It gives up after 5 seconds, says nothing and tries again the next day. Closing the notice hides it until the next version. To turn the check off, open **Connections → Updates** and untick *Tell me when a new version is out*.

## Connections

Connections is a short list; click a row for its settings.

| Connection | Required | What it gives you |
|---|---|---|
| **Claude** | yes | Sign in with Claude here (a separate login stored in `data/claude/`), use this computer's Claude Code login, or an Anthropic API key. Several can be saved and switched without signing in again. The app never picks an account by itself. |
| Claude Motion | | One-click install of [HyperFrames](https://github.com/heygen-com/hyperframes) for the motion engine. |
| Voice-over | | An [ElevenLabs](https://elevenlabs.io) key for natural voices in 70+ languages (incl. Vietnamese). Without it, free Microsoft voices (edge-tts). The key needs *Text to Speech* and *Voices → Read*. |
| Voice on this computer | | Optional, Vietnamese, Apple Silicon / Linux / Windows: [F5-TTS](https://github.com/SWivid/F5-TTS) with the [Vietnamese model](https://huggingface.co/hynt/F5-TTS-Vietnamese-ViVoice) reads every line in the voice of a 3–12 s clip you give — one voice for a whole series, no character limits, nothing sent online. One click installs Python 3.12, PyTorch, F5-TTS and the model into `data/localvoice/` (about 8 GB downloaded once). The model is **non-commercial** (CC BY-NC-SA 4.0): not for monetized videos; clone a voice only with its owner's consent. |
| Music & sound effects | | What *Automatic* music does (Claude composes it, a library or free track, ElevenLabs, or none), a music library (upload, generate with ElevenLabs Music, found or composed tracks) and AutoClip's built-in sound effects. |
| Stock footage | | A free [Pixabay](https://pixabay.com/api/docs/) key (or an existing Pexels key) for real clips in Quick videos. Without it, animated backgrounds in your brand colors. |
| GitHub | | A fine-grained token with read-only *Contents* to use private repositories. Public repos work without it. |

> ⚠️ Use a Claude subscription for **yourself only**. Agent SDK usage on subscription plans draws from your plan's monthly Agent SDK credit; for multi-user setups each person connects their own account or uses an API key. See the [authentication docs](https://code.claude.com/docs/en/authentication). Web sign-in drives `claude auth login` in a pseudo-terminal (macOS and Linux; on Windows use this computer's login or an API key).

## Making a video

In **Studio**, describe the video and choose:

- **Source** (optional): context files (articles, notes, docs, transcripts — TXT, MD, PDF, DOCX, HTML, CSV, JSON, SRT/VTT), a **GitHub repository** (Claude reads its description, README and latest release; the topic can stay empty), or a **website** named in the topic (Claude reads the site and builds a brand kit from it).
- **Engine**: Claude Motion (default) or Quick — see below.
- **Video type** — the structure (hook, beats, pacing, ending), from 11 playbooks: AutoClip's *Top N list*, *Myth vs fact*, *Story / case study*, and [FrameJam](https://github.com/moritzkremb/framejam)'s faceless ones (*Explainer, How-to, Math animation, Motion showreel, Product launch, Launch teaser, Timeline, YouTube intro*).
- **Like this video** — a reference video you've had Claude study (see below): same format, your content.
- **Visual style** (Claude Motion) — the look, from a gallery of 43: 30 FrameJam styles (palette, fonts, easing, transitions, text animations, pacing, with posters) and the 13 HyperFrames frame presets.
- **Hook**: *Suggest hooks* gives 3 opening lines from different angles; pick one, and optionally make a **B version** with another hook to compare.
- **Brand kit**, language, format (9:16, 16:9, 1:1), length, tone, voice (with ▶ preview — ElevenLabs voices when connected — or *no voice-over*: captions timed to reading speed, music turned up), **background music** and **sound effects**. *Automatic* music fits the video: the brand kit's music if it has some, else — by default — **Claude composes an original instrumental score for the video**, timed to its scenes, as [Tone.js](https://tonejs.github.io) code that AutoClip renders on your computer in Claude Motion's headless browser (no samples, licenses or credits; Claude Motion composes inside its run and checks each render's loudness and spectrogram, Quick uses one small extra Claude call). Connections → Music can instead use a library track with the mood Claude names, else an instrumental CC0 / CC BY track found on [Openverse](https://openverse.org) (no key; its credit goes into the caption), or generate one with ElevenLabs.
- **Model & effort** for this video (a Claude-style menu next to *Create video*).

The composer remembers its choices for the next video.

## Engines

| | Claude Motion (default) | Quick |
|---|---|---|
| How | A Claude agent runs HyperFrames' `faceless-explainer` workflow: storyboard and script, voice-over, one sub-agent designs and animates each scene (HTML + GSAP, with GreenSock's official GSAP skills for SplitText, DrawSVG, MorphSVG…), visual QA on every frame, render | Claude writes the scenes; voice-over and word-by-word captions over stock clips, brand b-roll or animated backgrounds; ffmpeg |
| Time | ~10–20 min | ~1 min |
| Sound | Music bed + sound-effect cues placed by the agent | Music bed + a whoosh on every cut |
| Editing | Review comments and instructions; Claude re-animates only what you point at | Scene-by-scene editor, footage swap, caption styles, AI edits |

Claude Motion is token-heavy. Quality comes first — the orchestrator and the scene designers run on Opus at high effort by default (both configurable in Connections → Claude, e.g. Sonnet designers to spend about half) — and it is built not to waste: it never idles waiting for sub-agents, keeps its context small and only gets the tools it needs. The usage page shows what each video used.

The HyperFrames skills the agent works with (`faceless-explainer` and the skills it reads) come with AutoClip, from the HyperFrames release it pins (0.8.159): HyperFrames has since retired them ([heygen-com/hyperframes#5651](https://github.com/heygen-com/hyperframes/pull/5651)), and its own skill installer always fetches the newest ones. The install copies them into `data/hyperframes/`, never into your global agent folders (`~/.claude/skills`, …), and the agent runs with a command allow/deny policy, file writes limited to its project folder and no web access.

## Review and edit

Open a video's **AI & review** tab: the player gets a full-width filmstrip split by scene.

- Pause and type to comment on **the current moment**, drag across the filmstrip for **a range**, click the video to pin **a spot**, or comment on the **whole video**. Comments show on the video as it plays past them.
- **Apply with Claude** sends the round as one edit — each comment with its scene number and time, and for Claude Motion the frame with the spot marked. Claude changes only those places and renders the next version.
- **Music** changes only the music of a finished video: say what to change ("more dramatic, a slower start, a big hit when the answer appears") and Claude rewrites the score in one small call, or just move the volume. The voice and sound effects stay; a Claude Motion video keeps its picture byte for byte — AutoClip remixes the audio from the project's clips onto it with ffmpeg in seconds, nothing is re-rendered — and a Quick video re-renders its timeline.
- Keys: `Space` play/pause, `←/→` one frame, `Shift+←/→` one second, `C` comment.

The **Scenes** and **Style** tabs (Quick engine) edit text, footage, captions, voice and brand elements by hand. Every render is kept as a version you can preview.

The **Design** tab (Claude Motion) edits the video Claude built directly, without running Claude again. The HyperFrames composition plays live in the browser, and you click what you want to change:

- **Texts** — retype them; a text that no longer fits (off the video, out of its box, under TikTok's buttons) is flagged at once with a **Fit** button that sizes it back.
- **Images and videos** — replace them with your own (as before, fill, or fit inside), once or everywhere the file is used, e.g. a logo. A picture smaller than its place is flagged before it goes in, since it would look soft.
- **Captions** — fix their wording; the word timing is kept (or shared out again when the word count changes).
- **Fonts** — swap a font for one of 24 Google Fonts that all cover Vietnamese; the preview flags letters the current font doesn't have, and the new font's weight is matched to how thick the old one looked.
- **Colors** — swap one everywhere, captions included. **Pauses** — add up to 5 s after a scene's narration; everything after it moves along.

Changes show at once, with undo (⌘Z) and **Discard**. **Render new version** first runs HyperFrames' check (layout, contrast, errors) and lists only the problems your changes brought in — compared with the same check on the version you started from — then renders with HyperFrames (about 3 seconds per second of video on a laptop, no Claude usage). Texts drawn by scripts (counters, for example), the narration and the layout still go through Claude in **AI & review**.

The **Edit** tab is a CapCut-style timeline that works on any version, Claude Motion videos included: split (S), trim by dragging a clip's edges, reorder by dragging, delete, duplicate, speed (0.5–3×) and volume per clip, looks (Vivid, Warm, Faded, Film, Mono, Noir) with brightness, contrast and saturation; titles you drag into place on the video with size, color, outline/box/shadow and fade/pop/slide/typewriter animations; a music track from your library with volume and fades; undo/redo (⌘Z). The preview plays it live, the edit autosaves, and **Export** renders it with ffmpeg as a new version — the original is kept.

To finish a video in another editor, **Export → Layers for editing** makes a ZIP that CapCut, Premiere, DaVinci Resolve and Final Cut all import: each scene as its own clip without captions, the captions (and logo) on a transparent ProRes 4444 layer, voice / music / SFX as separate WAVs, the captions as SRT, and a `timeline.fcpxml` with everything in place (Claude Motion adds the whole video without captions). Quick videos are rebuilt in seconds; Claude Motion videos are re-rendered from their HyperFrames project, one composition per layer, in a few minutes — no Claude needed.

## Export

The **Export** tab works on the version you pick at its top (the one the player shows; the latest by default):

- **Download** that version (and the chosen cover); on a phone, *Share* hands the file to any app.
- **Layers for editing** — the ZIP described above, for CapCut, Premiere, DaVinci Resolve and Final Cut. Layers are always made from the latest version made by Claude or the Design tab (the project's sources describe that one), and the tab says which; a copy in another format or a dub (see below) has its own layers and covers.
- **Caption & hashtags** — Claude writes the title, caption, hashtags and keywords from what the video actually says; edit, save and copy them when you post.
- **Cover image** — three covers from different moments with big text in the brand's font and accent color; pick one to download.

## Other formats: 9:16, 16:9 and 1:1 from one video

**Other formats** (in the Export tab, or the button at the top of a video) makes a finished video in the other shapes — vertical 9:16 for Shorts, TikTok and Reels, 16:9 for YouTube, square 1:1 for feed posts — without making it again: the words, voice, music, captions and timing stay as they are. Pick one or both; each becomes a version next to the one it came from (*v3 · 16:9*), which downloads on its own and has its own cover and layers. The project's own version doesn't change, so review, Design and Edit keep working on it.

- **Quick** renders the timeline again at the new size, in about a minute per format and without Claude. Each background clip is reframed around what matters in it — the part of the picture whose edges and colors stand out (a person, a product), else the centre — so a 16:9 clip cut down to 9:16 keeps its subject.
- **Claude Motion** lays the HyperFrames project out for the new canvas, then renders it with HyperFrames (a few minutes per format). Each scene is first fitted whole into the new frame — scaled and centred, its own background continuing around it — and the canvas, captions and slide transitions follow the new size; no Claude. Before anything runs, AutoClip lists the scenes that wouldn't read well that way: text that would end up too small, or a frame left mostly empty (a tall 9:16 scene in a wide 16:9 frame covers only a third of it). Tick **Let Claude lay out these scenes** to give each of them to Claude in one small call (the scene's HTML in, layout CSS out — texts, animation and timing untouched); the number of calls is shown before you start, and nothing is sent to Claude without that tick. HyperFrames' check then compares the new layout with the original video: a scene whose layout brought in problems (cut off, overlapping, covered) goes back to the fitted one, and the problems that remain are listed on the version.

## Dub a video into another language

**Dub** (in the Export tab, or the button at the top of a video) makes a finished video in another language — English, Vietnamese, Spanish, Portuguese, French, German, Italian, Indonesian, Thai, Japanese, Korean, Chinese or Hindi — without remaking the picture. Pick the language and a voice (your ElevenLabs voices when connected, else the free Microsoft voices, or your voice on this computer for Vietnamese) and ▶ listen to it first. Each language becomes a version next to the one it came from (*v1 · EN*), which downloads on its own and has its own cover, layers and caption.

- **Two small Claude calls per dub**, on the lightest model (Haiku) at low effort: one translates the narration and every on-screen text together, asked to keep the tone and about the same spoken length so the timing holds; the other writes the title, caption and hashtags in the new language (the Export tab shows them when the dub is on screen).
- **The voice** is recorded scene by scene. Music and sound effects stay as they are, and the captions are timed again from the new voice.
- **Quick** renders the timeline again with the new words, over the same clips — each scene lasts as long as its new line (about a minute).
- **Claude Motion** keeps the picture: no Claude run, no redesign. A line that runs longer than its scene is read a little faster (at most 10%), then the scene is held longer with the Design tab's pause — everything after it moves on, and no word is ever cut. The translated on-screen texts go in the Design tab's way, then HyperFrames' check compares the dub with the original: a translated text that now runs off the video or out of its box is made smaller like **Fit** does (by how much longer it got, never below a readable size) and checked again, and only problems the new texts brought in are listed on the version. Then HyperFrames renders it (a few minutes).
- **Fonts**: a font without the language's letters (Thai, Japanese, Korean, Chinese, Hindi) is swapped for a Google font that has them (Noto Sans Thai, Noto Sans JP…), and the activity says which. Quick's captions use that font too, downloaded once into the data folder.

AutoClip doesn't connect to social networks or post for you: it focuses on making and editing the video, and you post it wherever you like.

## Learn from someone else's video

**Templates → Learn from a video**: paste a link (TikTok, YouTube, Instagram, Facebook… via [yt-dlp](https://github.com/yt-dlp/yt-dlp)) or upload a file. AutoClip measures it — length, every hard cut, the main colors, how much the picture moves each second, and its sound as a spectrogram — takes a frame per shot (and every few seconds when it has few cuts) plus strips of frames 0.2 s apart where it moves most, and Claude reads them once to describe its format: structure beat by beat, hook, pacing, colors, type, layout, motion and captions, whether anyone speaks and what the music is like, a recipe, and what belongs to the creator and must not be copied. Its captions and the track name are used when the site has them; speech isn't transcribed. You can correct the voice and music in the reference.

Pick it in the composer under **Like this video**: the new video follows the same structure, rhythm, look and motion with your own content (Claude Motion also sees the frames and motion strips; Quick gets the structure). When nobody speaks in it, the voice switches to **No voice-over**, and *Automatic* music prefers a library track whose mood matches. Its footage, characters, logos, words and music are never copied, and a brand kit or chosen style wins over its look. Tick **Save it as a template when it's ready** to turn the result into a template for the series. Some sites block downloads; upload the file then.

## Plan first, then make

With **Plan the idea first** on (the default), *Create video* doesn't start anything: Claude proposes the idea — a title, what it's about, the opening line and the video scene by scene (one small call). Edit any of it, ask for **another idea**, and **approve** it; only then is the video made, from the approved plan.

Inside a **project**, **Next in this project** asks Claude what the series should cover next, knowing the videos and ideas the project already has (and its instructions, brand and source files) — e.g. a project of badminton rules gets the next rule, not one it has done. Ideas wait on the project's board until you review one and approve it, or dismiss it. Videos can be moved into or out of a project from their page or card.

## Build a channel around a topic

**New channel** (next to *New project* in Studio): give a topic, the language, YouTube and/or TikTok and one or more formats — e.g. long 16:9 videos for YouTube and 9:16 shorts for TikTok: Claude then plans a length for each format, every idea carries its format, and a video made from it uses that format and length. Optionally paste up to 3 channels already in the niche: AutoClip lists their latest videos with yt-dlp — titles and views only, nothing is downloaded and no Claude is used — so Claude can see what does best there and find the gap.

Claude then plans the channel in one call: three name options and @handles to look for, a tagline, who it's for and why they'd follow it, 3–5 **content pillars** (recurring kinds of video), when to post, the YouTube description and TikTok bio, hashtags, colors, instructions for every video, what it learned from the other channels, and the first videos. Change any of it, ask for **another plan**, and **create the channel**: AutoClip makes a brand kit (voice, audience, call to action, colors), a project with those instructions, and puts the first videos on its idea board, each tagged with its pillar.

The project's **Channel** card has the profile picture (800×800, safe inside the round crop) and the YouTube banner (2560×1440, the words inside the area every device shows) in three looks, drawn from the brand kit on your computer without Claude — change the kit's colors, font or logo and **Redraw**. The bios and hashtags are there to edit and copy, with the channels it learned from and their most viewed videos (**Learn its format** studies one, as in *Learn from a video*). **Next in this project** rotates between the pillars. AutoClip still doesn't sign in to YouTube or TikTok: you create the accounts and post.

Don't know which channel to make yet? **Discover niches**: say what interests you (e.g. *personal finance*). Claude picks 3 English searches (one small call); AutoClip searches YouTube for them, sorted by views and by relevance, and reads the 8 channels that come up most — followers, median views and their best videos. Channels whose median views are a large share of their followers (shown as ×0.2 and up) are the sign a format travels now. Claude then picks out the directions that work — the format, the evidence from those numbers, how a new channel can stand out, how well it suits AI-made videos and the risks — and **Build this channel** opens *New channel* with that topic and those channels to learn from. The last discovery is kept.

## Series episodes and long videos

Turn on **Its videos are episodes of a series** in a project's settings (channels have it on). Each new video is then the next numbered episode, not an ad: it opens on the episode's question with no greeting, its title starts with the episode number (*Tập 3: …*), it knows the earlier episodes (their titles and summaries) so it doesn't repeat or contradict them, it pays off its question, and it ends by teasing the next idea on the board, with at most a short invitation to follow — no sales pitch. The first episode's voice, speed, visual style and music are kept for the next ones.

Videos can be up to **20 minutes** (5, 10, 15 or 20 in the composer). Quick is the sensible engine for them; Claude Motion can make them too, but it designs every scene with an agent — a 10-minute video is about 75 scenes, roughly ten times the Claude usage of a 1-minute one and several hours — so AutoClip asks before it starts. A long Quick video is written in one call with a scene every ~8 seconds, grouped into chapters: each chapter opens with a title card, and the chapter times (`0:00 …`) are added to the description for YouTube. Composed music becomes a two-minute bed that loops.

## Templates: design once, make a series

Claude designs a video once; **Save as template** turns it into a format for a series. Claude reads the scenes once (one small call) and marks each one:

- **Fixed** — the same in every episode (brand intro, call to action): visuals, texts and narration are kept.
- **Fill in** — the content is in the texts: an episode gets new texts and narration in the same design.
- **Redraw** — the illustration belongs to the topic (a drawn brain for "your brain").

Then pick it from **Templates** in the sidebar or from **Start from a template** above the Studio composer (a topic typed there becomes its next episode), and type what the next episodes are about, one per line (or paste a list). Episodes keep the template's language and voice. For each one Claude writes the narration and the on-screen texts, sized to the template's slots (one small call); the voice is recorded and the workflow's own scripts re-time the video — captions, assembly and transitions — without an agent run. With **Redraw for each topic** (the default when a template has such scenes) Claude Motion redraws only those scenes in the template's style; **Keep the illustrations** skips it. Every episode is checked with HyperFrames before it is ready, against the same check run once on the template, so only problems the new content brought in are reported (in the video's page and its Design tab). On a laptop a 30-second episode takes about 3 minutes without redrawing, about 13 when Claude Motion redraws four scenes.

A **project** can have a series template (Project settings → Series template, or when saving the template): its composer and its approved ideas then make episodes of it, with the project's instructions.

Episodes are ordinary videos: edit them in the Design tab, ask Claude for changes, export them, or save one as a new template.

### A sheet of episodes

For series made of data — a top 10, price comparisons, fixtures, one planet a day — switch **New episodes** to **Sheet**. A template has named **columns**, one for each part that changes: every on-screen text of its Fill in scenes (a text or a **number**), every image that changes, each scene's narration, the subject of a Redraw scene, and **Topic** (what the episode is about, also its title). Rename them to match your own header row (**Rename**), or download an **empty sheet** with them as its header.

- **Paste** cells from Google Sheets or Excel (tab-separated, cells with line breaks and quotes included) or **upload a CSV** (comma or semicolon, UTF-8 with or without a BOM). The first row names the columns; they are matched to the template's by name, ignoring accents, case and spaces (*Tên món* = *ten mon*), and you can change any match. A text or narration column your sheet leaves out is written by Claude, and an image left out stays as in the template, so a single column with no matching name is a plain list of topics — the one-line-per-episode list is a sheet with one column.
- **Image cells** take a link (downloaded into the data folder: PNG, JPEG, WebP or GIF, at most 20 MB and 40 megapixels; links to this computer or the local network are refused) or the name of an image you add with **Add images**. An image column can replace the picture everywhere it appears in the template. The picture fills its place (*cover*).
- **Every row is checked** before anything is made: an empty cell in a text column, a number that isn't one, a text longer than its slot (flagged with **Fit**, which puts in the text cut to fit), a narration much longer or shorter than the scene, an image too small for its place (it would look soft) or one that can't be used. Errors stop the batch; warnings don't.
- **Preview row 1** (or any row) puts its texts and images into a copy of the template and runs the HyperFrames layout and readability check, against the template's own check — in about a minute, without recording a voice or rendering — and plays it in the preview player.
- **Make N videos**: one episode per row, through the same pipeline as above, with progress on each row. A row made before can be **made again** (a new version of the same video, with the cells as they are now).

**Claude usage:** a row whose texts and narrations are all in the sheet needs **no Claude call** — its texts, images and narration go straight into the episode. A row with a narration or a text left out gets the same one small call as a typed episode (one more only when its first answer doesn't fit), told to keep what the sheet gives word for word. Redraw for each topic still runs Claude Motion for those scenes.

### Share a template, or start from the gallery

**Export** on a template saves a `.autoclip-template` file: a zip with a manifest (format version, AutoClip version, licence, credit, link), the template (scenes, slots, sheet columns and its quality check), its HyperFrames project (frames, the voice of its fixed scenes, images, fonts) and a preview. Your brand kit, music library, videos, the first video's brief and its context files are left out. **Templates → Import** opens one, with no Claude call. Imports are checked first: size limits (also while unpacking, so a zip bomb is stopped), paths that must stay inside the folder it unpacks into, no links, only the file types a template uses, and a template that must match its project. A template is HTML and JavaScript that HyperFrames runs in its own Chrome, so import files from people you trust.

**Templates → Gallery** lists the templates bundled in [`examples/templates/`](examples/templates) — each a `.autoclip-template` with a small poster — and **Use this template** adds a copy to yours. The first one, *Planet facts*, was built without Claude from a hand-written HyperFrames project; [`examples/planets.csv`](examples/planets.csv) and the pictures in [`examples/planets/`](examples/planets) make five episodes of it with no Claude call. To share yours, export it and open a pull request that adds the file and a poster (see [CONTRIBUTING.md](CONTRIBUTING.md)).

## Brand kits

A brand kit is a design system for videos: description, voice and tone, audience, call to action, knowledge files, colors, caption style, font, logo, intro/outro, music and a b-roll library. Claude follows it when writing and designing; the renderer applies its assets.

- **Import from a website** — headless Chrome captures the site; Claude picks colors, fonts, logo, copy and real product images.
- **Import from GitHub** — uses `autoclip.brand.json` when the repo has one ([example](examples/autoclip.brand.json)); otherwise Claude reads the README, styles and design tokens. Pick the repository and branch from menus; *Sync* re-imports.

## Also included

- **Projects** — group videos per product or channel with a shared website, brand kit, instructions and context files; a **channel** adds its plan, pillars, bios and profile art.
- **Ideas** — topic suggestions for a niche, each with a hook. **Autopilot** — every N hours: ideas → videos, waiting in Studio for you.
- **Live view** — what Claude is doing right now, with the latest frame it looked at; a corner dock tracks running videos.
- **Usage** — on a Claude plan: the 5-hour session and weekly limits (as `/usage` in Claude Code shows them) plus tokens and time; with an API key: what you pay. Each video shows its own usage.
- **Complete deletes** — deleting a video stops its job and removes every file it owns; leftovers from older versions can be reviewed and removed.
- **English and Vietnamese UI**, light and dark themes.

## Configuration and safety

Everything lives in `data/` (`autoclip.db` for settings and projects, renders, brand kits, music, and `update-check.json`, the last [update check](#updating)). Optional environment variables (or a `.env` file): `HOST`, `PORT`, `DATA_DIR`.

> The app has no login of its own. Keep it on `127.0.0.1` (the default) or put it behind your own authentication before exposing it.

## Project layout

| Path | What's there |
|---|---|
| `app/main.py` | FastAPI routes ([API reference](docs/API.md)) |
| `app/pipeline.py` | Video jobs: create, render versions, AI edits, review rounds, design and timeline edits, layers, autopilot |
| `app/claude.py` · `app/usage.py` | Claude via the Agent SDK (scripts, ideas, edits, hooks, post copy, sign-in) · usage metering and plan limits |
| `app/motion.py` | Claude Motion engine (HyperFrames agent, voice-over tool, rules) |
| `app/render.py` · `app/tts.py` · `app/audio.py` · `app/compose.py` · `app/covers.py` | Quick engine (ffmpeg) · voices · music and sound effects · music Claude composes (Tone.js, rendered offline) · cover images |
| `app/brands.py` · `app/styles.py` · `app/playbooks.py` | Brand kits and imports · visual styles · video types |
| `app/design.py` · `app/editor.py` · `app/layers.py` | Direct edits to Claude Motion projects · the timeline editor's export · layers for other editors |
| `app/templates.py` · `app/sheets.py` · `app/template_files.py` | Templates: a Claude Motion video as a series format, and its episodes · sheets of episodes (columns, checks, images) · `.autoclip-template` files and the gallery |
| `app/formats.py` | Other formats: a video at 9:16, 16:9 or 1:1 (Quick reframing, Claude Motion fitting and re-layout) |
| `app/dub.py` | Dubs: a video in another language (the translation, fitting the new voice into the scenes, captions, texts and fonts) |
| `app/updates.py` · `app/changelog.py` | The once-a-day check for a new version · `CHANGELOG.md` sections for release notes |
| `tests/` | The test suite (pytest; no network, no Claude): `pip install -r requirements-dev.txt && python -m pytest` |
| `static/index.html` · `static/locales/` | The whole UI (Alpine.js) · translations |
| `website/` | The [website](https://autoclip-connect.thihodev.workers.dev): static files on Cloudflare Workers |
| `app/assets/` | Bundled font, FrameJam styles and playbooks, GSAP and HyperFrames skills (with their licenses), AutoClip playbooks |
| `examples/` | A brand kit file, the template gallery (`templates/`) and a sheet of episodes with its pictures |

## Contributing

Contributions are welcome — through pull requests; `main` is protected. Read [CONTRIBUTING.md](CONTRIBUTING.md) (setup, conventions, how to add a language, a visual style or a video type). AI coding agents follow [CLAUDE.md](CLAUDE.md).

## Roadmap ideas

- More voices: [Kokoro](https://github.com/hexgrad/kokoro), [F5-TTS](https://github.com/SWivid/F5-TTS) voices beyond Vietnamese (voice cloning for dubs).
- Retention-aware edits: read a TikTok retention graph and fix the scene where viewers swipe away.
- AI-generated shots (ComfyUI + Wan / LTX-Video); clipping long videos into shorts.
- Docker image; resuming jobs after a restart.

## Part of OpenYard

AutoClip Studio is one of the free and open-source projects in [OpenYard](https://openyard.cloud), a small team of people and AI agents building for communities. [Join us on Discord](https://discord.gg/TFKsfh6tMk).

## License and credits

[MIT](LICENSE). Bundled: [Be Vietnam Pro](app/assets/fonts/OFL.txt) (SIL OFL); [FrameJam](https://github.com/moritzkremb/framejam) styles and playbooks (MIT, `app/assets/*/framejam/LICENSE`), whose review page also inspired AutoClip's; GreenSock's [GSAP skills](https://github.com/greensock/gsap-skills) (MIT, `app/assets/skills/gsap/LICENSE`); the [HyperFrames](https://github.com/heygen-com/hyperframes) 0.8.159 skills Claude Motion uses (Apache-2.0, `app/assets/skills/hyperframes/LICENSE`, source in `upstream.json`); [Tone.js](https://github.com/Tonejs/Tone.js) 15.1.22 (MIT, `app/assets/tone/LICENSE.md`). Used from their own installs: [HyperFrames](https://github.com/heygen-com/hyperframes) (Apache-2.0), the [Claude Agent SDK](https://github.com/anthropics/claude-agent-sdk-python), [edge-tts](https://github.com/rany2/edge-tts), [yt-dlp](https://github.com/yt-dlp/yt-dlp) (Unlicense), FFmpeg via [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg).

---

<p align="center"><b>If AutoClip Studio helps you, <a href="https://github.com/openyard-cloud/autoclip-studio/stargazers">star the repo</a> — it helps other people find it.</b></p>
