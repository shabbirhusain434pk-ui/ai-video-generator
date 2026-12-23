import streamlit as st
import requests
import base64
import time

# ===== Secrets =====
CF_API_TOKEN = st.secrets["CF_API_TOKEN"].replace("\n", "").replace(" ", "").strip()
CF_ACCOUNT_ID = st.secrets["CF_ACCOUNT_ID"].replace("\n", "").replace(" ", "").strip()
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

# ===== Inputs =====
topic = st.text_input("Topic:", placeholder="e.g. How Burj Khalifa was built")
ratio_label = st.selectbox("Aspect Ratio:", list(RATIOS.keys()))
duration = st.number_input("Duration (seconds):", min_value=5, max_value=300, value=30, step=5)

if st.button("Generate Video"):
    if not topic:
        st.warning("Please enter a topic first.")
        st.stop()

    width, height = RATIOS[ratio_label]

    # ===== Step 1: Get HTML from Cloudflare Workers AI =====
    html_code = None

    for attempt in range(3):
        with st.spinner(f"Asking AI to write the animation code (attempt {attempt+1}/3)..."):
            system_prompt = f"""
You are a professional medical illustrator and HTML5 Canvas artist.
Create a STUNNING, DETAILED, FULL-SCREEN animation of: "{topic}".
Resolution: {width}x{height}. Duration: {duration}s.

=== MANDATORY VISUAL ELEMENTS ===
1. FILL THE ENTIRE CANVAS. The main subject must occupy at least 60% of the frame.
2. Draw a detailed anatomical human heart in the center:
   - Two atria (upper chambers) in dark red
   - Two ventricles (lower chambers) in bright red
   - Aorta (large curved artery) in red
   - Pulmonary artery in blue
   - Superior and inferior vena cava in blue
   - Heart valves (small white flaps)
   - Coronary arteries (thin red lines on the surface)
   - Textured muscle fibers (many small lines)
3. Background: dark blue-to-black medical gradient with glowing particles, a faint human body silhouette, and ECG heartbeat line.
4. Animate blood flow:
   - Blue deoxygenated blood enters from vena cava into right atrium
   - Pumps to right ventricle, then to lungs (show lung shapes on sides)
   - Red oxygenated blood returns to left atrium, pumps to left ventricle
   - Aorta shoots red blood out to the body
   - Show arrows/particles moving along these paths as percent goes 0→100
5. Add a beating scale animation: heart pulses larger/smaller smoothly.
6. Add text captions at bottom that change 5+ times:
   "Deoxygenated blood enters...", "Right atrium contracts...", "Blood goes to lungs...", etc.
7. Add a moving camera: slow zoom in, slight pan.

=== TECHNICAL ===
1. At top of <script>:
   window.VIDEO_DURATION = {duration};
   window.VIDEO_FPS = 30;
   window.VIDEO_WIDTH = {width};
   window.VIDEO_HEIGHT = {height};
2. Body/html exactly {width}x{height}px, margin 0, overflow hidden.
3. window.setAnimationTime = function(percent) {{ ... }};  // 0 to 100
4. NO requestAnimationFrame, NO setInterval, NO CSS animations.
5. Use Canvas 2D API. Canvas = {width}x{height}.
6. Minimum 600 lines of detailed JavaScript.
7. Output ONLY raw HTML. No markdown, no "html" prefix.
"""

            cf_url = f"https://api.cloudflare.com/client/v4/accounts/{CF_ACCOUNT_ID}/ai/v1/chat/completions"
            headers = {
                "Authorization": f"Bearer {CF_API_TOKEN}",
                "Content-Type": "application/json"
            }
            payload = {
                "model": "@cf/qwen/qwen2.5-coder-32b-instruct",
                "messages": [
                    {"role": "system", "content": "You are an expert HTML5 Canvas animator. Output only raw HTML code."},
                    {"role": "user", "content": system_prompt}
                ],
                "max_tokens": 8192
            }
            resp = requests.post(cf_url, headers=headers, json=payload)

            if resp.status_code != 200:
                st.error(f"Cloudflare API error: {resp.status_code} - {resp.text}")
                st.stop()

            data = resp.json()

            # ===== Handle response formats =====
            raw = None
            if "choices" in data:
                raw = data["choices"][0]["message"]["content"]
            elif "result" in data:
                result = data["result"]
                if isinstance(result, dict) and "choices" in result:
                    raw = result["choices"][0]["message"]["content"]
                elif isinstance(result, dict) and "response" in result:
                    raw = result["response"]

            if not raw:
                st.warning("Empty response, retrying...")
                continue

            # ===== Clean up =====
            raw = raw.replace("```html", "").replace("```", "")
            if raw.strip().lower().startswith("html"):
                raw = raw.strip()[4:]
            raw = raw.strip()

            # ===== Validate =====
            if len(raw) > 3000 and "setAnimationTime" in raw and "<canvas" in raw.lower():
                html_code = raw
                break
            else:
                st.warning(f"AI code too simple (attempt {attempt+1}), retrying...")

    if not html_code:
        st.error("AI failed to generate a detailed animation code after 3 attempts.")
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
    conclusion = None

    for i in range(180):
        time.sleep(5)
        rr = requests.get(f"https://api.github.com/repos/{GITHUB_REPO}/actions/runs/{run_id}", headers=headers_gh).json()
        status = rr.get("status")
        conclusion = rr.get("conclusion")
        status_text.text(f"Status: {status} ({conclusion or '...'})")
        progress.progress(min((i + 1) * 100 // 180, 99))
        if status == "completed":
            progress.progress(100)
            break

    if conclusion != "success":
        st.error(f"Rendering failed: {conclusion}")
        st.stop()

    # ===== Step 5: Download artifact =====
    with st.spinner("Downloading video..."):
        art_url = f"https://api.github.com/repos/{GITHUB_REPO}/actions/runs/{run_id}/artifacts"
        arts = requests.get(art_url, headers=headers_gh).json()
        if not arts.get("artifacts"):
            st.error("No artifact found.")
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
