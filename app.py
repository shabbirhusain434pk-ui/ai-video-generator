
import streamlit as st
import requests
import json
import base64
import time
import re
import zipfile
import io
import uuid
from openai import OpenAI

st.set_page_config(
    page_title="AI Animation Video Generator",
    page_icon="🎬",
    layout="wide"
)

st.title("🎬 AI Animation Video Generator")
st.caption("AI-powered cinematic 2.5D animation studio")

# ==================================================
# CONFIGURATION
# ==================================================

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


# ==================================================
# GROQ CLIENT
# ==================================================

def groq_client():
    if not GROQ_API_KEY:
        raise Exception("GROQ_API_KEY is missing from Streamlit Secrets.")

    return OpenAI(
        api_key=GROQ_API_KEY,
        base_url="https://api.groq.com/openai/v1"
    )


def ask_groq(prompt, max_tokens=12000, temperature=0.6):
    client = groq_client()

    response = client.chat.completions.create(
        model=GROQ_MODEL,
        messages=[
            {
                "role": "system",
                "content": (
                    "You are a professional cinematic storyboard director "
                    "and expert SVG animation developer. Your output must "
                    "follow technical instructions exactly."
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

    result = response.choices[0].message.content

    if not result:
        raise Exception("Groq returned an empty response.")

    return result.strip()


# ==================================================
# STORYBOARD GENERATION
# ==================================================

def extract_json(text):
    text = re.sub(r"^```(?:json)?\s*", "", text.strip())
    text = re.sub(r"\s*```$", "", text)

    start = text.find("{")
    end = text.rfind("}")

    if start < 0 or end < 0:
        raise Exception("AI did not return valid storyboard JSON.")

    return json.loads(text[start:end + 1])


def create_storyboard(user_prompt, duration):
    scene_count = max(5, min(10, round(duration / 5)))

    prompt = f"""
Create a professional cinematic animation storyboard.

USER VIDEO IDEA:
{user_prompt}

TOTAL DURATION: {duration} seconds.
TARGET SCENES: approximately {scene_count}.

Return valid JSON only, using this exact structure:

{{
  "title": "Video title",
  "visual_style": "Detailed visual style",
  "color_grade": "Cinematic color grading",
  "characters": [
    {{
      "name": "Character name",
      "appearance": "Detailed consistent appearance"
    }}
  ],
  "scenes": [
    {{
      "scene_number": 1,
      "start": 0,
      "end": 5,
      "description": "What happens in this scene",
      "background": "Detailed environment",
      "midground": "Middle distance objects",
      "foreground": "Foreground objects",
      "character_actions": "Detailed character movements",
      "camera": "Camera movement and composition",
      "lighting": "Lighting and shadows",
      "atmosphere": "Environmental effects"
    }}
  ]
}}

STORYBOARD RULES:

- Cover the entire video duration.
- Scene timings must be continuous and non-overlapping.
- The first scene must begin at 0 seconds.
- The final scene must end at exactly {duration} seconds.
- Every scene must have meaningful visual action.
- Maintain identical character appearance across scenes.
- Give each scene a clear visual composition.
- Include foreground, midground and background details.
- Include camera pans, zooms and perspective changes.
- Make the story visually engaging from beginning to end.
- Avoid static scenes and empty backgrounds.
- Keep the original user idea as the central story.
- Do not add explanations outside the JSON.
"""

    result = ask_groq(
        prompt,
        max_tokens=5000,
        temperature=0.5
    )

    storyboard = extract_json(result)

    scenes = storyboard.get("scenes", [])

    if not scenes:
        raise Exception("Storyboard contains no scenes.")

    return storyboard


# ==================================================
# HTML GENERATION
# ==================================================

def clean_html_response(html):
    html = html.strip()

    html = re.sub(
        r"^```(?:html)?\s*",
        "",
        html,
        flags=re.IGNORECASE
    )

    html = re.sub(r"\s*```$", "", html)

    return html.strip()


def validate_animation_html(html):
    if "<html" not in html.lower():
        raise Exception("Generated HTML document is incomplete.")

    if "setAnimationTime" not in html:
        raise Exception("Missing window.setAnimationTime() function.")

    if "<svg" not in html.lower():
        raise Exception("Generated animation does not contain SVG.")

    forbidden_patterns = [
        r"\bctx\b",
        r"CanvasRenderingContext2D",
        r"\.getContext\s*\(",
        r"\.appendChild\s*\(",
        r"\.insertBefore\s*\("
    ]

    for pattern in forbidden_patterns:
        if re.search(pattern, html, re.IGNORECASE):
            raise Exception(
                "Generated HTML contains a prohibited animation "
                "construct: " + pattern
            )

    required_variables = [
        "VIDEO_DURATION",
        "VIDEO_WIDTH",
        "VIDEO_HEIGHT",
        "VIDEO_FPS"
    ]

    for variable in required_variables:
        if variable not in html:
            raise Exception(
                f"Missing required video setting: {variable}"
            )

    return True


def create_animation_html(storyboard, duration, width, height, fps):
    storyboard_json = json.dumps(
        storyboard,
        ensure_ascii=False,
        indent=2
    )

    prompt = f"""
You are an expert cinematic SVG animation developer.

Create a complete, beautiful, production-quality HTML5 animation.

STORYBOARD:
{storyboard_json}

VIDEO SETTINGS:
Duration: {duration} seconds
Width: {width}
Height: {height}
FPS: {fps}

==================================================
MANDATORY TECHNICAL ARCHITECTURE
==================================================

IMPORTANT: Use SVG-based animation only.

DO NOT USE:
- HTML Canvas.
- canvas elements.
- getContext().
- CanvasRenderingContext2D.
- A variable named ctx.
- appendChild().
- insertBefore().
- Dynamic creation of DOM elements.
- External JavaScript libraries.
- External images or network resources.
- Remote fonts or external assets.

Create the complete visual scene directly in the HTML using
inline SVG elements, CSS and JavaScript.

All characters, backgrounds, objects, scenery and effects
must be included directly in the SVG markup.

Use SVG groups, paths, gradients, filters, clipping paths,
shapes and layered artwork to create detailed visuals.

Do not create simple placeholder rectangles as the main artwork.

==================================================
VISUAL QUALITY
==================================================

Create a premium cinematic 2.5D animated short film.

Use:
- Detailed illustrated characters with expressive faces.
- Beautiful layered environments.
- Rich foreground, middle-ground and background.
- Parallax depth and perspective.
- Cinematic camera pans and zooms.
- Natural shadows and realistic lighting.
- Atmospheric fog, particles and environmental effects.
- Detailed trees, buildings, landscapes and objects where appropriate.
- Smooth character movements and meaningful actions.
- Carefully composed cinematic scenes.
- Visually rich backgrounds with no empty-looking frames.

Use a premium natural cinematic color grade:
rich natural colors, balanced exposure, detailed shadows,
warm highlights, realistic environmental tones and controlled contrast.

Avoid washed-out colors, muddy shadows, excessive saturation,
flat compositions and overly dark scenes.

Maintain consistent character design throughout the video.

==================================================
ANIMATION TIMELINE
==================================================

The animation must be controlled by a deterministic timeline.

Define these exact global variables:

window.VIDEO_DURATION = {duration};
window.VIDEO_WIDTH = {width};
window.VIDEO_HEIGHT = {height};
window.VIDEO_FPS = {fps};

Implement:

window.setAnimationTime = function(percent) {{
    // Update every animated SVG element based on percent.
}};

The percent parameter ranges from 0 to 100.

CRITICAL:
Every call to setAnimationTime() must independently calculate
the correct visual state for that exact percentage.

Do not depend on previous animation frames.
Do not depend on real-time animation progression.
Do not use setInterval().
Do not use setTimeout().
Do not rely on requestAnimationFrame() to advance the story.

Calculate positions, rotations, scales, camera movements,
opacity, character actions and scene transitions directly
from the supplied percentage.

==================================================
JAVASCRIPT SAFETY
==================================================

- Declare all variables before using them.
- Do not use undeclared variables.
- Do not use a variable before its initialization.
- Do not use ctx anywhere.
- Do not use canvas.
- Do not use appendChild or insertBefore.
- Do not access missing HTML elements.
- Do not dynamically construct DOM elements.
- Keep all SVG elements present in the original HTML.
- Animate existing SVG elements using attributes and styles.
- Ensure setAnimationTime() can be called hundreds of times.
- Ensure no JavaScript errors occur during repeated calls.

Use safe references to existing SVG elements.

==================================================
RENDERER COMPATIBILITY
==================================================

The animation will be rendered by headless Chromium.

The HTML must:
- Work without internet access.
- Render at exactly {width}x{height}.
- Fill the complete viewport.
- Avoid browser UI and scrollbars.
- Load all artwork immediately.
- Work with Puppeteer page.setContent().
- Support frame-by-frame screenshots.
- Produce a complete visual frame at every timeline position.

Return one complete HTML document.

The final document must include:
<html>, <head>, <body>, inline <style>,
an inline SVG scene, and the timeline JavaScript.

Do not return Markdown.
Do not explain your work.
Return ONLY the complete HTML source code.
"""

    html = ask_groq(
        prompt,
        max_tokens=16000,
        temperature=0.4
    )

    html = clean_html_response(html)

    validate_animation_html(html)

    return html


# ==================================================
# GITHUB API
# ==================================================

def github_headers():
    return {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28"
    }


def dispatch_workflow(
    html_code,
    duration,
    width,
    height,
    fps,
    request_id,
    artifact_name
):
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
        "GitHub Actions did not start the requested rendering job."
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

        progress.progress(
            min(95, int((elapsed / timeout) * 100))
        )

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
                f"GitHub video rendering failed. "
                f"Conclusion: {conclusion}. "
                f"Run: {run.get('html_url', '')}"
            )

        time.sleep(8)

    raise Exception("Video rendering timed out.")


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
            f"Could not retrieve artifacts: {response.text}"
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
        raise Exception("Rendered video artifact was not found.")

    file_response = requests.get(
        selected["archive_download_url"],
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


# ==================================================
# STREAMLIT INTERFACE
# ==================================================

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
        "A curious little fox discovers a magical doorway "
        "inside an ancient forest..."
    ),
    height=150
)

generate = st.button(
    "🎬 Generate Animation Video",
    type="primary",
    use_container_width=True
)


# ==================================================
# GENERATION PIPELINE
# ==================================================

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
        st.error("GITHUB_REPO must use owner/repository format.")
        st.stop()

    try:

        # STEP 1: STORYBOARD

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

        # STEP 2: SVG ANIMATION HTML

        with st.spinner("Building cinematic SVG animation..."):
            html_code = create_animation_html(
                storyboard,
                duration,
                width,
                height,
                fps
            )

        st.success(
            f"Animation HTML validated successfully "
            f"({len(html_code):,} characters)."
        )

        with st.expander("HTML Validation"):
            st.write("SVG animation: Passed")
            st.write("Canvas usage: Not allowed")
            st.write("ctx variable: Not allowed")
            st.write("Dynamic DOM creation: Not allowed")
            st.write("Animation controller: Found")
            st.write("HTML document: Validated")

        # STEP 3: GITHUB DISPATCH

        request_id = f"animation-{uuid.uuid4().hex[:12]}"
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

        # STEP 4: FIND RUN

        with st.spinner("Waiting for GitHub rendering job..."):
            run_id = find_workflow_run(request_id)

        # STEP 5: RENDER

        wait_for_workflow(run_id)

        # STEP 6: DOWNLOAD MP4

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
