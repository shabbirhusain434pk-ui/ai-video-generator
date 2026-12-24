
import base64
import json
import re
import time
import uuid
import zipfile
from io import BytesIO
from pathlib import PurePosixPath

import requests
import streamlit as st

st.set_page_config(
    page_title="Hybrid AI Animation Studio",
    page_icon="🎬",
    layout="centered"
)

st.title("🎬 Hybrid AI Animation Studio")
st.caption(
    "Generate a storyboard-driven 2.5D animation and render it as an MP4."
)

# ----------------------------- Configuration -----------------------------

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GITHUB_API = "https://api.github.com"
DEFAULT_MODEL = "openai/gpt-oss-120b"

RATIOS = {
    "Landscape 16:9 (1280×720)": (1280, 720),
    "Landscape 16:9 (1920×1080)": (1920, 1080),
    "Portrait 9:16 (720×1280)": (720, 1280),
    "Square 1:1 (1080×1080)": (1080, 1080),
}


def secret(name, default=""):
    value = st.secrets.get(name, default)
    return str(value).strip() if value is not None else ""


def api_headers(token):
    return {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }


def github_headers(token):
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def groq_chat(api_key, model, messages, max_tokens, temperature=0.65):
    response = requests.post(
        GROQ_URL,
        headers=api_headers(api_key),
        json={
            "model": model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
        },
        timeout=(20, 240),
    )

    if response.status_code != 200:
        raise RuntimeError(
            f"Groq API {response.status_code}: {response.text[:1200]}"
        )

    data = response.json()
    choices = data.get("choices") or []

    if not choices:
        raise RuntimeError(
            f"Groq returned no choices: {json.dumps(data)[:1000]}"
        )

    choice = choices[0]
    content = choice.get("message", {}).get("content") or ""
    finish_reason = choice.get("finish_reason")

    if not content.strip():
        raise RuntimeError("Groq returned an empty response.")

    if finish_reason == "length":
        raise RuntimeError(
            "Groq truncated the response (finish_reason=length). "
            "Reduce scene complexity or use a model/output limit "
            "that supports a longer response."
        )

    return content.strip()


def strip_code_fences(value):
    value = value.strip()
    value = re.sub(
        r"^\s*```(?:html)?\s*",
        "",
        value,
        flags=re.IGNORECASE
    )
    value = re.sub(r"\s*```\s*$", "", value)
    return value.strip()


def validate_html(html):
    low = html.lower()
    problems = []

    if "<!doctype html" not in low and "<html" not in low:
        problems.append(
            "The response does not look like a complete HTML document."
        )

    if "<canvas" not in low:
        problems.append("No HTML canvas element was found.")

    if "setanimationtime" not in low:
        problems.append(
            "window.setAnimationTime(percent) is missing."
        )

    if (
        "video_duration" not in low
        or "video_width" not in low
        or "video_height" not in low
    ):
        problems.append(
            "VIDEO_DURATION / VIDEO_WIDTH / VIDEO_HEIGHT "
            "configuration is incomplete."
        )

    if len(html) < 2500:
        problems.append(
            "The generated HTML is unusually short."
        )

    if not re.search(r"<script[\s>]", low):
        problems.append("No JavaScript script block was found.")

    if re.search(r"</html\s*>", low) is None:
        problems.append(
            "The HTML document appears truncated (missing </html>)."
        )

    return problems


# ----------------------------- Storyboard AI -----------------------------

