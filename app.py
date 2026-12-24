import streamlit as st
import requests
import base64
import time

# ===== Secrets =====
GROQ_API_KEY = st.secrets["GROQ_API_KEY"].replace("\n", "").replace(" ", "").strip()
GITHUB_TOKEN = st.secrets["GITHUB_TOKEN"].replace("\n", "").replace(" ", "").strip()
GITHUB_REPO = st.secrets["GITHUB_REPO"].strip()

st.set_page_config(page_title="AI Video Generator", layout="centered")
st.title("🎬 AI Video Generator")
st.write("Enter a simple prompt and get a fully rendered video automatically.")

# ===== Aspect Ratio options =====
RATIOS = {
    "Landscape 16:9 (HD 1280x720)": (1280, 720),
    "Landscape 16:9 (Full HD 1920x1080)": (1920, 1080),
    "Portrait 9:16 (TikTok/Reels 720x1280)": (720, 1280),
    "Square 1:1 (1080x1080)": (1080, 1080),
}

# ===== Validation function =====
def validate_code(code, topic):
    code_lower = code.lower()
    if "setanimationtime" not in code_lower:
        return False, "Missing setAnimationTime function"
    if "<canvas" not in code_lower:
        return False, "Missing canvas"
    if len(code) < 4000:
        return False, "Code too short (less than 4000 chars)"

    drawing_calls = ["fillrect", "arc(", "fillstyle", "strokerect", "lineto", "beziercurveto", "moveto"]
    if not any(d in code_lower for d in drawing_calls):
        return False, "No drawing calls found"

    if 'canvas.width' not in code_lower and 'width=' not in code_lower:
        return False, "Canvas width not set"

    # Check captions/text
    caption_keywords = ["filltext", "caption", "textcontent", "innertext"]
    if not any(k in code_lower for k in caption_keywords):
        return False, "No caption/text found in code"

    return True, "OK"

# ===== Inputs =====
topic = st.text_input("Topic:", placeholder="e.g. How the Great Wall of China was built")
ratio_label = st.selectbox("Aspect Ratio:", list(RATIOS.keys()))
duration = st.number_input("Duration (seconds):", min_value=5, max_value=300, value=30, step=5)

