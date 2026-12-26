"""Full-screen intro animation shown once, before the Vikas Drishti login page.

Sequence: open app -> intro screen with "Play Intro with Sound" (browsers block
          autoplay with sound, so the user starts it) -> video plays at its native
          aspect ratio (object-fit: contain, centred) -> "Continue to Login" appears
          -> fades out -> original login page.  "Skip intro" is always available.

Design notes
------------
* Pure Streamlit + the standard library. No new dependencies, no external hosting.
* The video lives in ``assets/vikas_intro.mp4`` and is located relative to this file,
  so the project works unchanged on any laptop.
* The overlay is created by a small script injected into the page itself (the
  Streamlit page, not the helper iframe), so it keeps running while Streamlit reruns.
* "Play once" is tracked in two places:
    - ``st.session_state["intro_done"]``  -> no replay on reruns, logout, page changes
    - ``sessionStorage["vd_intro_seen"]`` -> no replay when the browser tab is refreshed
* The script never removes or edits nodes owned by Streamlit/React (that caused the
  "removeChild ... not a child of this node" crash); it only removes nodes it created itself.
* Failsafes: a missing/broken video skips straight to login; Skip intro and Esc work at any
  time; if the browser refuses audible playback the video plays visibly muted with a
  "Sound off" button (sound is never silently faked).
"""
import base64
import json
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

VIDEO_PATH = Path(__file__).resolve().parent / "assets" / "vikas_intro.mp4"

# Pure-CSS pre-roll cover: hides the login page for the split second before the
# overlay script runs. It releases itself after 20 s even if scripts are blocked.
_COVER_CSS = """
<style id="vd-intro-cover-style">
html:not([data-vd-cover="off"]) .stApp::before {
  content: ""; position: fixed; inset: 0; z-index: 999990;
  background: radial-gradient(1200px 700px at 50% 40%, #FFFFFF 0%, #E6EDF4 100%);
  animation: vd-cover-release .4s ease 20s forwards;
}
@keyframes vd-cover-release { to { opacity: 0; visibility: hidden; pointer-events: none; } }
</style>
"""

