# Reusable interview reels and client branding

The local editor adapts the supplied interview-reel skill into a workflow for
customer stories, staff perspectives, event interviews and other real footage.
Training-course branding is an optional styling sample only.

## Client kits across all six templates

Open Style > Themes to set a company/client name, website, CTA, headline font,
caption font, colours and logo. Save a named client kit and apply it to another
project. Applying a kit replaces the previous client's CTA, including clearing
it when the new kit has none. Project titles and transcripts remain your input.
The AITraining2U sample changes colours and typography only. It does not insert
a company name, URL, HRDC claim or course promotion. Sample footage on the Home
cards illustrates a look, rather than supplying a client's business facts.

## Interview reel

1. Upload and select at least two video interviews with original audio.
2. Choose Interview reel mode, then the Interview reel template.
3. In Interview, add the questions in the desired final order.
4. Add each selected answer: source clip, speech start/end in seconds, confirmed
   role and optional confirmed name/company. Choose Malay, English or Chinese
   (Mandarin), then Transcribe speech, or enter the transcript manually. Review
   the result before applying it. Correct the generated caption rows directly;
   text and timing changes update the transcript and captions together.
5. Enter caption rows as `start | end | 1–4 spoken words | optional keyword`.
   Times are relative to the selected speech start. Listen to the source to set
   each row; the editor does not guess timing from transcript length.
6. Review complete word boundaries, transcript, role and captions, then mark the
   answer reviewed. Disable captions explicitly if you do not want them.
7. Choose framing, ratio, client kit, optional music, opening title and CTA.
8. Export, review the finished MP4, and download the SRT and social-caption text.

Answers render across speakers by question. Within a question the answer order
matches the paper edit. If any name is unconfirmed, every speaker uses role-only
cards. Question cards last up to two seconds; speaker cards up to three.
The engine pads source boundaries by up to 80 ms, applies 30 ms audio fades,
encodes segments separately, concatenates them, adds overlays and performs
measured two-pass loudness normalization targeting -14 LUFS / -1 dBTP.
HDR uploads use the existing SDR working-copy normalization.

Local automatic speech recognition and estimated word timestamps are available
through faster-whisper. Final-render re-transcription, dedicated forced alignment
and face tracking are not connected. Caption text validation checks supplied words
against the supplied transcript; it cannot verify the recording. Listen to the
finished video and verify every cut and caption before publishing. The generated
social caption quotes only selected transcript text, uses matching attribution,
and remains an editable draft for review. Export duration is the actual selected
answers plus cards; the duration selector is a maximum for interview edits.

## Host integration

No secret or paid API is required. Install the local speech dependency:
`python -m pip install -r editor/transcription-requirements.txt`. The first run
downloads the multilingual small model; later recognition uses the cached model
on CPU. The host may set EDITOR_WHISPER_MODEL to a larger multilingual model or
a provisioned local model directory. Do not use an English-only `.en` model. This remains a loopback-only local
pilot. Brand kits and project data share its local single-user storage. For
SuperAgentK, the host must scope kits, assets and projects to the signed-in
workspace and replace local persistence with its storage adapter. Local named
kits do not provide tenant authentication or access isolation.