if st.button("Generate Video"):
    if not topic:
        st.warning("Please enter a topic first.")
        st.stop()

    width, height = RATIOS[ratio_label]

    # ===== Step 1: Get HTML from Groq (with validation + retry) =====
    html_code = None
    last_error = ""

    for attempt in range(3):
        with st.spinner(f"Asking Groq to write the animation code (attempt {attempt+1}/3)..."):
            system_prompt = f"""
You are an expert HTML5 Canvas animator.
Create a DETAILED, CINEMATIC animation about: "{topic}".
Duration: {duration}s. Resolution: {width}x{height}.

=== CRITICAL LAYOUT INSTRUCTIONS ===
You MUST follow these exact vertical zones (top to bottom) with NO black gaps:
- SKY: from y=0 to y=50% of height, filled with a smooth blue gradient.
- MOUNTAINS/LAND: from y=50% to y=75% of height.
- FOREGROUND: from y=75% to y=100% of height.

IMPORTANT: The background must be fully covered. NO black bars, NO empty gaps.

=== IF TOPIC IS ABOUT THE GREAT WALL OF CHINA ===
1. Draw a WINDING WALL that sits ON TOP of the mountain ridges (y=50% to y=70%).
   - The wall MUST FOLLOW the mountain contour (go up and down with peaks).
   - Wall thickness: 15-25px. Height: 30-50px.
   - Grey/white stone color with crenellations (battlements) on top.
   - It grows from left (x=0) to right (x=100%) as percent goes 0->100.
2. Draw 4 WATCHTOWERS (square towers with pointed roofs) ON the wall.
3. Draw 5 mountain ridges using Bezier curves, in green/brown colors.
4. Draw clouds in sky, sun with rays, birds flying.
5. Foreground: green valley, trees, small worker figures.
6. Captions at bottom changing 5 times.

=== GENERAL RULE FOR ANY TOPIC ===
- The main subject must occupy at least 50% of the frame.
- It must be positioned CORRECTLY relative to its environment.
- Use gradients, shadows, and glow effects.
- Add camera zoom/pan.
- Fill the ENTIRE frame, no blank areas.
- Minimum 400 lines of detailed JavaScript.

=== TIMING RULES (VERY IMPORTANT) ===
- The main subject MUST grow continuously from 0% to 100% of the video duration.
- Do NOT finish building it at 50% or 60%. It must complete exactly at percent=100.
- Use formula: progress = percent / 100; then scale your growth by progress.
- For "Great Wall of China": wallEndX = progress * width. At percent=100, wall reaches the right edge.
- Workers/people should move smoothly left-to-right, NOT bounce up and down.

=== CAPTIONS (MANDATORY) ===
You MUST include text captions that change over time.
Use ctx.fillText() inside setAnimationTime to draw text on the canvas.
Example:
  ctx.fillStyle = '#ffffff';
  ctx.font = 'bold 28px Arial';
  ctx.textAlign = 'center';
  ctx.fillText(captionText, width/2, height - 60);
Caption text must change at percent 0, 20, 40, 60, 80.

=== TECHNICAL ===
- window.VIDEO_DURATION = {duration};
- window.VIDEO_FPS = 30;
- window.VIDEO_WIDTH = {width};
- window.VIDEO_HEIGHT = {height};
- window.setAnimationTime = function(percent) {{ ... }};
- percent is a number from 0 to 100 (NOT 0 to 1).
- NO requestAnimationFrame, NO setInterval, NO CSS animations.
- Use Canvas 2D API only. Canvas size = {width}x{height}.
- Output ONLY raw HTML code, no markdown, no explanations.
"""

            groq_url = "https://api.groq.com/openai/v1/chat/completions"
            headers = {
                "Authorization": f"Bearer {GROQ_API_KEY}",
                "Content-Type": "application/json"
            }
            payload = {
                "model": "openai/gpt-oss-120b",
                "messages": [
                    {"role": "system", "content": "You are an expert HTML5 Canvas animator. Output only raw HTML code."},
                    {"role": "user", "content": system_prompt}
                ],
                "max_tokens": 8192,
                "temperature": 0.7
            }
            resp = requests.post(groq_url, headers=headers, json=payload)

            if resp.status_code != 200:
                st.error(f"Groq API error: {resp.status_code} - {resp.text}")
                st.stop()

            data = resp.json()

            raw = None
            if "choices" in data:
                raw = data["choices"][0]["message"]["content"]

            if not raw:
                last_error = "Empty response"
                continue

            raw = raw.replace("```html", "").replace("```", "")
            if raw.strip().lower().startswith("html"):
                raw = raw.strip()[4:]
            raw = raw.strip()

            valid, reason = validate_code(raw, topic)
            if valid:
                html_code = raw
                break
            else:
                last_error = reason
                st.warning(f"Attempt {attempt+1} rejected: {reason}")

    if not html_code:
        st.error(f"AI failed to generate valid code after 3 attempts. Last error: {last_error}")
        st.stop()

    st.success(f"Animation code generated! ({len(html_code)} characters)")

    # ===== Step 2: Encode HTML to base64 =====
    encoded = base64.b64encode(html_code.encode("utf-8")).decode("utf-8")

    # ===== Step 3: Trigger GitHub Actions =====
    with st.spinner("Sending to GitHub Actions..."):
        dispatch_url = f"https://api.github.com/repos/{GITHUB_REPO}/actions/workflows/render.yml/dispatches"
        headers_gh = {
            "Authorization": f"token {GITHUB_TOKEN}",
            "Accept": "application/vnd.github+json"
        }
        body = {
            "ref": "main",
            "inputs": {"html_code": encoded}
        }
        r = requests.post(dispatch_url, headers=headers_gh, json=body)
        if r.status_code != 204:
            st.error(f"GitHub API error: {r.status_code} - {r.text}")
            st.stop()

    st.info("Rendering started. Please wait...")

    # ===== Step 4: Wait for workflow =====
    runs_url = f"https://api.github.com/repos/{GITHUB_REPO}/actions/workflows/render.yml/runs?per_page=1"
    run_id = None
    for _ in range(30):
        time.sleep(5)
        rr = requests.get(runs_url, headers=headers_gh).json()
        if rr.get("workflow_runs"):
            latest = rr["workflow_runs"][0]
            if latest["status"] in ["queued", "in_progress"]:
                run_id = latest["id"]
                break

    if not run_id:
        st.error("Workflow did not start.")
        st.stop()

    progress = st.progress(0)
    status_text = st.empty()

    for i in range(180):
        time.sleep(5)
        rr = requests.get(f"https://api.github.com/repos/{GITHUB_REPO}/actions/runs/{run_id}", headers=headers_gh).json()
        status = rr.get("status")
        status_text.text(f"Status: {status}")
        progress.progress(min((i + 1) * 100 // 180, 99))
        if status == "completed":
            progress.progress(100)
            break

    # ===== Step 5: Download artifact =====
    with st.spinner("Fetching video artifact..."):
        time.sleep(5)
        art_url = f"https://api.github.com/repos/{GITHUB_REPO}/actions/runs/{run_id}/artifacts"
        arts = requests.get(art_url, headers=headers_gh).json()

        for _ in range(3):
            if arts.get("artifacts"):
                break
            time.sleep(5)
            arts = requests.get(art_url, headers=headers_gh).json()

        if not arts.get("artifacts"):
            st.error("No artifact found. The render may have failed. Check GitHub Actions logs.")
            st.stop()
        art_id = arts["artifacts"][0]["id"]
        zip_url = f"https://api.github.com/repos/{GITHUB_REPO}/actions/artifacts/{art_id}/zip"
        zres = requests.get(zip_url, headers=headers_gh, allow_redirects=True)

    st.success("Video is ready! Download below:")
    st.download_button(
        label="⬇️ Download Video (zip)",
        data=zres.content,
        file_name="output-video.zip",
        mime="application/zip"
    )