def create_storyboard(
    api_key,
    model,
    topic,
    duration,
    width,
    height
):
    system = """You are a professional animation director and storyboard artist.

Return ONLY valid JSON. No markdown fences or commentary.

Create a concise, visually specific storyboard for a polished hybrid 2D/2.5D animated short.

Use 5 to 8 scenes depending on duration.
Every scene must have a distinct visual action and a clear transition.

Keep the same character designs, clothing, proportions,
environment layout, and palette across scenes.

Avoid generic filler, repeated shots, static poster-like
compositions, and text-heavy screens.

The visual language should combine layered 2D illustration,
dimensional lighting, parallax depth, expressive character
animation, and cinematic camera movement.

Each scene must specify:
time_start_seconds,
time_end_seconds,
environment,
foreground,
midground,
background,
subject_action,
secondary_motion,
camera,
lighting,
transition,
emotional_beat.

Make actions physically readable and achievable with
procedural Canvas drawing. Use coherent scene continuity."""

    user = f"""Topic: {topic}

Total duration: {duration} seconds
Canvas: {width}x{height}

Create the storyboard as JSON with this exact top-level shape:

{{
  "title": "...",
  "visual_style": "...",
  "palette": ["..."],
  "characters": [
    {{
      "name": "...",
      "appearance": "...",
      "clothing": "...",
      "distinctive_features": "..."
    }}
  ],
  "scenes": [
    {{
      "time_start_seconds": 0,
      "time_end_seconds": 5,
      "environment": "...",
      "foreground": "...",
      "midground": "...",
      "background": "...",
      "subject_action": "...",
      "secondary_motion": "...",
      "camera": "...",
      "lighting": "...",
      "transition": "...",
      "emotional_beat": "..."
    }}
  ]
}}

Ensure scene times cover the full duration from 0 to {duration}
without gaps or overlaps."""

    raw = groq_chat(
        api_key,
        model,
        [
            {"role": "system", "content": system},
            {"role": "user", "content": user}
        ],
        max_tokens=5000,
        temperature=0.55,
    )

    raw = re.sub(
        r"^\s*```(?:json)?\s*",
        "",
        raw,
        flags=re.IGNORECASE
    )
    raw = re.sub(r"\s*```\s*$", "", raw)

    try:
        board = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError(
            f"Storyboard JSON was invalid: {exc}. Try generating again."
        ) from exc

    scenes = board.get("scenes")

    if not isinstance(scenes, list) or len(scenes) < 4:
        raise RuntimeError(
            "Storyboard did not contain at least four usable scenes."
        )

    return board


# ----------------------------- Animation HTML AI -----------------------------

def generate_animation_html(
    api_key,
    model,
    topic,
    duration,
    width,
    height,
    storyboard
):
    system = """You are a senior HTML5 Canvas animation engineer
and animation director.

Output ONLY one complete, runnable HTML document.
No markdown fences, no explanation.

Build a polished, visually rich 2D/2.5D hybrid animation
using Canvas 2D. This is a real animated short, not a
static illustration or slideshow.

TECHNICAL CONTRACT:

- Set window.VIDEO_DURATION, window.VIDEO_FPS=30,
  window.VIDEO_WIDTH, window.VIDEO_HEIGHT.

- Create a canvas whose internal pixel dimensions
  exactly match VIDEO_WIDTH and VIDEO_HEIGHT.

- Define window.setAnimationTime = function(percent),
  where percent is 0..100.

- Rendering must be deterministic and random-access:
  the frame at 42% must look identical regardless of
  which frame was rendered before it.
  Do not accumulate movement using previous frame state.

- Every animated property must be computed from the
  supplied percent / absolute timeline time.

- Do not use requestAnimationFrame, setInterval,
  setTimeout, CSS animations, video, external images,
  external libraries, or network assets.
  The renderer controls time manually.

- Draw the complete background on every call before
  drawing foreground elements. Never leave transparent
  or unpainted pixels.

- Use multiple depth layers (background, midground,
  foreground), atmospheric perspective, parallax camera
  offsets, gradients, shadows, highlights, and coherent lighting.

- Create identifiable characters/subjects with consistent
  design across all scenes. Give them meaningful body/pose
  movement using procedural shapes, joints, limbs,
  facial features, and secondary motion where appropriate.

- Animate scene-specific actions, not just global scaling.
  Include clear action beats, camera pans/zooms/tracking,
  and scene transitions. Avoid abrupt unrelated scene changes.

- Use smooth easing and interpolation.
  Keep important action visible and inside the frame.

- Add tasteful on-screen titles/captions only when they
  improve the story; keep them readable and away from
  the main subject.

- Use helper functions for gradients, paths, layered scenery,
  characters, particles, lighting, text, and camera transforms.
  Keep code organized and commented.

- Do not satisfy the task by drawing a few primitive shapes only.
  Build a composed scene with rich details and multiple
  animated elements.

- No audio is required.

- Ensure all drawing calls are valid Canvas 2D API calls
  and guard against invalid values.

- The HTML must run locally in Chromium without a server.

QUALITY TARGET:

Premium stylized 2.5D animation, rich natural colors,
balanced exposure, controlled contrast, detailed shadows,
warm highlights, consistent art direction, and smooth motion.

Before output, mentally verify the document is complete and
setAnimationTime(0), setAnimationTime(50), and
setAnimationTime(100) all render valid frames."""

    user = f"""Create the complete animation HTML now.

TOPIC: {topic}
DURATION: {duration} seconds
RESOLUTION: {width}x{height}
FPS: 30

APPROVED STORYBOARD (follow it closely and preserve continuity):

{json.dumps(storyboard, ensure_ascii=False)}

IMPLEMENTATION REQUIREMENTS:

1. Use the storyboard scenes and their time ranges
   to drive the visual sequence.

2. Build reusable drawing functions and a scene renderer
   for each scene.

3. Use smooth crossfades or visually motivated transitions
   between scenes; do not use a static slideshow.

4. Make characters and important objects move with visible
   action (walking, turning, reaching, reacting, operating,
   flowing, etc. as appropriate to the topic).

5. Add multiple independent moving elements in each scene:
   environment motion, character motion, particles/weather/props,
   and camera movement where appropriate.

6. The first frame must already be a complete attractive
   composition. The last frame must also be complete.

7. Ensure exact full-duration coverage.
   Do not make the subject simply grow continuously
   for the whole video.

8. Include a small unobtrusive title only if appropriate.
   Do not force captions into every scene.

9. Return a full HTML document with closing tags
   and no truncated sections."""

    raw = groq_chat(
        api_key,
        model,
        [
            {"role": "system", "content": system},
            {"role": "user", "content": user}
        ],
        max_tokens=16000,
        temperature=0.7,
    )

    return strip_code_fences(raw)


