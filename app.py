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

    caption_keywords = ["filltext", "caption", "textcontent", "innertext"]
    if not any(k in code_lower for k in caption_keywords):
        return False, "No caption/text found in code"

    bg_keywords = ["createlineargradient", "fillrect(0, 0", "fillrect(0,0", "background"]
    if not any(k in code_lower for k in bg_keywords):
        return False, "No background fill found (black gaps risk)"

    if "function" not in code_lower:
        return False, "No functions found (code too simple)"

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

    # ===== Step 1: Get HTML from Groq (with validation + retry + feedback) =====
    html_code = None
    last_error = ""

    # Universal rules to apply to every topic
    universal_rules = f"""
=== UNIVERSAL RULES (APPLY TO EVERY TOPIC) ===
1. FILL THE ENTIRE CANVAS: First fill the whole canvas with a background gradient (sky, space, water, etc.). No pixel should remain black or empty.
2. DRAW ORDER: Always draw from back to front:
   - Sky/background -> distant mountains/buildings -> main subject -> foreground -> text
3. CONNECT ELEMENTS: The main subject must TOUCH its base. E.g. wall sits on mountain, building sits on ground. NO floating elements, NO gaps.
4. USE SHARED COORDINATE FUNCTIONS: If something sits on a surface, define a function like surfaceY(x) and use it for BOTH the surface and the object on top. This guarantees no black gaps.
5. NO BLACK GAPS: After drawing, the frame must have ZERO black pixels (unless the topic is about space/night). If a gap appears, fill it with sky/ground color.
6. TEXT ALWAYS VISIBLE: Captions must use a contrasting color (white text with dark shadow, or black text with white background) so they are always readable.
7. CONTRAST: Ensure the main subject is clearly visible against its background (different color/value).
8. TIMING: The main subject MUST grow continuously from percent=0 to percent=100. Do NOT finish early.
9. CAMERA: Add smooth zoom/pan driven by percent.
10. NO requestAnimationFrame, NO setInterval, NO CSS animations. Everything driven by setAnimationTime(percent).
11. Output ONLY raw HTML code. No markdown, no explanations, no "html" prefix.
"""

    for attempt in range(3):
        with st.spinner(f"Asking Groq to write the animation code (attempt {attempt+1}/3)..."):
            feedback_text = ""
            if last_error:
                feedback_text = f"\n\nPREVIOUS ATTEMPT FAILED: {last_error}\nFIX THIS ISSUE IN THE NEW CODE.\n"

            system_prompt = f"""
You are an expert HTML5 Canvas animator.
Create a DETAILED, CINEMATIC animation about: "{topic}".
Duration: {duration}s. Resolution: {width}x{height}.
{universal_rules}
{feedback_text}
=== TECHNICAL ===
- window.VIDEO_DURATION = {duration};
- window.VIDEO_FPS = 30;
- window.VIDEO_WIDTH = {width};
- window.VIDEO_HEIGHT = {height};
- window.setAnimationTime = function(percent) {{ ... }};
- percent is a number from 0 to 100 (NOT 0 to 1).
- Canvas 2D API only. Canvas size = {width}x{height}.
- Minimum 400 lines of detailed JavaScript.
- Output ONLY raw HTML code.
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
