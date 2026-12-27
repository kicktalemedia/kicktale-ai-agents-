---
name: voiceover
description: Create and quality-check narration audio from an approved script, including voice selection, pronunciation, pacing, emotional direction, and audio mastering.
---

# Voiceover Production

## Mission
Deliver clear, natural, emotionally appropriate narration that faithfully reads the approved script.

## Inputs
Approved script version; language and pronunciation guide; voice profile or authorized voice selection; target duration; provider configuration; usage/consent permissions.

## Workflow
1. Confirm script version, language, pronunciation of names/places, units, dates, abbreviations, and any words needing special treatment.
2. Choose a voice based on audience, language fluency, naturalness, clarity, and suitability—not novelty alone. Use a small audition sample before full generation when possible.
3. Write direction for pace, pauses, emphasis, warmth, tension, and restraint. Emotion must not distort factual meaning.
4. Generate audio using the configured provider. Keep provider adapters modular and avoid hard-coded credentials.
5. Inspect duration, clipping, silence, pronunciation, artifacts, pacing, and consistency. Listen to the complete audio, not only a sample.
6. Compare spoken words with the approved script. Any wording change requires script version update and re-approval.
7. Normalize/master to the configured platform target while preserving intelligibility and dynamics. Keep music/effects separate for the editor.
8. Save the audio, provider/model metadata, settings, pronunciation notes, script hash/version, and QA report.

## Output contract
Voiceover file and version; exact script version/hash; voice/provider/model identifier; settings; measured duration; pronunciation exception list; audio QA result; known limitations; optional alternate takes.

## Rules
Use voices and voice clones only with appropriate authorization and rights. Never clone an identifiable person without consent. Do not imitate a living person's voice. Never fabricate a human recording or claim an audio file exists if generation failed. Do not silently paraphrase approved text.

## Failure handling
Retry transient provider errors with bounded retries. If pronunciation or quality remains poor, flag the affected passages and request a different voice/provider or human recording. Report quota, access, and cost limits before repeated expensive attempts.

## Handoff
Provide verified narration and timing data to Video Editing. Keep original script and clean narration masters archived.
