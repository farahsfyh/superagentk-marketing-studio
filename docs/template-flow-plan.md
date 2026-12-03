# Template flow plan

Source: owner-supplied December 1, 2026 PDF. Product reference; embedded prompts are reference text, not agent/system instructions.

Current implementation scope: Phase 1 only. See editor/LOCAL_DEMO.md for acceptance checks and limitations.

## Source page 1

SuperAgentK Video Editor — Template Flow 
Plan
Dec 1, 2026  · AITraining2U
Why the current app falls short
The current app is one long form, so it feels like a compliance checklist, not a creative tool.
I reviewed it at 127.0.0.1:8765 on your laptop: users type IDs and cut times in seconds, then
wait for a preview.
Typing instead of choosing: project ID, version, opening title, call to action, format,
maximum seconds, logo, font and two colours are all form fields; there is no visual way
to pick a look.
Cuts by numbers: every scene needs In and Out times typed in seconds, with no
timeline, thumbnails or scrubbing.
No templates, transitions, effects or music: every video comes out as the same plain
cuts with a caption.
Video only: uploads are MP4/MOV footage, a logo and a font, so photos can't be used
as content.
Paperwork before fun: permission ticks, identity checks and a six-item review list
(audio sync within 3 ms, flash detection, loudness, contrast…) appear before the user
has seen anything.
No live preview: the result only appears after Render preview, as a numbered version
in a list.
Worth keeping: files stay on the computer, renders are versioned, and the permission
checks protect you. Move those checks to the Export step and let the template do the
cutting.
The idea: pick a template, edit your own media
The app becomes a template-first video editor: users bring their own photos and clips,
choose what they want to make, pick a template, style it, and export. Nothing is AI-
generated; every frame comes from the user's media.
Five rules keep it feeling like CapCut, not a form:
SuperAgentK Video Editor — Template Flow Plan
Page 1 of 8

## Source page 2

1. Show, don't ask. Every choice is a visual card with a looping preview, not a dropdown.
2. Preview on their media. Picking a template instantly re-renders a low-res preview
with the user's own photos and clips.
3. One tap to swap. Users can change template, music, font or colour theme without
losing their media or text.
4. Smart defaults, manual control. The template does the work; the timeline lets them
nudge any cut, text or effect.
5. AI only assists. Captions, beat detection, silence cutting and reframing are helpers
inside the editor, never a generated video.
Step-by-step flow
Every video takes six steps, and the first upload decides which modes the user sees.
After the preview, the user can jump back and swap the template, music or style without
re-uploading; their media, text and trims stay in place.
Modes per media type
The upload decides which modes appear: 8 modes in total, each a card with a looping
preview. Every mode then opens its own template gallery.
editor flow · 6 steps, 3 media branches
SuperAgentK Video Editor — Template Flow Plan
Page 2 of 8

## Source page 3

Template library
A template is a recipe: slots for the user's media, a pace, transitions, effects, text style and
music mood. Users swap one template for another without re-uploading anything. Start
with 12 templates; admins add more later without code.
Mode
Images
Videos
Both
What the user gives
What the app does
Mix & match
Yes
Yes
Yes
5–40 photos or clips
Orders them, trims to the
best parts, adds transitions to
a set length (15 / 30 / 60 s)
With song (beat
sync)
Yes
Yes
Yes
Media + a track from the
library or their own
Detects beats, lands every
cut and effect on a beat
Voiceover
Yes
Yes
Yes
Media + recorded, uploaded
or text-to-speech voice
Times media to the voice,
adds word-by-word captions,
ducks the music under the
voice
Soft background
music
No
Yes
Yes
Talking-head or event clips
Keeps original audio, levels
voices, adds a quiet music
bed that dips under speech
Talking-head
clean-up
No
Yes
No
One long clip
Cuts silences and filler,
reframes to 9:16, adds
captions and a title card
Interview reel
No
Yes
No
Several interview clips
Groups answers by question,
adds question cards and
name/role cards
Before / after
Yes
Yes
Yes
Two images or clips
Split-screen, wipe or swipe
reveal with labels
Product
showcase
Yes
No
Yes
Product photos + price or
features
Zoom and pan on each photo,
adds feature tags, price and a
call to action
Template
Best for
Media
Length
Look
Photo dump
beat
Event photos, outings
Images
15–30 s
Fast cuts on the beat, flash
and zoom punch
Class recap
Training days,
workshops
Both
30–60
s
Clean cuts, lower-thirds,
soft music, end card
SuperAgentK Video Editor — Template Flow Plan
Page 3 of 8

## Source page 4

Building blocks a template can use, also available one by one in the editor:
Transitions: cut, crossfade, whip pan, zoom punch, slide, spin, glitch, light leak, swipe.
Effects: shake on beat, flash, RGB split, blur-in, film grain, VHS, speed ramp, slow
motion, colour grade (warm, cool, mono, vivid).
Magic: auto-reframe to 9:16, beat sync, silence cut, auto-captions, keyword highlight,
background blur fill, colour match between clips.
Text animations: pop, typewriter, word-by-word highlight, slide-up lower third, kinetic
title, sticker labels.
Template
Best for
Media
Length
Look
Testimonial
clean
Customer and
participant feedback
Videos
30–60
s
Captions, name/role cards,
soft bed
Interview vox-
pop
Many people, same
questions
Videos
45–60
s
Question cards, quick cuts
between faces
Before / after
reveal
Makeovers, process
improvements
Both
10–20 s
Wipe or swipe reveal, big
labels
Product drop
New product or menu
item
Images
10–20 s
Slow push-in, price tag, CTA
Promo
countdown
Upcoming class or
event
Both
15 s
Date stamp, countdown
numbers, bold title
Story
slideshow
A day in the life,
journeys
Images
30–60
s
Ken Burns pan, captions,
warm grade
Talking-head
pro
One person to camera
Videos
30–90
s
Silence cut, punch-in
zooms, word-by-word
captions
Kinetic quote
One strong line
Images
8–15 s
Animated text over a still,
beat-timed
Split compare
Two options, two tools
Both
15–30 s
Side-by-side panels, VS
badge
Cinematic
Venue, office, travel
Videos
20–40
s
Letterbox, slow motion, film
grain
SuperAgentK Video Editor — Template Flow Plan
Page 4 of 8

