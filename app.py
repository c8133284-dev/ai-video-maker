import os
import re
import subprocess
import time
from urllib.parse import quote

import imageio_ffmpeg
import requests
import streamlit as st
from PIL import Image, ImageDraw

st.set_page_config(page_title="AI Video Maker", page_icon="🎬")
st.title("🎬 AI Video Maker")
st.write("Type one idea and this app will turn it into a short video.")

OUT_DIR = "scenes_out"
VIDEO_DIR = "video_out"
os.makedirs(OUT_DIR, exist_ok=True)
os.makedirs(VIDEO_DIR, exist_ok=True)

W, H = 1024, 576
SCENE_SECONDS, FADE_SECONDS, FPS = 4.0, 0.8, 24


def check_ollama():
    try:
        r = requests.get("http://localhost:11434/api/tags", timeout=2)
        models = [m["name"] for m in r.json().get("models", [])]
        return True, models
    except Exception:
        return False, []


def make_scenes(model, idea, count=4):
    instruction = (
        f"Video idea: {idea}\n\n"
        f"Write exactly {count} scenes for a short video about this idea.\n"
        "Use exactly this format, each scene starting on a new line:\n"
        "Scene 1: <one sentence describing what we see>\n"
        "Scene 2: <one sentence describing what we see>\n"
        "and so on. Describe place, subject, lighting and mood. "
        "Do not write anything else."
    )
    r = requests.post(
        "http://localhost:11434/api/generate",
        json={
            "model": model,
            "prompt": instruction,
            "stream": False,
            "think": False,
            "options": {"num_predict": 700},
        },
        timeout=300,
    )
    text = r.json().get("response", "")
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)
    text = text.replace("**", "")

    parts = re.split(r"(?i)scene\s*\d+\s*[:\-\.]", text)
    scenes = [p.strip() for p in parts if len(p.strip()) > 10]

    if len(scenes) < 2:
        scenes = []
        for line in text.split("\n"):
            line = re.sub(r"^\s*(\d+[\.\)]|[-*•])\s*", "", line).strip()
            if len(line) > 10:
                scenes.append(line)

    if len(scenes) < 2:
        scenes = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if len(s.strip()) > 10]

    return scenes[:count]


def backup_image(path, text):
    img = Image.new("RGB", (W, H), (30, 30, 60))
    d = ImageDraw.Draw(img)
    d.text((40, 260), text[:90], fill=(255, 255, 255))
    img.save(path)


def make_image(scene_text, path, seed):
    url = (
        "https://image.pollinations.ai/prompt/"
        + quote(scene_text + ", cinematic, highly detailed")
        + f"?width={W}&height={H}&nologo=true&seed={seed}"
    )
    reason = ""
    for attempt in range(5):
        wait = 20
        try:
            r = requests.get(url, timeout=120)
            ctype = r.headers.get("content-type", "")
            if r.status_code == 200 and ctype.startswith("image"):
                with open(path, "wb") as f:
                    f.write(r.content)
                return True, ""
            reason = f"status {r.status_code}"
            retry_after = r.headers.get("Retry-After", "")
            if retry_after.isdigit():
                wait = min(int(retry_after) + 2, 120)
        except Exception as e:
            reason = str(e)[:80]
        time.sleep(wait)
    backup_image(path, scene_text)
    return False, reason


def run_images(scenes, indices):
    failed = []
    bar = st.progress(0.0, text="Making images...")
    for n, i in enumerate(indices):
        bar.progress(n / len(indices), text=f"Making image {i + 1}... please wait")
        path = os.path.join(OUT_DIR, f"scene_{i + 1}.jpg")
        made, reason = make_image(scenes[i], path, seed=i + 1)
        if not made:
            failed.append(i)
            st.warning(f"Image {i + 1} failed ({reason}). A backup picture was used.")
        if n < len(indices) - 1:
            time.sleep(20)
    bar.progress(1.0, text="Done!")
    return failed


# ---------- Video making ----------
def scene_frame(img, p, zoom_in):
    """Slow zoom on one picture. The bottom strip is cropped out
    so the small logo never shows."""
    ease = p * p * (3 - 2 * p)
    if not zoom_in:
        ease = 1 - ease
    w = 939 - (939 - 800) * ease
    h = w * 9 / 16
    cx, cy = W / 2, 264
    x0 = min(max(cx - w / 2, 0), W - w)
    y0 = min(max(cy - h / 2, 0), 528 - h)
    box = (x0, y0, x0 + w, y0 + h)
    return img.crop(box).resize((W, H), Image.Resampling.LANCZOS)


def video_length(n):
    return n * SCENE_SECONDS - (n - 1) * FADE_SECONDS