# ----------------------------- GitHub Functions -----------------------------

def github_get(token, url, params=None):
    response = requests.get(
        url,
        headers=github_headers(token),
        params=params,
        timeout=(20, 60)
    )

    if response.status_code >= 400:
        raise RuntimeError(
            f"GitHub API {response.status_code}: {response.text[:1200]}"
        )

    return response.json()


def upload_html_to_repo(token, repo, branch, path, html):
    url = f"{GITHUB_API}/repos/{repo}/contents/{path}"

    content = base64.b64encode(
        html.encode("utf-8")
    ).decode("ascii")

    payload = {
        "message": (
            f"Add animation render input "
            f"{PurePosixPath(path).parent.name}"
        ),
        "content": content,
        "branch": branch,
    }

    response = requests.put(
        url,
        headers=github_headers(token),
        json=payload,
        timeout=(20, 120)
    )

    if response.status_code not in (200, 201):
        raise RuntimeError(
            f"Could not upload HTML to GitHub "
            f"({response.status_code}): {response.text[:1500]}. "
            "Check that the GitHub token has Contents: "
            "Read and write permission."
        )

    return response.json()


def dispatch_workflow(
    token,
    repo,
    workflow_file,
    branch,
    inputs
):
    url = (
        f"{GITHUB_API}/repos/{repo}/actions/"
        f"workflows/{workflow_file}/dispatches"
    )

    response = requests.post(
        url,
        headers=github_headers(token),
        json={
            "ref": branch,
            "inputs": inputs
        },
        timeout=(20, 60)
    )

    if response.status_code != 204:
        raise RuntimeError(
            f"Workflow dispatch failed "
            f"({response.status_code}): {response.text[:1500]}. "
            "Check Actions: write permission and workflow filename."
        )


def list_workflow_runs(
    token,
    repo,
    workflow_file,
    branch
):
    url = (
        f"{GITHUB_API}/repos/{repo}/actions/"
        f"workflows/{workflow_file}/runs"
    )

    return github_get(
        token,
        url,
        params={
            "branch": branch,
            "event": "workflow_dispatch",
            "per_page": 20
        }
    ).get("workflow_runs", [])


