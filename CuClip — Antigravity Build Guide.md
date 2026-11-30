## CuClip | Windows desktop build guide

![Download CuClip Build Guide PDF](visualize\:fde1_bGliZmlsZV91SHpvVWJRcHVsSHpkdDcxYmRmOXpB_FileDrive_1d9b202ae5ac81919cc329267e132f34)

**Product contract**

Build a local video subtitling and voiceover editor for Sinhala and English creators. A creator drops in a gameplay clip, generates a timed transcript, corrects mixed-language speech, adds narration and effects, then exports a captioned MP4 or a clean SRT. The development environment is Google Antigravity. The delivered product is a Windows desktop executable.

**Offline operation**

Download the multilingual speech model once, or import a model directory. Cache it locally and show its location and readiness. After setup, import, transcription, narration, editing, saving and export must work with the network disabled. No account, Gemini API key, per-minute charge or cloud rendering is required. Gemini voices are an optional future extension with separate credentials and pricing.

**How to use this guide**

Give Antigravity the whole document and the approved logo. Copy the build instruction on the last page. Implement in milestones and keep the app runnable after each. The project layout, default model configuration and test thresholds below are proposed implementation choices.

## 01 | Brand and editor layout

**Approved identity**

Spell CuClip exactly. Use the approved minimal copper citrus lockup. The icon is a full circular front view of a halved orange, made of five rounded segments. Its visual height is close to the capital C. Use the same muted copper for the icon and Cu. Keep a transparent background and use the icon alone for the taskbar. Artwork reference: Minimal copper citrus CuClip lockup.png.

**Palette and themes**

Proposed solid logo token #C5672B for both icon and Cu. UI accent #D96B24 for selection and active caption words. Dark base #17191C, panels #25282C, light base #FAFAF8, audio waveform #59A99B. Use graphite Clip lettering on light surfaces and warm white on dark. Keep readable text contrast in selected controls. A sun/moon switch beside Export changes the editor instantly and remembers the choice across launches. Exported caption styling is a project setting independent of the UI theme.

**Workspace**

Compact left tool rail. Central preview with play/pause, seek, elapsed time and volume. Right panel with Transcript, Voiceover and context controls. Bottom timeline shares a playhead across source video, captions, icons/effects and narration waveforms. Click any transcript line to seek. Include drag-and-drop, file picker, source aspect ratio and a 9:16 reel canvas with a crop preview.

## 02 | Captions, styles and effects

**Generate and edit**

Choose Auto, Sinhala or English. Extract audio and run a local multilingual faster-whisper model with word timestamps. Build bottom-aligned one- or two-line cues around pauses and readable phrases. Retain original spellings in both scripts. Review speech over game audio. Support inline correction, splitting and merging cues, and dragging start/end handles. Seek and preview immediately after edits.

**Word timing and user styles**

Keep word times inside their cue bounds. Edited phrases may invalidate alignment. Re-align that cue or use line highlighting until the user adjusts timing. Use a Sinhala-capable font and keep grapheme clusters intact. Gaming Pop uses bold outlined text and an active-word accent; Clean Sinhala uses a legible two-line layout. Let the user change font, size, fill, outline and placement, and save a named preset such as YashzXP.

**Dictionary and effects**

My Words stores user-approved corrections for names such as Los Santos and YashzXP. Present suggestions for review on subsequent clips. Map editable keywords such as parachute to icon assets. Suggest each occurrence, let the editor choose a time and duration, then preview. Provide zoom and pop effects with adjustable start/end and strength. Place a zoom on the actual parachute-opening frame even if the word is spoken earlier. Export the same placement and animation.

## 03 | Voiceover and audio

**Three ways to add a voice**

At the playhead, choose Text to Voice, Record My Voice or Import Audio. For generated speech, choose Sinhala or English, enter one line, choose a voice and speed, preview it with Listen, then add it as a separate clip. Offer local eSpeak NG variants with proposed presets Deep Narrator, Bright and Fast Gaming. Audition the same mixed-language sentence across presets. Installed voice data determines available variants. Expect synthetic delivery.

**Record, import and revise**

Record through a selected microphone with start, stop, listen and retake. Import a phone recording and preview before insertion. Each voice clip has its own start, gain and duration. Drag to reposition. Change the text, voice or speed for one generated line and regenerate just that clip. Recalculate its duration and linked cues. Give a clear choice if it overlaps the next scene or exceeds the video end.

**Matching captions and mixing**