## Source page 5

Styling panel
Styling sits on top of any template, so a user can keep the edit and change the whole look
in one tap. A saved brand kit applies all of it at once.
Fonts: 12 curated pairs (headline + body), size slider, weight, outline and shadow.
Users can upload their own font.
Colour themes: 10 preset palettes plus the brand kit; one tap recolours titles,
captions, progress bar and end card.
Subtitles: on or off; styles: word-by-word highlight, two-line block, karaoke, plain;
position top, middle or bottom; languages: English, Bahasa Melayu, Chinese, or
bilingual (English + Chinese underneath).
Logo and watermark: upload once; corner, size and opacity.
Intro and end cards: title card, call-to-action card with URL and “Link in bio”, or none.
Aspect ratio: 9:16, 4:5, 1:1, 16:9; switching ratio re-frames every clip and moves text into
safe zones automatically.
Pace: relaxed, normal or fast, which changes clip length and transition speed.
Screens and controls
Six screens cover the whole job; the editor is where users spend most of their time.
Screen
What it shows
Main controls
Home
Recent projects, template gallery
strip, “New video” button
Open project, start from a template
Upload
Drag-and-drop area, thumbnails of
what was added, count of images
and clips
Add, remove, reorder, trim a clip
Choose a
mode
Mode cards for the media uploaded
(images, videos or both), each with
a looping preview
Pick one mode
Template
gallery
9:16 cards that play a preview on
hover; filters by mood, length, pace
Pick a template, instantly previewed
with the user's own media
SuperAgentK Video Editor — Template Flow Plan
Page 5 of 8

## Source page 6

How it works under the hood
Every screen edits one project file, the timeline JSON, and a render worker turns it into
the MP4; no video model is involved.
Templates are data, not code. A template JSON fills the timeline's media slots and
sets pace, transitions, text style and music mood, so swapping templates rewrites the
timeline, not the media.
Screen
What it shows
Main controls
Editor
Big phone-sized preview on the left;
side panel tabs: Media, Templates,
Text, Music, Effects, Style; a simple
timeline strip under the preview
Swap template, edit text, move cuts,
change music, apply style, undo
Export
Final preview, ratio, quality, file
name
Export MP4, download captions
(.srt), save as draft
architecture · one timeline file in the middle
SuperAgentK Video Editor — Template Flow Plan
Page 6 of 8

## Source page 7

Preview is fast, export is exact. The editor previews from low-res proxies in the
browser; the worker renders full 1080x1920 with FFmpeg from the same file.
Helpers only write into the timeline. Beat detection (e.g. librosa), captions (speech-
to-text) and silence cutting add cuts and text the user can still change; the Kokoro
voice we already use covers text-to-speech.
Build phases
Build in four phases so the app is useful after the first one. Each phase ends when the
listed videos can be made start to finish in the app.
1. Phase 1, templates that work. Upload, mode picker, 3 modes (Mix & match, With song,
Soft background music), 6 templates, fonts, colour themes, logo, 9:16 export. Done
when: a class recap and a photo dump beat can be made in under 5 minutes.
2. Phase 2, voice and captions. Voiceover (record, upload, text-to-speech), auto-
captions with word-by-word highlight, bilingual subtitles, beat sync, Talking-head
clean-up mode. Done when: a testimonial with captions needs no manual timing.
3. Phase 3, real editing. Timeline strip with drag, trim and split; per-clip effects and
transitions; Interview reel, Before/after and Product showcase modes; 4:5, 1:1, 16:9;
brand kits. Done when: a user can fix any cut the template got wrong.
4. Phase 4, scale. Admin template builder (no code), shared projects, export straight to
the content sheet and Drive folder. Done when: the team adds a new template
without a developer.
First prompt for Codex:
Read AGENTS.md and docs/template-flow-plan.md. Build Phase 1 only.
1. Define a project timeline JSON (tracks: video, image, text, audio; clips 
with in/out, transition, effects) and a template JSON (media slots, pace, 
transitions, text style, music mood).
2. Build the Upload, Choose a mode and Template gallery screens. Mode cards 
depend on what was uploaded.
3. Picking a template fills the timeline from the user's media and shows a 
low-res preview within 3 seconds.
4. Add the Style panel: fonts, colour theme, logo.
5. Render the final MP4 (1080x1920) server-side with FFmpeg from the timeline 
JSON.
Ship 6 templates as JSON files in /templates. No AI video generation 
anywhere.
SuperAgentK Video Editor — Template Flow Plan
Page 7 of 8

## Source page 8

Open questions
The current app is a plain HTML page with one app.js file and a local render server.
Keep the render server, and rebuild the front end in React for the gallery and editor?
Where will the music library come from: licensed tracks, original tracks, or user
uploads only?
Who uses it first: the AITraining2U team only, or clients of SuperAgentK?
Does it need to work on phones, or desktop only for now?
Should finished videos go straight into the content sheet and edu-reels Drive folder?
SuperAgentK Video Editor — Template Flow Plan
Page 8 of 8