def wait_for_run(
    token,
    repo,
    workflow_file,
    branch,
    previous_ids,
    request_id,
    timeout_seconds=120
):
    deadline = time.time() + timeout_seconds

    url = (
        f"{GITHUB_API}/repos/{repo}/actions/"
        f"workflows/{workflow_file}/runs"
    )

    while time.time() < deadline:
        runs = github_get(
            token,
            url,
            params={
                "branch": branch,
                "event": "workflow_dispatch",
                "per_page": 20
            }
        ).get("workflow_runs", [])

        for run in runs:
            title = run.get("display_title", "") or ""

            if (
                run.get("id") not in previous_ids
                and request_id in title
            ):
                return run["id"]

        time.sleep(3)

    raise RuntimeError(
        "GitHub accepted the dispatch but no new workflow "
        "run appeared within 2 minutes."
    )


def wait_for_completion(
    token,
    repo,
    run_id,
    timeout_seconds=1200
):
    url = f"{GITHUB_API}/repos/{repo}/actions/runs/{run_id}"

    deadline = time.time() + timeout_seconds

    while time.time() < deadline:
        run = github_get(token, url)

        status = run.get("status")
        conclusion = run.get("conclusion")

        yield status, conclusion, run

        if status == "completed":
            return

        time.sleep(5)

    raise TimeoutError(
        "Rendering exceeded the 20-minute wait limit. "
        "Check the GitHub Actions run log."
    )


def download_video_artifact(
    token,
    repo,
    run_id,
    expected_name
):
    url = (
        f"{GITHUB_API}/repos/{repo}/actions/"
        f"runs/{run_id}/artifacts"
    )

    data = github_get(token, url)
    artifacts = data.get("artifacts", [])

    artifact = next(
        (
            a for a in artifacts
            if a.get("name") == expected_name
        ),
        None
    )

    if artifact is None:
        names = ", ".join(
            a.get("name", "?") for a in artifacts
        ) or "none"

        raise RuntimeError(
            f"Expected artifact '{expected_name}' not found. "
            f"Artifacts returned: {names}"
        )

    zip_url = (
        f"{GITHUB_API}/repos/{repo}/actions/"
        f"artifacts/{artifact['id']}/zip"
    )

    response = requests.get(
        zip_url,
        headers=github_headers(token),
        timeout=(30, 180)
    )

    if response.status_code != 200:
        raise RuntimeError(
            f"Artifact download failed "
            f"({response.status_code}): {response.text[:1000]}"
        )

    with zipfile.ZipFile(BytesIO(response.content)) as archive:
        mp4_names = [
            name for name in archive.namelist()
            if name.lower().endswith(".mp4")
        ]

        if not mp4_names:
            raise RuntimeError(
                "Artifact ZIP did not contain an MP4 file."
            )

        return archive.read(mp4_names[0])


# ----------------------------- User Interface -----------------------------

with st.sidebar:
    st.subheader("Render settings")

    model = st.text_input(
        "Groq model",
        value=secret("GROQ_MODEL", DEFAULT_MODEL)
    )

    branch = st.text_input(
        "GitHub branch",
        value=secret("GITHUB_BRANCH", "main")
    )

    workflow_file = st.text_input(
        "Workflow file",
        value=secret("GITHUB_WORKFLOW", "render.yml")
    )

    st.caption(
        "The GitHub token needs Contents: Read and write, "
        "Actions: Read and write."
    )


topic = st.text_area(
    "What should the animation show?",
    placeholder=(
        "Example: A young explorer discovers "
        "an ancient hidden city in a jungle."
    ),
    height=100,
)

ratio_label = st.selectbox(
    "Video format",
    list(RATIOS.keys())
)

duration = st.slider(
    "Duration (seconds)",
    min_value=5,
    max_value=120,
    value=30,
    step=5
)

st.caption(
    "For reliable first tests, start with 15–30 seconds at 720p."
)


