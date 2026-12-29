# Blog Writing Agent

A technical blog generator built with **LangGraph**, **Google Gemini**, **Tavily Search**, **Cloudflare Workers AI**, and **Streamlit**. Enter a topic and it plans sections, runs web research when needed, writes sections in parallel, generates images, and exports the final Markdown post with images as a ZIP bundle.

## Architecture

```text
                 +-----------+
                 |   START   |
                 +-----+-----+
                       |
                       v
             +-------------------+
             |      router       |
             | (Gemini routing)  |
             +----+---------+----+
              Yes |         | No
                  v         |
          +---------------+ |
          |   research    | |
          | (Tavily API)  | |
          +-------+-------+ |
                  |         |
                  +----+----+
                       |
                       v
             +-------------------+
             |   orchestrator    |
             |  (5-9 task plan)  |
             +---------+---------+
                       | fanout (Send)
        +--------------+--------------+
        v              v              v
  +-----------+  +-----------+  +-----------+
  | worker 1  |  | worker 2  |  | worker N  |
  +-----+-----+  +-----+-----+  +-----+-----+
        |              |              |
        +--------------+--------------+
                       | (operator.add)
                       v
             +-------------------+
             |   merge_content   |
             +---------+---------+
                       |
                       v
             +-------------------+
             |   decide_images   |
             | (up to 3 prompts) |
             +---------+---------+
                       |
                       v
        +-----------------------------+
        |  generate_and_place_images  |
        | (Cloudflare FLUX.1 schnell) |
        +--------------+--------------+
                       |
                       v
                 +-----------+
                 |    END    |
                 +-----------+
```

- **LLM:** `gemini-3.5-flash-lite` (`langchain-google-genai`)
- **Research:** Tavily Search (`closed_book`: none, `hybrid`: 45 days, `open_book`: 7 days)
- **Images:** Cloudflare Workers AI (`@cf/black-forest-labs/flux-1-schnell`, saved as JPEG)
- **UI:** Streamlit (`bwa_frontend.py`) with Plan, Evidence, Preview, Images, and Logs tabs

## Project Structure

```text
imz_blg/
├── bwa_backend.py      # LangGraph workflow, schemas, and image generation
├── bwa_frontend.py     # Streamlit UI, live streaming, and ZIP/MD downloads
├── requirements.txt    # Python dependencies
├── .gitignore
└── README.md
```

## Run Locally

1. **Clone & install**
   ```bash
   git clone [https://github.com/ianmol94/imz_blg.git](https://github.com/ianmol94/imz_blg.git)
   cd imz_blg
   python3 -m venv .venv
   source .venv/bin/activate        # Windows: .venv\Scripts\activate
   pip install -r requirements.txt
   ```

2. **Add API keys** in a `.env` file at the project root:
   ```env
   GEMINI_API_KEY=your_gemini_api_key
   TAVILY_API_KEY=your_tavily_api_key
   CLOUDFLARE_ACCOUNT_ID=your_cloudflare_account_id
   CLOUDFLARE_API_TOKEN=your_cloudflare_api_token
   ```
   Get Cloudflare credentials from `dash.cloudflare.com` → **AI → Workers AI → REST API → Create a Workers AI API Token**.

3. **Start the app**
   ```bash
   streamlit run bwa_frontend.py
   ```
   *(If you edit `bwa_backend.py`, stop and restart Streamlit so it reloads.)*

## Usage

1. Enter a **Topic** and **As-of date** in the sidebar.
2. Click **Generate Blog** and track live progress.
3. Inspect the **Plan**, **Evidence**, **Markdown Preview**, **Images**, and **Logs** tabs.
4. Click **Download Markdown** or **Download Bundle (MD + images)** to save the output.

## Deploy on Streamlit Community Cloud

1. Push `bwa_backend.py`, `bwa_frontend.py`, `requirements.txt`, `.gitignore`, and `README.md` to `main` (keep `.env` ignored).
2. Go to [share.streamlit.io](https://share.streamlit.io/) → **Create app**.
3. Set:
   - **Repository:** `ianmol94/imz_blg`
   - **Branch:** `main`
   - **Main file path:** `bwa_frontend.py`
4. Open **Advanced settings**, choose Python **3.12** (or **3.14**), and paste your secrets in TOML format:
   ```toml
   GEMINI_API_KEY = "your_gemini_api_key"
   TAVILY_API_KEY = "your_tavily_api_key"
   CLOUDFLARE_ACCOUNT_ID = "your_cloudflare_account_id"
   CLOUDFLARE_API_TOKEN = "your_cloudflare_api_token"
   ```
5. Click **Save** and **Deploy**.

## Notes

- **Temporary cloud storage:** Generated `.md` and image files are cleared when Streamlit Cloud sleeps or restarts—download the bundle to keep them.
- **Keep keys private:** Avoid committing `.env`, and restrict access or add a password gate if you don't want public visitors using your API quotas.