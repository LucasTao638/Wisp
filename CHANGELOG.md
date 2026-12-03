# Changelog

## 0.3.2
- **Live mode** (Settings > Voice > Voice mode): talk to Wisp like a phone call. Your voice streams to Gemini Live and its voice streams straight back, so it answers in about a second, and you can cut in whenever you like - it stops mid-sentence and listens
  - Say the wake word, click the orb or press the talk key to start a call; it hangs up by itself after a quiet spell (25 seconds by default), when you say bye, or when you press Stop
  - Gemini is only the voice: it handles small talk itself and hands every real question and task to Wisp's brain (Claude or Codex) in the background, then tells you the answer in its own words - so answers are as smart as Classic mode, and the call never goes quiet while the brain works
  - Wisp can look at your screen and show charts, pictures or text to copy during a call
  - Works with speakers: Wisp ignores its own voice coming back through the mic, but you talking over it still cuts in. With "Using headphones" on, anything you say cuts in straight away
  - Choose from Gemini's voices (Charon, the calm, deep one, is the default)
  - Needs a free Gemini API key from Google AI Studio (Settings > Voice > Gemini API key; stored encrypted). Classic mode stays the default and works exactly as before
- Network proxies set with HTTPS_PROXY / NO_PROXY are respected for Live calls
- **Choose Wisp's brain**: Claude (Anthropic) or **Codex** (OpenAI), on the setup screen or in Settings > Brain. Codex works with any ChatGPT account, including the free one (smaller allowance), so Wisp can now run for free. Wisp installs Codex with OpenAI's official installer, and you sign in with ChatGPT in Codex's own window. Everything works the same with either brain: speaking, widgets, app control, background jobs
- Settings > Claude is now Settings > Brain
- Wisp no longer keeps listening after every reply. It only opens the mic again when it asks you a question (like "Want me to book it?"); when a task is done and there's nothing to add, it goes quiet and waits for the wake phrase. Conversation mode (and its settings) is gone; this is now how Wisp always behaves

## 0.3.0
- Wisp can now show you things, not just say them. It opens a widget when seeing helps, and still just talks when it doesn't:
  - **Charts** (bar, line, area, pie, donut, scatter) drawn in Wisp's style - hover for exact values
  - **Pictures** from the web or your computer, with Open, Copy link and Save (to Downloads)
  - **Interactive explainers** - small apps with sliders, quizzes or simulations - in their own window
- New **Chat widget**: the whole conversation as text. Select and copy anything, click links, Copy buttons on every reply and code block, and a box to type to Wisp. It opens by itself when a reply has links or code worth copying (Settings > Look to turn off)
- The full-screen HUD is gone. Its parts are now widgets you add from the orb's right-click menu: **Chat**, **Clock** (time, timers, focus) and **System** (CPU, memory, battery). Drag them by the header, resize from the corner, pin them on top; Wisp remembers where you put them. Ctrl+Shift+J now opens the Chat widget
- Widgets get out of the way while a game or video is fullscreen
- The phone app notes when a chart, picture or interactive was shown on your computer

## 0.2.5
- Fixed Wisp freezing ("not responding") when you go to click Stop while it's talking. Hovering over the Stop button made the side widget redraw itself in an endless loop; now it just highlights the button
- The side widget redraws once for a burst of updates instead of once per update, so it stays smoother while Wisp is talking