def build_video(paths, out_path, progress_bar):
    D, X = SCENE_SECONDS, FADE_SECONDS
    imgs = [Image.open(p).convert("RGB").resize((W, H)) for p in paths]
    n = len(imgs)
    frames = int(video_length(n) * FPS)

    cmd = [
        imageio_ffmpeg.get_ffmpeg_exe(), "-y",
        "-f", "rawvideo", "-vcodec", "rawvideo",
        "-s", f"{W}x{H}", "-pix_fmt", "rgb24", "-r", str(FPS), "-i", "-",
        "-an", "-vcodec", "libx264", "-pix_fmt", "yuv420p", "-preset", "fast",
        out_path,
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)

    for k in range(frames):
        t = k / FPS
        active = [i for i in range(n) if i * (D - X) <= t < i * (D - X) + D]
        if not active:
            active = [n - 1]

        def frame_of(i):
            start = i * (D - X)
            p = min(max((t - start) / D, 0), 1)
            return scene_frame(imgs[i], p, zoom_in=(i % 2 == 0))

        a, b = active[0], active[-1]
        if a == b:
            frame = frame_of(a)
        else:
            alpha = min(max((t - b * (D - X)) / X, 0), 1)
            frame = Image.blend(frame_of(a), frame_of(b), alpha)

        proc.stdin.write(frame.tobytes())
        if k % 12 == 0:
            progress_bar.progress(k / frames, text="Building your video...")

    proc.stdin.close()
    proc.wait()
    progress_bar.progress(1.0, text="Video ready!")
    return proc.returncode == 0


def add_music(video_path, music_bytes, music_name, out_path, seconds):
    ext = os.path.splitext(music_name)[1] or ".mp3"
    music_path = os.path.join(VIDEO_DIR, "music_input" + ext)
    with open(music_path, "wb") as f:
        f.write(music_bytes)
    fade_start = max(seconds - 1.6, 0)
    cmd = [
        imageio_ffmpeg.get_ffmpeg_exe(), "-y",
        "-i", video_path,
        "-stream_loop", "-1", "-i", music_path,
        "-map", "0:v", "-map", "1:a",
        "-c:v", "copy", "-c:a", "aac",
        "-af", f"afade=t=out:st={fade_start}:d=1.6",
        "-t", str(seconds),
        out_path,
    ]
    result = subprocess.run(cmd, stderr=subprocess.DEVNULL)
    return result.returncode == 0


ok, models = check_ollama()
if not ok:
    st.warning("Ollama is not running. Install and open Ollama first.")
elif not models:
    st.warning("Ollama is connected, but no model is installed yet.")
else:
    st.success("Ollama connected. Models found: " + ", ".join(models))

prompt = st.text_area(
    "Describe your video idea",
    placeholder="Example: A day in the life of a robot in a futuristic city",
)

if st.button("Make scenes and images"):
    if not prompt.strip():
        st.error("Please type an idea first.")
    elif not models:
        st.error("No Ollama model found.")
    else:
        st.session_state.pop("video", None)
        st.session_state.pop("video_music", None)
        with st.spinner("Writing your scenes... this can take a minute."):
            scenes = make_scenes(models[0], prompt)
        st.session_state["scenes"] = scenes
        st.session_state["images"] = [
            os.path.join(OUT_DIR, f"scene_{i + 1}.jpg") for i in range(len(scenes))
        ]
        st.session_state["failed"] = run_images(scenes, list(range(len(scenes))))

if st.session_state.get("failed"):
    if st.button("Retry failed images"):
        st.session_state["failed"] = run_images(
            st.session_state["scenes"], st.session_state["failed"]
        )

if "scenes" in st.session_state and st.session_state.get("images"):
    if st.button("Make video from these images"):
        out_path = os.path.join(VIDEO_DIR, "final_video.mp4")
        bar = st.progress(0.0, text="Building your video...")
        if build_video(st.session_state["images"], out_path, bar):
            st.session_state["video"] = out_path
            st.session_state.pop("video_music", None)
        else:
            st.error("Video could not be built. Send me a screenshot of this page.")

    base_video = st.session_state.get("video")
    if base_video and os.path.exists(base_video):
        st.subheader("Your video")
        music_video = st.session_state.get("video_music")
        final_video = music_video if music_video and os.path.exists(music_video) else base_video
        st.video(final_video)

        st.write("**Optional:** add background music")
        music = st.file_uploader("Choose a music file (mp3 or wav)", type=["mp3", "wav"])
        if music is not None and st.button("Add music to video"):
            with st.spinner("Adding music..."):
                music_out = os.path.join(VIDEO_DIR, "final_video_music.mp4")
                seconds = video_length(len(st.session_state["images"]))
                if add_music(base_video, music.getvalue(), music.name, music_out, seconds):
                    st.session_state["video_music"] = music_out
                    st.rerun()
                else:
                    st.error("Could not add music. Try a different music file.")

        with open(final_video, "rb") as f:
            st.download_button(
                "⬇ Download video",
                f.read(),
                file_name="my_ai_video.mp4",
                mime="video/mp4",
            )

if "scenes" in st.session_state:
    st.subheader("Your scenes")
    images = st.session_state.get("images", [])
    for i, scene in enumerate(st.session_state["scenes"], start=1):
        st.write(f"**Scene {i}:** {scene}")
        if i <= len(images) and os.path.exists(images[i - 1]):
            st.image(images[i - 1])