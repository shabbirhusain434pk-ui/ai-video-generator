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

        cf_url = f"https://api.cloudflare.com/client/v4/accounts/{CF_ACCOUNT_ID}/ai/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {CF_API_TOKEN}",
            "Content-Type": "application/json"
        }
        payload = {
            "model": "@cf/meta/llama-3.3-70b-instruct-fp8-fast",
            "messages": [
                {"role": "system", "content": "You are an expert HTML/CSS/JavaScript animator. Output only HTML code."},
                {"role": "user", "content": system_prompt}
            ],
            "max_tokens": 8192
        }
        resp = requests.post(cf_url, headers=headers, json=payload)
        if resp.status_code != 200:
            st.error(f"Cloudflare API error: {resp.status_code} - {resp.text}")
            st.stop()

        data = resp.json()

        # ===== Handle both response formats =====
        html_code = None
        if "choices" in data:
            html_code = data["choices"][0]["message"]["content"]
        elif "result" in data:
            result = data["result"]
            if isinstance(result, dict) and "choices" in result:
                html_code = result["choices"][0]["message"]["content"]
            elif isinstance(result, dict) and "response" in result:
                html_code = result["response"]

        if not html_code:
            st.error(f"Unexpected response format: {data}")
            st.stop()

        # ===== Clean up markdown and leading 'html' word =====
        html_code = html_code.replace("```html", "").replace("```", "")
        if html_code.strip().lower().startswith("html"):
            html_code = html_code.strip()[4:]
        html_code = html_code.strip()

    st.success("Animation code generated!")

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