# Runs inside the Streamlit page (injected from the helper iframe).
# States: "gate" (waiting for the user to choose sound) -> "playing" -> "ended" (Continue to Login).
_OVERLAY_JS = r"""
(function (cfg) {
  var doc = document, win = window;
  if (win.__vdIntroStarted) return;
  win.__vdIntroStarted = true;
  try { win.sessionStorage.setItem("vd_intro_seen", "1"); } catch (e) {}

  // The cover <style> is rendered by Streamlit (React). Removing it by hand makes React's own
  // later removeChild() fail ("NotFoundError ... not a child of this node"), so it is only
  // switched off through an attribute on <html>, which the cover CSS selector honours.
  function removeCover() {
    try { doc.documentElement.setAttribute("data-vd-cover", "off"); } catch (e) {}
  }

  var ratio = cfg.w / cfg.h;
  var css = doc.createElement("style");
  css.id = "vd-intro-style";
  css.textContent =
    "#vd-intro{position:fixed;inset:0;z-index:999999;box-sizing:border-box;overflow:hidden;" +
    "display:flex;flex-direction:column;align-items:center;justify-content:center;gap:clamp(10px,2vh,20px);" +
    "padding:clamp(12px,3vmin,36px);background:radial-gradient(1100px 700px at 50% 35%,#16335c 0%,#0B2545 55%,#07182E 100%);" +
    "font-family:'Source Sans Pro','Segoe UI',system-ui,sans-serif;" +
    "opacity:1;transition:opacity .8s cubic-bezier(.4,0,.2,1);}" +
    "#vd-intro *{box-sizing:border-box;}" +
    "#vd-intro.vd-out{opacity:0;pointer-events:none;}" +
    "#vd-stage{position:relative;aspect-ratio:" + cfg.w + "/" + cfg.h + ";" +
    "width:min(100%,1100px,calc((100vh - 130px) * " + ratio.toFixed(5) + "));" +
    "width:min(100%,1100px,calc((100dvh - 130px) * " + ratio.toFixed(5) + "));" +
    "background:#000;border-radius:14px;overflow:hidden;box-shadow:0 24px 70px rgba(0,0,0,.5);" +
    "border:1px solid rgba(255,255,255,.14);}" +
    "#vd-stage video{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;display:block;background:#000;}" +
    "#vd-gate{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;" +
    "gap:12px;padding:12px;text-align:center;background:rgba(7,24,46,.58);backdrop-filter:blur(3px);transition:opacity .35s;}" +
    "#vd-gate.vd-hide{opacity:0;pointer-events:none;}" +
    "#vd-gate .vd-gt{color:#fff;font-weight:700;font-size:clamp(15px,2.4vw,22px);letter-spacing:.01em;}" +
    "#vd-gate .vd-gs{color:#BCD0E6;font-size:clamp(12px,1.6vw,14px);margin-top:-4px;}" +
    ".vd-btn{font:600 14px/1 'Source Sans Pro','Segoe UI',system-ui,sans-serif;letter-spacing:.02em;cursor:pointer;" +
    "border-radius:999px;padding:12px 22px;border:1px solid rgba(255,255,255,.28);color:#fff;background:rgba(255,255,255,.1);" +
    "transition:background .2s,transform .2s;white-space:nowrap;}" +
    ".vd-btn:hover{background:rgba(255,255,255,.2);transform:translateY(-1px);}" +
    ".vd-btn:focus-visible{outline:3px solid #5EEAD4;outline-offset:2px;}" +
    ".vd-btn.vd-primary{background:#0E7C86;border-color:#12A3AF;font-size:16px;padding:15px 28px;box-shadow:0 8px 24px rgba(14,124,134,.45);}" +
    ".vd-btn.vd-primary:hover{background:#12909B;}" +
    "#vd-bar{display:flex;flex-wrap:wrap;justify-content:center;align-items:center;gap:10px;min-height:44px;}" +
    "#vd-bar[hidden],.vd-btn[hidden]{display:none !important;}" +
    "@media (max-width:520px){.vd-btn{padding:11px 16px;font-size:13px;}.vd-btn.vd-primary{font-size:14px;padding:13px 20px;}}";
  doc.head.appendChild(css);

  var root = doc.createElement("div");
  root.id = "vd-intro";
  root.setAttribute("role", "dialog");
  root.setAttribute("aria-label", "Vikas Drishti introduction");

  var stage = doc.createElement("div"); stage.id = "vd-stage";
  var video = doc.createElement("video");
  video.muted = false; video.autoplay = false; video.loop = false; video.controls = false;
  video.playsInline = true; video.setAttribute("playsinline", ""); video.setAttribute("preload", "auto");
  video.setAttribute("disablepictureinpicture", "");

  var gate = doc.createElement("div"); gate.id = "vd-gate";
  gate.innerHTML = '<div class="vd-gt">Vikas Drishti \u2014 Introduction</div>' +
                   '<div class="vd-gs">Best experienced with sound</div>';
  function mk(txt, cls) { var b = doc.createElement("button"); b.type = "button"; b.className = "vd-btn" + (cls ? " " + cls : ""); b.textContent = txt; return b; }
  var playSound = mk("\u25B6  Play Intro with Sound", "vd-primary");
  var playMuted = mk("Play without sound");
  gate.appendChild(playSound); gate.appendChild(playMuted);
  stage.appendChild(video); stage.appendChild(gate);

  var bar = doc.createElement("div"); bar.id = "vd-bar";
  var soundBtn = mk("\uD83D\uDD0A Sound on"); soundBtn.hidden = true;
  var replayBtn = mk("\u21BB Replay"); replayBtn.hidden = true;
  var contBtn = mk("Continue to Login \u203A", "vd-primary"); contBtn.hidden = true;
  var skipBtn = mk("Skip intro \u203A");
  bar.appendChild(soundBtn); bar.appendChild(replayBtn); bar.appendChild(contBtn); bar.appendChild(skipBtn);

  root.appendChild(stage); root.appendChild(bar);
  doc.body.appendChild(root);
  removeCover();                      // overlay now hides the page
  try { playSound.focus({ preventScroll: true }); } catch (e) {}

  var finished = false, objUrl = null;

  function finish() {
    if (finished) return;
    finished = true;
    doc.removeEventListener("keydown", onKey, true);
    try { video.pause(); } catch (e) {}
    root.classList.add("vd-out");     // smooth fade into the login page
    setTimeout(function () {
      if (root.parentNode) root.parentNode.removeChild(root);
      if (css.parentNode) css.parentNode.removeChild(css);
      if (objUrl) { try { URL.revokeObjectURL(objUrl); } catch (e) {} }
      removeCover();
    }, 900);
  }
  function onKey(ev) { if (ev.key === "Escape") finish(); }
  doc.addEventListener("keydown", onKey, true);

  function updSound() { soundBtn.textContent = video.muted ? "\uD83D\uDD07 Sound off \u2014 click to enable" : "\uD83D\uDD0A Sound on"; }

  // The click is a real user gesture, so the browser allows audible playback here.
  function start(withSound) {
    video.muted = !withSound;
    gate.classList.add("vd-hide");
    soundBtn.hidden = false; replayBtn.hidden = true; contBtn.hidden = true;
    updSound();
    try { video.currentTime = 0; } catch (e) {}
    var p = video.play();
    if (p && p.catch) p.catch(function () {
      // Some browsers refuse audible playback; fall back to visible, honest muted playback.
      video.muted = true; updSound();
      var q = video.play(); if (q && q.catch) q.catch(finish);
    });
  }
  playSound.addEventListener("click", function () { start(true); });
  playMuted.addEventListener("click", function () { start(false); });
  soundBtn.addEventListener("click", function () { video.muted = !video.muted; updSound(); });
  replayBtn.addEventListener("click", function () { start(!video.muted); });
  contBtn.addEventListener("click", finish);
  skipBtn.addEventListener("click", finish);
  video.addEventListener("ended", function () {
    soundBtn.hidden = true; replayBtn.hidden = false; contBtn.hidden = false;
    skipBtn.hidden = true;
    try { contBtn.focus({ preventScroll: true }); } catch (e) {}
  });
  video.addEventListener("play", function () { skipBtn.hidden = false; });
  video.addEventListener("error", finish);   // broken media -> straight to login

  try {
    var bin = atob(cfg.b64), len = bin.length, bytes = new Uint8Array(len);
    for (var i = 0; i < len; i++) bytes[i] = bin.charCodeAt(i);
    objUrl = URL.createObjectURL(new Blob([bytes], { type: "video/mp4" }));
    video.src = objUrl;
    video.load();
  } catch (e) { finish(); }
})
"""


