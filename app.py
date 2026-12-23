import streamlit as st
import requests
import base64
import time

# ===== Secrets =====
GEMINI_API_KEY = st.secrets["GEMINI_API_KEY"]
GITHUB_TOKEN = st.secrets["GITHUB_TOKEN"]
GITHUB_REPO = st.secrets["GITHUB_REPO"]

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

    # ===== Step 1: Get HTML from Gemini =====
    with st.spinner("Asking AI to write the animation code..."):
        system_prompt = f"""
        You are an expert HTML/CSS/JavaScript animator.
        Write a complete, self-contained HTML file for a {duration}-second animation about: "{topic}".
        The video resolution is {width}x{height} pixels ({ratio_label}).

        STRICT REQUIREMENTS:
        1. At the top of the <script> tag, include these lines:
           window.VIDEO_DURATION = {duration};
           window.VIDEO_FPS = 30;
           window.VIDEO_WIDTH = {width};
           window.VIDEO_HEIGHT = {height};
        2. Set the body/html size exactly to {width}x{height} pixels with overflow hidden and margin 0.
        3. Define a global function:
           window.setAnimationTime = function(percent) {{ ... }};
           It receives a number from 0 to 100 and must update all animation states accordingly.
        4. NO requestAnimationFrame, NO setInterval, NO CSS transitions or animations driven by time.
           Everything must be driven ONLY by setAnimationTime(percent).
        5. Use Canvas (with exact {width}x{height} size) or SVG or DOM elements positioned absolutely.
        6. Include clear text captions that change over time.
        7. Make it visually impressive: camera movement, zoom, glow, particles, smooth motion.
        8. Output ONLY the HTML code. No explanations, no markdown fences.
        """

        gemini_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={GEMINI_API_KEY}"
        payload = {
            "contents": [{"parts": [{"text": system_prompt}]}],
            "generationConfig": {"temperature": 0.7, "maxOutputTokens": 8192}
        }
        resp = requests.post(gemini_url, json=payload)
        if resp.status_code != 200:
            st.error(f"Gemini API error: {resp.status_code} - {resp.text}")
            st.stop()

        data = resp.json()
        html_code = data["candidates"][0]["content"]["parts"][0]["text"]
        html_code = html_code.replace("```html", "").replace("```", "").strip()

    st.success("Animation code generated!")

    # ===== Step 2: Encode HTML to base64 =====
    encoded = base64.b64encode(html_code.encode("utf-8")).decode("utf-8")

    # ===== Step 3: Trigger GitHub Actions =====
    with st.spinner("Sending to GitHub Actions..."):
        dispatch_url = f"https://api.github.com/repos/{GITHUB_REPO}/actions/workflows/render.yml/dispatches"
        headers = {
            "Authorization": f"token {GITHUB_TOKEN}",
            "Accept": "application/vnd.github+json"
        }
        body = {
            "ref": "main",
            "inputs": {"html_code": encoded}
        }
        r = requests.post(dispatch_url, headers=headers, json=body)
        if r.status_code != 204:
            st.error(f"GitHub API error: {r.status_code} - {r.text}")
            st.stop()

    st.info("Rendering started. Please wait...")

    # ===== Step 4: Wait for workflow =====
    runs_url = f"https://api.github.com/repos/{GITHUB_REPO}/actions/workflows/render.yml/runs?per_page=1"
    run_id = None
    for _ in range(30):
        time.sleep(5)
        rr = requests.get(runs_url, headers=headers).json()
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
        rr = requests.get(f"https://api.github.com/repos/{GITHUB_REPO}/actions/runs/{run_id}", headers=headers).json()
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
        arts = requests.get(art_url, headers=headers).json()
        if not arts.get("artifacts"):
            st.error("No artifact found.")
            st.stop()
        art_id = arts["artifacts"][0]["id"]
        zip_url = f"https://api.github.com/repos/{GITHUB_REPO}/actions/artifacts/{art_id}/zip"
        zres = requests.get(zip_url, headers=headers, allow_redirects=True)

    st.success("Video is ready! Download below:")
    st.download_button(
        label="⬇️ Download Video (zip)",
        data=zres.content,
        file_name="output-video.zip",
        mime="application/zip"
    )