## 0.1.9
- Voice changes in Settings (voice, style, speed, Fish Audio key/voice/model) now apply as soon as you save - no restart needed
- If the Fish Audio voice doesn't work while you're using Wisp (no credit, wrong voice, can't connect), Wisp now tells you why instead of quietly switching to the Microsoft voice. Same if Fish Audio is chosen but the key or voice is missing

## 0.1.8
- Wisp starts talking much sooner:
  - It speaks Claude's reply sentence by sentence as it's written, instead of waiting for the whole spoken line
  - The voice plays while it's still downloading (streamed), instead of waiting for each clip to finish
- Sounds more like one person talking: the dead air at the start and end of every clip is trimmed and replaced with short, natural pauses (a little shorter at commas, a little longer between sentences); no more gaps between sentences
- Text is tidied for the ear before it's spoken ("e.g." becomes "for example", no reading out links, symbols or emoji)
- New, much more natural Microsoft voices: Andrew, Ava and Brian (plus Emma in Settings). Try them in Settings > Voice; "Natural" voice style sounds the most human
- Claude now writes its spoken line with a more natural rhythm and puts the answer first, so you hear it sooner
- Fish Audio voices stream too
- Settings > Voice > "Start talking sooner" (on by default) - turn off to go back to whole clips if speech ever stutters. If streaming can't run on a computer, Wisp falls back to the old way automatically

## 0.1.7
- Fixed freezing, "Python is not responding" and slowness:
  - The orb and full-screen HUD now redraw only their moving parts (about 20 shapes a frame instead of 150+) and drop to a lower frame rate when nothing is happening; nothing is drawn at all while the orb is hidden
  - The side widget's animation is lighter and stops while Wisp is idle or hidden
  - Pressing Stop (or interrupting) no longer freezes the window while Claude Code is shut down in the background
  - On a Mac, the HUD's CPU/memory/battery readings no longer pause the window
  - Speech-to-text leaves a couple of CPU cores free so the rest of the computer stays smooth
  - The Phone window opens instantly on networks where looking up the computer's address was slow
- Smarter conversation mode: after a reply Wisp still keeps listening, but no longer answers when you're talking to someone else:
  - Speech that's much quieter than you normally are at the mic (turned away, across the room) is ignored
  - Claude decides whether what it heard was actually said to Wisp; if it was meant for someone else, Wisp stays silent and stops listening. Real follow-ups aren't any slower
  - Settings > Listening > "Ignore talk that isn't for Wisp" (on by default). Wisp also listens for an answer after questions in Chinese
- If the window ever does freeze for more than 3 seconds, wisp.log now records exactly where it was stuck, and hard crashes are written to wisp-crash.log - send these if it happens
- Custom voices with Fish Audio: Settings > Voice > Voice engine > Fish Audio. Add your Fish Audio API key (stored encrypted, like your Anthropic key), paste any voice's ID or fish.audio link - including your own cloned voice - and press Test. Uses your "Speaking speed"; optional Wisp AI effect on top. If Fish Audio fails (no credit, no internet) Wisp switches to the free Microsoft voice for 10 minutes instead of going silent
- wisp.log is rotated when it gets big

## 0.1.6
- Faster replies: a clearly finished sentence ("What's the weather tomorrow?") is answered after a short pause instead of the full one; Wisp starts speaking a long reply sooner; quicker speech-to-text. wisp.log now has a timing line for each spoken request
- Much less "On it": Wisp only says something like "Give me a moment" when a task is clearly long, at most every few minutes and never mid-conversation; Claude no longer starts replies with filler
- New phone app (holographic, installable on your home screen):
  - Works away from home through a secure Cloudflare link - no Tailscale or router setup. Pair by scanning a QR code in Wisp > Phone
  - Hold-to-talk on the phone; your computer does the speech-to-text
  - Live view of the computer's screen: tap to click, hold for right-click, type, scroll and press keys
  - Chat, media keys, timers, routines, background jobs
- Wisp can reach your phone: notifications and links to any iPhone or Android (with the free ntfy app); full control of an Android phone over Wireless debugging (open apps, tap, type, read the screen)
- Settings > Phone; the orb menu's "Connect phone" is now "Phone"
- Fixed: on PCs with Wisp's private Python (0.1.3+), Claude's timer/reminder commands could fail to find Python

## 0.1.4
- A whole new look: a holographic design across every window - near-black glass, thin glowing lines, cut corners and corner brackets
  - The orb is now a precise holographic lens instead of a glowing blob: live audio bars while you talk, a radar sweep while it thinks, pulse rings while it speaks. Its faint parts stay visible on any wallpaper
  - The side widget shows a live waveform while listening, a scanning bar while thinking and an equaliser while speaking, with a Stop button
  - Settings has a sidebar with one section at a time instead of one long list
  - New setup screens with a segmented progress bar, and a restyled full-screen HUD and right-click menu
- New "Composed AI" voice style: a little deeper and slower, with a subtle synthetic edge and a sense of space (Settings > Voice > Voice style; "Natural" turns it off)
- Choose Wisp's personality: "Composed butler" (calm, polite, dry wit) or "Friendly" (casual) - in setup and Settings > You
- Dark title bars on Windows; fixed the Save button in Settings so "Restart now" works

## 0.1.3
- Conversation mode: after each reply Wisp keeps listening for a few seconds, so you can just carry on talking - no "Hey Jarvis" every time. Say "thanks, that's all" (“谢谢，没事了”) or stay quiet to finish. Background noise and coughs don't count
- Talks like a person: Wisp's replies are now casual and natural, react to what you said, remember the conversation ("what about tomorrow?") and sometimes ask something back - no more "Certainly!" or "anything else?"
- Headphones option: wearing headphones? Just start talking while Wisp is speaking and it stops to listen
- Settings for all of these under Settings > Listening
- Easier install: nothing to install first. Windows now gets its own private Python 3.13 too (no winget, no admin, doesn't touch other Pythons), installs Microsoft's Visual C++ runtime if it's missing, and warns if Windows is blocking the microphone
- Uninstall from Settings > System (and on Windows from Settings > Apps), keeping your settings and memory if you like. New Mac uninstaller
- Mac: buttons in the setup screen to open the Microphone, Accessibility, Input Monitoring and Automation settings
- Mac installer and updates accept older downloads that call the package list requirements-mac.txt

## 0.1.2
- New side widget: when you talk, a small panel appears beside the orb instead of the full-screen HUD (no dimming, nothing in the middle of the screen). It shows what Wisp heard, what it's doing and its reply, with a Stop button. Choose widget / full-screen HUD / just the orb in Settings
- Waits until you've really finished talking: a longer, smarter pause (adapts to background noise), a little extra time after short phrases, and it keeps listening if you trail off ("open Spotify and…", "um")
- Interrupt any time: the Stop button, F10, Esc, or just say "stop" / "never mind" (“停” / “别说了”). Talking over Wisp with a new request stops the old one instead of queuing it
- Stopping is clean now: no "something went wrong" afterwards, and anything Claude was doing in your apps stops too

## 0.1.1
- Choose where to install Wisp (Windows and Mac); updates go to the same folder
- One-click Claude Code setup: the setup screen and Settings find, install and test Claude Code for you (no terminal commands); Wisp finds Claude Code even when it isn't on PATH
- Mac: double-click `Install Wisp.command` installs everything (private Python 3.13, packages, Claude Code, Wisp.app) with no admin password
- Windows 10/11, plus a **Mac version (beta)** for macOS 12+ (Apple Silicon and Intel)
- Voice assistant for Windows powered by Claude: wake phrase, push-to-talk, natural voices, follow-up listening
- App control (Windows-MCP), web research, background jobs, multi-step projects
- Screen and clipboard understanding
- Timers, reminders, alarms, focus sessions, routines you create by talking
- Floating orb, full-screen HUD, tray icon, auto-hide during fullscreen games
- Phone remote (paired with a PIN)
- Memory, morning briefing
- Setup screen, Settings window, encrypted API key storage
- Automatic update checks with one-click updates
- Anonymous usage stats (on by default, can be turned off; see PRIVACY.md)
- **Chinese (Simplified)**: speak and get answers in Chinese, Chinese voices, Chinese quick commands (timers, reminders, focus, opening apps and sites, routines), and a translated interface. Choose it at setup or in Settings > Language
- **Feedback**: send ideas or bug reports from the menu, the phone app, or by voice ("I have a suggestion…" / "我有个建议……"), with optional rating, email and log; works offline and retries later
