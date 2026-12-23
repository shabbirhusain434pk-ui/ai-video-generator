import streamlit as st
import requests
import base64
import time
import json

# ===== Secrets سے keys پڑھیں =====
GEMINI_API_KEY = st.secrets["GEMINI_API_KEY"]
GITHUB_TOKEN = st.secrets["GITHUB_TOKEN"]
GITHUB_REPO = st.secrets["GITHUB_REPO"]  # مثلاً: shabbirhusain434pk-ui/ai-video-generator

st.set_page_config(page_title="AI Video Generator", layout="centered")
st.title("🎬 AI Video Generator")
st.write("سادہ پرامپٹ لکھیں، ویڈیو خود بن جائے گی۔")

# ===== صارف سے ان پٹ =====
topic = st.text_input("موضوع (Topic):", placeholder="مثلاً: How Burj Khalifa was built")
duration = st.number_input("دورانیہ (سیکنڈز):", min_value=5, max_value=300, value=30, step=5)

if st.button("ویڈیو بنائیں"):
    if not topic:
        st.warning("پہلے موضوع لکھیں۔")
        st.stop()

    # ===== قدم 1: Gemini سے HTML کوڈ حاصل کریں =====
    with st.spinner("AI سے HTML کوڈ لکھوایا جا رہا ہے..."):
        system_prompt = f"""
        You are an expert HTML/CSS/JavaScript animator.
        Write a complete, self-contained HTML file for a {duration}-second animation about: "{topic}".
        
        STRICT REQUIREMENTS:
        1. The HTML must include these two lines in a <script> tag at the top:
           window.VIDEO_DURATION = {duration};
           window.VIDEO_FPS = 30;
        2. The HTML must define a global function:
           window.setAnimationTime = function(percent) {{ ... }};
           This function receives a number from 0 to 100 and must update the animation state accordingly (no CSS transitions, no requestAnimationFrame, no setInterval).
        3. All animations must be driven ONLY by setAnimationTime(percent). No real-time animation loops.
        4. Use Canvas or SVG or CSS transforms updated inside setAnimationTime.
        5. Include clear text captions that change over time.
        6. Make it visually impressive (camera movement, zoom, glow, particles).
        7. Output ONLY the HTML code, no explanations, no markdown fences.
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
        # markdown fences ہٹا دیں اگر ہوں
        html_code = html_code.replace("```html", "").replace("```", "").strip()

    st.success("HTML کوڈ تیار ہے!")

    # ===== قدم 2: HTML کو base64 میں بدلیں =====
    encoded = base64.b64encode(html_code.encode("utf-8")).decode("utf-8")

    # ===== قدم 3: GitHub Actions کو trigger کریں =====
    with st.spinner("GitHub Actions کو بھیجا جا رہا ہے..."):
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

    st.info("رینڈرنگ شروع ہو گئی ہے۔ انتظار کریں...")

    # ===== قدم 4: workflow کے مکمل ہونے کا انتظار کریں =====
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
        st.error("Workflow شروع نہیں ہو سکی۔")
        st.stop()

    progress = st.progress(0)
    status_text = st.empty()
    for i in range(120):
        time.sleep(5)
        rr = requests.get(f"https://api.github.com/repos/{GITHUB_REPO}/actions/runs/{run_id}", headers=headers).json()
        status = rr.get("status")
        conclusion = rr.get("conclusion")
        status_text.text(f"Status: {status} ({conclusion or '...'})")
        progress.progress(min((i + 1) * 100 // 120, 99))
        if status == "completed":
            progress.progress(100)
            break

    if conclusion != "success":
        st.error(f"رینڈرنگ ناکام ہو گئی: {conclusion}")
        st.stop()

    # ===== قدم 5: artifact ڈاؤن لوڈ کریں =====
    with st.spinner("ویڈیو ڈاؤن لوڈ ہو رہی ہے..."):
        art_url = f"https://api.github.com/repos/{GITHUB_REPO}/actions/runs/{run_id}/artifacts"
        arts = requests.get(art_url, headers=headers).json()
        if not arts.get("artifacts"):
            st.error("Artifact نہیں ملا۔")
            st.stop()
        art_id = arts["artifacts"][0]["id"]
        zip_url = f"https://api.github.com/repos/{GITHUB_REPO}/actions/artifacts/{art_id}/zip"
        zres = requests.get(zip_url, headers=headers, allow_redirects=True)

    st.success("ویڈیو تیار ہے! ڈاؤن لوڈ کریں:")
    st.download_button(
        label="⬇️ ویڈیو ڈاؤن لوڈ کریں (zip)",
        data=zres.content,
        file_name="output-video.zip",
        mime="application/zip"
    )