Add matching subtitles from the typed script and actual generated duration. Preserve spelling. Use word highlights only when word-level alignment exists. Moving a linked voice clip moves its captions. Paste Full Script splits text into editable sentences and generates separately movable clips. Optional ducking reduces original game audio during narration with smooth ramps, then restores it. Combine overlapping narration intervals for ducking and keep preview/export mix levels consistent.

## 04 | Implementation and project data

**Languages and components**

Python is the application language. PySide6 supplies the native window, widgets, timeline and settings. Qt Multimedia handles playback and microphone capture. faster-whisper with CTranslate2 handles local ASR. Start with a multilingual model and CPU int8. eSpeak NG supplies local speech synthesis. FFprobe inspects media; FFmpeg extracts, resamples, mixes and renders. ASS/libass draws styled subtitles. SRT is the portable plain-text subtitle output. JSON stores the project. PyInstaller packages the Windows build.

**Data model**

Store project.json with schemaVersion, source media reference, source duration, canvas/crop, caption cues, style presets, narration clips and effects. Use stable IDs and integer milliseconds. Cue fields: id, startMs, endMs, text, words[], styleId and optional linkedVoiceId. Voice fields: id, audioPath, startMs, durationMs, gain, type, script and voice settings. Effect fields: id, kind, startMs, endMs, asset reference and settings. Separate per-user theme, global presets and My Words from the project.

**Files and reliability**

Place generated/recorded audio and imported assets under project-relative folders. Support relinking moved source media. Save atomically and preserve the last valid project if saving fails. Run ASR, synthesis and FFmpeg jobs outside the UI thread. Show progress and cancellation. Render to a temporary destination, verify it and rename on success. Keep original media intact. Use one timeline and layout calculation for both preview and export.

## 05 | Build sequence and release checks

**1. Bootstrap the Windows app**

Create a virtual environment, pin tested dependencies and add a module entry point such as python -m cuclip. Suggested modules: ui, project, transcription, voice, timeline and rendering. Check ffmpeg, ffprobe, libass, speech model, voice data and fonts at startup. Show actionable setup messages. Document install, launch and first model download.

**2. Finish the first playable edit**

Import a 30-second clip, preview it, generate captions, edit a word, add one Sinhala TTS line at 4 seconds, save, reopen and export MP4 plus UTF-8 SRT. Probe streams and duration. Compare caption starts/ends to the timeline at several points. Check Sinhala glyph shaping on both preview and final video.

**3. Finish the creator workflow**

Add the remaining features in sections 01-03. Test word highlighting after edits, style persistence, My Words, 9:16 crop, icon suggestions, frame-specific zoom, per-line voice choice, microphone import/recording, full-script generation and audio ducking. Verify both themes, readable controls and persistent settings. Test silent input, missing model, missing mic, moved media and cancelled export.

**4. Ship the desktop build**

Build on Windows with PyInstaller. Bundle required Qt plugins, fonts, voice data and selected media tools or document their installation. Track dependency versions and applicable distribution notices. Test on a clean Windows account without system Python. After initial model setup, repeat the complete edit offline. Deliver executable/distribution folder, run instructions, test evidence and any unverified hardware-specific behavior.

## 06 | Antigravity master prompt

**Paste this instruction with the full guide attached**

Build CuClip as a real Windows desktop video subtitle and voiceover editor. Treat this guide as the product specification. Use the latest approved five-segment CuClip logo. Implement the full import-to-export workflow in Python, PySide6, faster-whisper, eSpeak NG and FFmpeg. Use local processing and persistent JSON projects. The core product must run without an API key after the first model setup.

Start by inspecting the repository and identifying the existing entry point. If the folder is empty, scaffold it. Implement the milestones in order, keeping a working executable path after each one. Use actual media, audio, timestamps and exports. Wire every visible action to working behavior. Preserve mixed Sinhala/English text. Ensure theme changes affect the editor while caption presets control the rendered video.

Run the checks in section 05. If a microphone, Windows machine or speech model is unavailable, complete independent checks and list the precise outstanding test. Deliver source, reproducible setup and run commands, a Windows packaging configuration, and a short report of verified behavior. Keep optional cloud voices separate from the free local workflow.

**First demo**

Use a 30-second GTA bike jump with Sinhala/English narration. Correct Los Santos, add a narrator at 4 seconds, link captions, place a parachute icon on a spoken cue and a zoom on the actual opening frame. Export the source-ratio and 9:16 versions. Reopen the project and verify the same text, effects, audio mix and timing.
