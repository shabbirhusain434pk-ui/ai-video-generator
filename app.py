import streamlit as st
import requests
import json
import base64
import time
import re
import zipfile
import io
from openai import OpenAI

st.set_page_config(
    page_title="AI Animation Video Generator",
    page_icon="🎬",
    layout="wide"
)

st.title("🎬 AI Animation Video Generator")
st.caption("Create storyboard-driven 2.5D animated videos with AI.")

# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

def get_secret(name, default=""):
    try:
        return st.secrets.get(name, default)
    except Exception:
        return default

GROQ_API_KEY = get_secret("GROQ_API_KEY")
GITHUB_TOKEN = get_secret("GITHUB_TOKEN")
GITHUB_REPO = get_secret("GITHUB_REPO")
GROQ_MODEL = get_secret("GROQ_MODEL", "openai/gpt-oss-120b")
GITHUB_BRANCH = get_secret("GITHUB_BRANCH", "main")
GITHUB_WORKFLOW = get_secret("GITHUB_WORKFLOW", "render.yml")

GITHUB_API = "https://api.github.com"

# --------------------------------------------------
# GITHUB HELPERS
# --------------------------------------------------

def github_headers():
    return {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28"
    }


def dispatch_workflow(html_code, duration, width, height, fps, request_id, artifact_name):
    url = (
        f"{GITHUB_API}/repos/{GITHUB_REPO}/actions/"
        f"workflows/{GITHUB_WORKFLOW}/dispatches"
    )

    encoded_html = base64.b64encode(
        html_code.encode("utf-8")
    ).decode("ascii")

    payload = {
        "ref": GITHUB_BRANCH,
        "inputs": {
            "html_code": encoded_html,
            "request_id": request_id,
            "duration": str(duration),
            "width": str(width),
            "height": str(height),
            "fps": str(fps),
            "artifact_name": artifact_name
        }
    }

    response = requests.post(
        url,
        headers=github_headers(),
        json=payload,
        timeout=60
    )

    if response.status_code != 204:
        raise Exception(
            f"GitHub workflow dispatch failed "
            f"({response.status_code}): {response.text}"
        )


def find_workflow_run(request_id, timeout=180):
    url = (
        f"{GITHUB_API}/repos/{GITHUB_REPO}/actions/"
        f"workflows/{GITHUB_WORKFLOW}/runs"
    )

    start = time.time()

    while time.time() - start < timeout:
        response = requests.get(
            url,
            headers=github_headers(),
            params={
                "branch": GITHUB_BRANCH,
                "event": "workflow_dispatch",
                "per_page": 30
            },
            timeout=30
        )

        if response.status_code != 200:
            raise Exception(
                f"Could not check workflow runs: {response.text}"
            )

        runs = response.json().get("workflow_runs", [])

        for run in runs:
            if request_id in str(run.get("display_title", "")):
                return run["id"]

        time.sleep(5)

    raise Exception(
        "GitHub Actions نے ویڈیو رینڈرنگ شروع نہیں کی۔ "
        "کچھ دیر بعد دوبارہ کوشش کریں۔"
    )


def wait_for_workflow(run_id, timeout=1800):
    url = f"{GITHUB_API}/repos/{GITHUB_REPO}/actions/runs/{run_id}"
    start = time.time()

    progress = st.progress(0)
    status_text = st.empty()

    while time.time() - start < timeout:
        response = requests.get(
            url,
            headers=github_headers(),
            timeout=30
        )

        if response.status_code != 200:
            raise Exception(
                f"Could not check render status: {response.text}"
            )

        run = response.json()
        status = run.get("status")
        conclusion = run.get("conclusion")

        elapsed = int(time.time() - start)
        progress.progress(min(95, int((elapsed / timeout) * 100)))

        status_text.info(
            f"Rendering video on GitHub Actions... "
            f"Status: {status} | Time: {elapsed}s"
        )

        if status == "completed":
            progress.progress(100)

            if conclusion == "success":
                status_text.success("Video rendering completed!")
                return

            raise Exception(
                "GitHub video rendering failed. "
                f"Workflow conclusion: {conclusion}. "
                f"Run details: {run.get('html_url', '')}"
            )

        time.sleep(8)

    raise Exception("Video rendering timed out. Please try again.")


