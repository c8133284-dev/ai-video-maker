# AI Video Maker

Type one idea and this app turns it into a short video with zoom motion, smooth fades and optional background music.

## How it works
1. **Ollama** (an AI model running on your own laptop) writes 4 scenes from your idea.
2. A free **image service** draws one picture for each scene.
3. **Python** zooms and fades the pictures into a video.
4. You can add your own **mp3 music** and download the final video.
5. **Streamlit** gives the simple web page to control everything.

## Tools used
Python, Streamlit, Ollama (qwen3.5:4b), Pollinations image service, Pillow, imageio-ffmpeg

## How to run
1. Install Python and Ollama, then download a model in Ollama.
2. Install the tools:

        pip install -r requirements.txt

3. Start the app:

        python -m streamlit run app.py

4. Open http://localhost:8501 in your browser.

## Notes
- Ollama must be running on your laptop while you use the app.
- The free image service has a usage limit, so images can sometimes fail. Use the "Retry failed images" button.
- This is my own version, inspired by our team's ClipNova project.