@st.cache_data(show_spinner=False)
def _video_b64():
    """Return the intro video as base64, or None if the file is missing."""
    try:
        if VIDEO_PATH.exists() and VIDEO_PATH.stat().st_size > 0:
            return base64.b64encode(VIDEO_PATH.read_bytes()).decode("ascii")
    except OSError:
        pass
    return None


def show_intro_once():
    """Play the intro before the login page. Safe to call on every rerun.

    Does nothing after the first call in a session, so the animation never replays
    on reruns, logout, or navigation. If the video file is missing, it is skipped.
    """
    if st.session_state.get("intro_done"):
        return
    st.session_state["intro_done"] = True

    b64 = _video_b64()
    if not b64:
        return  # no video available -> straight to login

    st.markdown(_COVER_CSS, unsafe_allow_html=True)

    # The helper iframe only injects the overlay script into the main page, then hides itself.
    code = "(" + _OVERLAY_JS.strip() + ")(" + json.dumps({"b64": b64, "w": 848, "h": 476}) + ");"
    components.html(
        "<script>(function(){"
        "var code=" + json.dumps(code).replace("</", "<\\/") + ";"
        "function uncover(){try{window.parent.document.documentElement.setAttribute('data-vd-cover','off');}catch(e){}}"
        "try{"
        "var P=window.parent;"
        "if(P.sessionStorage.getItem('vd_intro_seen')){uncover();}"
        "else{var s=P.document.createElement('script');s.textContent=code;P.document.head.appendChild(s);}"
        "}catch(e){uncover();}"
        "try{var f=window.frameElement&&window.frameElement.closest('[data-testid=\"stElementContainer\"]');"
        "if(f)f.style.display='none';}catch(e){}"
        "})();</script>",
        height=0,
    )