def download_video_artifact(run_id, artifact_name):
    url = (
        f"{GITHUB_API}/repos/{GITHUB_REPO}/actions/"
        f"runs/{run_id}/artifacts"
    )

    response = requests.get(
        url,
        headers=github_headers(),
        timeout=30
    )

    if response.status_code != 200:
        raise Exception(
            f"Could not retrieve artifact: {response.text}"
        )

    artifacts = response.json().get("artifacts", [])

    selected = next(
        (
            item for item in artifacts
            if item.get("name") == artifact_name
            and not item.get("expired", False)
        ),
        None
    )

    if not selected:
        raise Exception(
            "Video artifact was not found. "
            "Check the GitHub Actions run."
        )

    download_url = selected["archive_download_url"]

    file_response = requests.get(
        download_url,
        headers=github_headers(),
        timeout=180
    )

    if file_response.status_code != 200:
        raise Exception(
            f"Artifact download failed: {file_response.text}"
        )

    with zipfile.ZipFile(io.BytesIO(file_response.content)) as archive:
        mp4_files = [
            name for name in archive.namelist()
            if name.lower().endswith(".mp4")
        ]

        if not mp4_files:
            raise Exception("No MP4 video found in the artifact.")

        return archive.read(mp4_files[0])


# --------------------------------------------------
# GROQ AI HELPERS
# --------------------------------------------------

def groq_client():
    if not GROQ_API_KEY:
        raise Exception("GROQ_API_KEY is missing from Streamlit Secrets.")

    return OpenAI(
        api_key=GROQ_API_KEY,
        base_url="https://api.groq.com/openai/v1"
    )


def ask_groq(prompt, max_tokens=12000, temperature=0.7):
    client = groq_client()

    response = client.chat.completions.create(
        model=GROQ_MODEL,
        messages=[
            {
                "role": "system",
                "content": (
                    "You are an expert cinematic animation director, "
                    "storyboard artist, 2.5D animation engineer, "
                    "and creative HTML animation developer."
                )
            },
            {
                "role": "user",
                "content": prompt
            }
        ],
        temperature=temperature,
        max_tokens=max_tokens
    )

    return response.choices[0].message.content.strip()


def extract_json(text):
    text = re.sub(r"^```(?:json)?\s*", "", text.strip())
    text = re.sub(r"\s*```$", "", text)

    start = text.find("{")
    end = text.rfind("}")

    if start == -1 or end == -1:
        raise Exception("AI did not return valid storyboard JSON.")

    return json.loads(text[start:end + 1])


def create_storyboard(user_prompt, duration):
    prompt = f"""
Create a professional storyboard in valid JSON for a cinematic
2.5D animated video.

USER'S VIDEO IDEA:
{user_prompt}

TOTAL VIDEO DURATION: {duration} seconds.

Return JSON only, using this structure:

{{
  "title": "Video title",
  "visual_style": "Detailed visual style",
  "color_grade": "Color grading description",
  "scenes": [
    {{
      "scene_number": 1,
      "start": 0,
      "end": 5,
      "description": "What happens visually",
      "background": "Detailed environment",
      "foreground": "Foreground elements",
      "characters": [
        {{
          "name": "Character name",
          "appearance": "Detailed appearance",
          "action": "Character movement and expression"
        }}
      ],
      "camera": "Camera movement and framing",
      "lighting": "Lighting direction and mood",
      "effects": "Atmosphere, particles, depth and effects"
    }}
  ]
}}

IMPORTANT:
- Create enough scenes to cover the complete duration.
- Scene timings must be continuous and must not overlap.
- Make every scene visually active and meaningful.
- Maintain consistent character designs and environments.
- Use cinematic composition and layered 2.5D depth.
- Include foreground, middle-ground and background layers.
- Use camera movement, parallax, perspective and depth.
- Give the story a clear beginning, development and ending.
- Do not add explanations outside the JSON.
"""

    result = ask_groq(prompt, max_tokens=5000, temperature=0.6)
    storyboard = extract_json(result)

    if not storyboard.get("scenes"):
        raise Exception("The storyboard contains no scenes.")

    return storyboard