if st.button(
    "Generate hybrid animation",
    type="primary",
    use_container_width=True
):

    groq_key = secret("GROQ_API_KEY")
    github_token = secret("GITHUB_TOKEN")
    repo = secret("GITHUB_REPO")

    if not groq_key or not github_token or not repo:
        st.error(
            "Add GROQ_API_KEY, GITHUB_TOKEN, and GITHUB_REPO "
            "to Streamlit Secrets."
        )
        st.stop()

    if not topic.strip():
        st.warning("Enter an animation topic first.")
        st.stop()

    if (
        "/" not in repo
        or repo.startswith("/")
        or repo.endswith("/")
    ):
        st.error(
            "GITHUB_REPO must use the format owner/repository."
        )
        st.stop()

    width, height = RATIOS[ratio_label]

    request_id = uuid.uuid4().hex[:12]

    html_path = f"renders/{request_id}/animation.html"
    artifact_name = f"animation-{request_id}"

    try:

        with st.spinner(
            "1/5 — Creating a scene-by-scene storyboard..."
        ):
            storyboard = create_storyboard(
                groq_key,
                model,
                topic.strip(),
                duration,
                width,
                height
            )

        with st.expander("View generated storyboard"):
            st.json(storyboard)

        with st.spinner(
            "2/5 — Generating the hybrid animation HTML..."
        ):
            html = generate_animation_html(
                groq_key,
                model,
                topic.strip(),
                duration,
                width,
                height,
                storyboard
            )

            problems = validate_html(html)

            if problems:
                raise RuntimeError(
                    "Generated HTML failed validation:\n- "
                    + "\n- ".join(problems)
                )

        st.success(
            f"Animation HTML generated ({len(html):,} characters)."
        )

        with st.spinner(
            "3/5 — Uploading HTML to your GitHub repository..."
        ):
            upload_html_to_repo(
                github_token,
                repo,
                branch,
                html_path,
                html
            )

        with st.spinner(
            "4/5 — Starting GitHub rendering workflow..."
        ):
            previous_runs = list_workflow_runs(
                github_token,
                repo,
                workflow_file,
                branch
            )

            previous_ids = {
                run["id"]
                for run in previous_runs
                if "id" in run
            }

            inputs = {
                "html_path": html_path,
                "request_id": request_id,
                "duration": str(duration),
                "width": str(width),
                "height": str(height),
                "fps": "30",
                "artifact_name": artifact_name,
            }

            dispatch_workflow(
                github_token,
                repo,
                workflow_file,
                branch,
                inputs
            )

            run_id = wait_for_run(
                github_token,
                repo,
                workflow_file,
                branch,
                previous_ids,
                request_id
            )

        progress = st.progress(0)
        status_line = st.empty()

        final_run = None

        for status, conclusion, run in wait_for_completion(
            github_token,
            repo,
            run_id
        ):

            final_run = run

            if status == "queued":
                progress.progress(5)
                status_line.info(
                    "GitHub workflow is queued..."
                )

            elif status == "in_progress":
                progress.progress(20)
                status_line.info(
                    "Rendering frames and encoding MP4 on GitHub..."
                )

            elif status == "completed":
                progress.progress(100)
                status_line.write(
                    f"Workflow completed: {conclusion}"
                )

        if (
            not final_run
            or final_run.get("conclusion") != "success"
        ):
            run_url = (final_run or {}).get("html_url", "")

            raise RuntimeError(
                "GitHub rendering failed. "
                f"Open the Actions log for details: {run_url}"
            )

        with st.spinner(
            "5/5 — Downloading the finished MP4..."
        ):
            video_bytes = download_video_artifact(
                github_token,
                repo,
                run_id,
                artifact_name
            )

        st.success("Your animation video is ready.")

        st.video(video_bytes)

        st.download_button(
            "⬇️ Download MP4",
            data=video_bytes,
            file_name=f"{request_id}.mp4",
            mime="video/mp4",
            use_container_width=True
        )

        if final_run and final_run.get("html_url"):
            st.markdown(
                f"[View GitHub render log]({final_run['html_url']})"
            )

    except Exception as exc:
        st.error(str(exc))
        st.info(
            "If rendering failed, open the linked GitHub Actions "
            "run and inspect the first failed step."
        )