def create_animation_html(storyboard, duration, width, height, fps):
    storyboard_json = json.dumps(
        storyboard,
        ensure_ascii=False,
        indent=2
    )

    prompt = f"""
You are an expert HTML5 cinematic animation developer.

Create a complete, self-contained HTML animation using the storyboard below.

STORYBOARD:
{storyboard_json}

VIDEO SETTINGS:
Duration: {duration} seconds
Width: {width}
Height: {height}
FPS: {fps}

OUTPUT REQUIREMENTS:

1. Return a complete HTML document only. No Markdown fences.
2. Use HTML, CSS, SVG and JavaScript. Do not use external assets,
   external libraries, remote images or network requests.
3. Create a polished cinematic 2.5D animation, not simple stick figures
   or basic flat drawings.
4. Use detailed layered environments, illustrated characters,
   foreground objects, middle-ground elements and distant backgrounds.
5. Use parallax movement, camera pans, zooms, depth, shadows,
   lighting, atmospheric perspective and smooth motion.
6. Animate characters and objects with meaningful actions.
7. Use carefully composed scenes with visual continuity.
8. Use rich natural cinematic colors, balanced exposure, detailed shadows,
   warm highlights, realistic environmental tones and controlled contrast.
9. Avoid washed-out colors, muddy shadows, excessive saturation
   and overly dark scenes.
10. Use smooth animation and transitions between storyboard scenes.
11. Make the visual content fill the video frame.
12. Do not display browser controls, UI panels or debugging information.

CRITICAL RENDERER COMPATIBILITY:

The HTML MUST define these JavaScript globals:

window.VIDEO_DURATION = {duration};
window.VIDEO_WIDTH = {width};
window.VIDEO_HEIGHT = {height};
window.VIDEO_FPS = {fps};

The HTML MUST implement:

window.setAnimationTime = function(percent) {{
    // Set the entire animation to the requested timeline position.
    // percent ranges from 0 to 1.
}};

The renderer will call setAnimationTime repeatedly to capture
individual frames. Therefore, the animation MUST be deterministic:
each call must display the correct frame for that exact timeline position,
regardless of previous calls.

Do not rely only on real-time requestAnimationFrame progression.
Use the supplied percent value to calculate scene timing, object positions,
camera positions and animation states.

Ensure the page renders correctly at the exact requested video dimensions.
Wait for fonts and all local visual elements to be ready immediately.
The final HTML must work in headless Chromium.

Return ONLY the complete HTML source code.
"""

    html = ask_groq(
        prompt,
        max_tokens=16000,
        temperature=0.5
    )

    html = re.sub(r"^```(?:html)?\s*", "", html.strip())
    html = re.sub(r"\s*```$", "", html)

    if "<html" not in html.lower() or "setAnimationTime" not in html:
        raise Exception(
            "AI generated HTML is incomplete or missing setAnimationTime()."
        )

    return html


# --------------------------------------------------
# USER INTERFACE
# --------------------------------------------------

with st.sidebar:
    st.header("⚙️ Video Settings")

    duration = st.selectbox(
        "Video Duration",
        [15, 20, 30, 45, 60],
        index=2
    )

    resolution = st.selectbox(
        "Resolution",
        ["1280x720", "1920x1080"],
        index=0
    )

    fps = st.selectbox(
        "Frames Per Second",
        [24, 30],
        index=0
    )

    width, height = map(int, resolution.split("x"))

    st.divider()
    st.caption("Powered by Groq AI and GitHub Actions.")

video_prompt = st.text_area(
    "Describe your animation video",
    placeholder=(
        "Example: A brave young explorer discovers an ancient "
        "hidden city deep inside a mysterious jungle..."
    ),
    height=150
)

generate = st.button(
    "🎬 Generate Animation Video",
    type="primary",
    use_container_width=True
)

# --------------------------------------------------
# GENERATION PIPELINE
# --------------------------------------------------

if generate:
    if not video_prompt.strip():
        st.warning("Please enter your video idea.")
        st.stop()

    if not GROQ_API_KEY:
        st.error("GROQ_API_KEY is missing from Streamlit Secrets.")
        st.stop()

    if not GITHUB_TOKEN or not GITHUB_REPO:
        st.error("GitHub credentials are missing from Streamlit Secrets.")
        st.stop()

    if "/" not in GITHUB_REPO:
        st.error("GITHUB_REPO must use the format owner/repository.")
        st.stop()

    try:
        with st.spinner("Creating cinematic storyboard..."):
            storyboard = create_storyboard(
                video_prompt.strip(),
                duration
            )

        st.success(
            f"Storyboard created: {len(storyboard['scenes'])} scenes"
        )

        with st.expander("View Storyboard"):
            st.json(storyboard)

        with st.spinner("Building 2.5D animation HTML..."):
            html_code = create_animation_html(
                storyboard,
                duration,
                width,
                height,
                fps
            )

        st.success(
            f"Animation HTML created successfully "
            f"({len(html_code):,} characters)."
        )

        request_id = f"animation-{int(time.time())}"
        artifact_name = f"video-{request_id}"

        with st.spinner("Sending animation to GitHub Actions..."):
            dispatch_workflow(
                html_code=html_code,
                duration=duration,
                width=width,
                height=height,
                fps=fps,
                request_id=request_id,
                artifact_name=artifact_name
            )

        st.success("GitHub rendering workflow started.")

        with st.spinner("Waiting for GitHub rendering job..."):
            run_id = find_workflow_run(request_id)

        wait_for_workflow(run_id)

        with st.spinner("Downloading completed video..."):
            video_bytes = download_video_artifact(
                run_id,
                artifact_name
            )

        st.success("Your animation video is ready!")

        st.video(video_bytes)

        st.download_button(
            label="⬇️ Download MP4 Video",
            data=video_bytes,
            file_name="ai_animation_video.mp4",
            mime="video/mp4",
            use_container_width=True
        )

    except Exception as error:
        st.error(f"Generation failed: {error}")
