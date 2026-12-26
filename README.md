# Quick start on Windows

1. Extract the entire ZIP. Open the folder containing app.py in VS Code. Use Python 3.12.
2. Get your Groq key from https://console.groq.com/keys and your Cloudflare Workers AI account ID and token from https://developers.cloudflare.com/workers-ai/get-started/rest-api/ . Use the Workers AI token template restricted to your account. A global key is unnecessary.
3. In PowerShell run `.\setup_keys.bat` once. Paste each value at its hidden prompt. The helper saves local plaintext settings in .streamlit/secrets.toml. Keep the file private. Start fresh instead of copying previous provider credentials. To keep your accounts, stop the previous app and copy data/vikas_drishti_accounts.db and your custom data into the new data directory before first launch. Back up the originals.
4. Run `.\run_app.bat` and open http://localhost:8501 . The first launch downloads dependencies. Stop with Ctrl+C before changing keys.
5. In AI Recommendations, upload a photo, enter concerns, choose work and adjust quantities. Click Analyse photograph and prepare recommendations. Download the concept before changing inputs. The budget is calculated locally. Additional recommendations are outside the estimate.

Groq receives the photo and planning inputs or a selected dataset row. Cloudflare receives a smaller reference image and planning details. Use approved photos and omit private information. The preview is illustrative. Check changes to buildings and geometry manually. Both services have usage limits. On HTTP 429 check the named service. Retry image only preserves the assessment. If the model becomes unavailable, configure GROQ_VISION_MODEL and GROQ_RECOMMENDATION_MODEL in secrets.toml using a supported Groq model with image and JSON input support.

# Vikas Drishti – Smart Slum Development Monitoring & Decision Support

This update keeps the existing project modules and adds a role-based login screen, sidebar navigation, improved light/dark theme visibility, and a dedicated Smart Priority Scoring page.

## Intro video and login screen (latest update)

**Flow:** open app → intro screen → click **Play Intro with Sound** → video plays → **Continue to Login** appears → login card (with photo background) → dashboard. **Skip intro** (or `Esc`) is available at any time. The intro plays once per browser tab session.

- Browsers block autoplay with sound, so the intro waits for you to click. **Play Intro with Sound** starts it with audio; **Play without sound** starts it muted; a **Sound on/off** button is shown while it plays.
- The video keeps its 848×476 (16:9) shape, is centred, never cropped or stretched (`object-fit: contain`), and scales down to fit laptop, desktop and phone screens.
- `assets/vikas_intro.mp4` – H.264 video + AAC stereo audio. The music is an original score synthesized for this project (no third-party samples, so there are no licensing restrictions). Your original silent video is kept as `assets/vikas_intro_original_silent_backup.mp4`.
- `assets/login_bg.jpeg` – your neighbourhood photo, used as the full-page background of the login screen behind the login card, under a dark navy overlay. The login card itself keeps its original design. The image is 736×491 px, so it is slightly softened on very large screens; swap in a higher-resolution file with the same name for a sharper result.
- Changed files: `app.py` (login background loader), `assets/style.css` (login card styling), `intro_animation.py` (intro player). Everything else is untouched.

### Troubleshooting missing media
- **No intro video:** make sure `assets/vikas_intro.mp4` exists. If it is missing or broken the app skips straight to the login screen (no crash).
- **Intro does not show again:** it plays once per tab session. Open a new tab or a private window to see it again.
- **No sound:** click **Play Intro with Sound**, check the tab is not muted and the system volume is up.
- **Plain login card without photo:** make sure `assets/login_bg.jpeg` exists. Run `streamlit run app.py` from inside the `Vikas_Drishti` folder so relative paths resolve.

### API keys
Use setup_keys.bat or configure the three server credentials manually. Copy `.streamlit/secrets.toml.example` to `.streamlit/secrets.toml` and put your own key there. `secrets.toml` is git-ignored; never share it.

### Quick start (Windows / VS Code)
1. Right-click the ZIP → **Extract All…**
2. VS Code → **File → Open Folder…** → select `Vikas_Drishti`.
3. Terminal → `python -m venv .venv` then `.venv\Scripts\activate`
4. `pip install -r requirements.txt`
5. `streamlit run app.py` (or double-click `run_app.bat`)


## Included features
- **Role-based login:** Administrator, Government Officer, NGO, Viewer, and Data Analyst demo accounts. The front page includes both Sign in and Create account.
- **Dashboard:** Area ranking and overview metrics.
- **Smart Priority Scoring:** Explainable 0–100 score and Critical / High / Medium / Low classification.
- **Advanced Analytics:** Priority charts and risk distribution.
- **ML Clustering:** K-means grouping of areas using available service indicators.
- **GIS Map:** Location map when the uploaded CSV includes `Latitude` and `Longitude`.
- **AI Recommendations:** Explainable baseline recommendations plus optional live Groq-generated area recommendations, photo analysis, automatic photo editing and an indicative budget. Live API features require your own valid key and available API billing/permissions.
- **Early Warning System:** Threshold-based assessment of rainfall, drainage, flood history and heat index. It is not connected to a live weather or government alert feed.
- CSV upload and processed report download.

## Demo logins

| Role | Username | Password |
|---|---|---|
| Administrator | `admin` | `Admin@123` |
| Administrator | `administrator` | `Admin@123` |
| Viewer | `viewer` | `Viewer@123` |
| NGO | `ngo` | `Ngo@123` |
| Data Analyst | `dataanalyst` | `Analyst@123` |

These local demo accounts are created automatically the first time the login page opens. Existing accounts are never overwritten. These credentials are for classroom/demo use only; remove or change them before public deployment. Registration and sign-in rules are described in [AUTHENTICATION.md](AUTHENTICATION.md).

## CSV format

`Area` is required in practice; `Population` and service indicators are supported. Service indicator values should be numeric from 0 (very poor) to 100 (good); the app converts these fixed-scale values to 0–1 (it does not rescale each uploaded dataset relative to its own minimum and maximum). `Crime` is interpreted as severity, so higher values mean greater concern. Optional coordinates: `Latitude`, `Longitude`.

The priority score is calculated from the available indicators in the uploaded dataset. It is a decision-support ranking and should be checked against field observations before funding or emergency decisions.

## Run on Windows

1. Extract the ZIP file.
2. Open the extracted `Vikas_Drishti` folder in VS Code.
3. Open the VS Code terminal in that folder.
4. Create a fresh Python environment and install dependencies:

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\activate
   python -m pip install --upgrade pip
   pip install -r requirements.txt
   ```

5. Start the app:

   ```powershell
   python -m streamlit run app.py
   ```

You can also double-click `run_app.bat` after installing the dependencies. Use a fresh environment on your computer rather than copying a virtual environment from another machine, because virtual environments contain machine-specific paths.

## New: Cluster-to-scheme and corporator action workflow

- **Interpretable K-means clusters:** the model groups areas using available service indicators. Higher service values indicate better access; Crime is treated as severity. Cluster labels are ordered from the most deprived profile to the relatively better-served profile. The page includes an interactive 3D scatter view, cluster population summaries and a service-score heatmap.
- **Government scheme matching:** the `Scheme & Corporator Action` page links identified gaps to potential pathways under PMAY-U 2.0 (housing), AMRUT 2.0 (water/sewerage), Swachh Bharat Mission–Urban 2.0 (sanitation/wastewater), and DAY-NULM/livelihood convergence when relevant livelihood fields are present. These are data-based leads, not eligibility decisions or guaranteed funding. Confirm current guidelines, State participation, land/tenure conditions, beneficiary eligibility and ULB approval.
- **Ward representative directory:** upload a verified CSV with columns `Area,Ward,Corporator_Name,Email,Phone,Municipal_Body`. A starter file is available at `data/corporator_directory_template.csv`. The application deliberately does not invent corporator names or contact details when no verified mapping is supplied.
- **Corporator notification:** the app creates an area-specific situation report, previews it and allows a text draft download. Actual email sending is enabled only when a verified email and SMTP settings are configured. Set `SMTP_HOST`, `SMTP_PORT` (default 587), `SMTP_USER`, `SMTP_PASSWORD`, and `SMTP_FROM` as environment variables. Delivery attempts are logged in `data/corporator_notification_log.csv`.
- **Single common login:** all roles continue to use the same login page; existing role-based page permissions are retained, with the new action page exposed to relevant operational roles.

### Suggested additional dataset columns

Existing columns continue to work. For more targeted scheme matching, you can optionally add `Livelihood_Gap` and/or `Unemployment_Rate` (0–100, where higher means a larger gap). Use verified ward boundaries and public office contact information in the corporator directory. The sample area names/coordinates are demonstration data and do not identify current elected representatives.

### Official scheme references

- PMAY-U 2.0: https://pmay-urban.gov.in/ (scheme guidance and eligibility are subject to current official rules)
- AMRUT: https://amrut.gov.in/
- Swachh Bharat Mission–Urban 2.0: https://sbmurban.org/
- DAY-NULM: https://nulm.gov.in/


## UI refresh (login and application interface)

- **Login:** one common, responsive sign-in page for every role, with new branding, a show/hide password control, and clear validation messages. Authentication and role-based access are unchanged; each role lands on its own dashboard.
- **Interface:** a consistent navy and teal design system (`assets/style.css`) with a redesigned sidebar, KPI cards, tables, charts and light/dark modes. The page-title block and page order are unchanged.
- **Clustering and map:** fixed cluster colours with legends, cluster summary cards, a geographic cluster map (when `Latitude`/`Longitude` exist), an annotated service heatmap, and a GIS map with risk-level layers, switchable base maps, a legend and fullscreen.
- **AI Recommendations:** the "Suggested projects for slum development in India" section was removed. The image workflow, budget estimate and dataset-based recommendations are unchanged.
- **Fix:** the corporator notification text now follows the selected area (previously it kept the first area's text).
- **Requirements:** `streamlit>=1.50.0` and `plotly>=5.24.0` (needed for current Streamlit widths and `scatter_map`).
- **Brand assets:** `assets/vikas_drishti_logo.svg` and `.png` were added; the original `vikas_logo.png` is kept.

## Account and corporator lookup configuration

Self-registered accounts receive the NGO / Viewer role. Email verification is used when SMTP is configured; otherwise the app runs in demo mode. See [AUTHENTICATION.md](AUTHENTICATION.md).

**Corporator public-source search:** Configure `GOOGLE_CSE_API_KEY` and `GOOGLE_CSE_ID` from Google Programmable Search Engine to enable online public-source lookup in the Scheme & Corporator Action page. Search snippets are leads only. Verify representative names and official contact details against an official municipal/election source before saving them.

For deployment, store secrets in the hosting platform's secret manager. Do not commit real credentials. SQLite account data is stored locally in `data/vikas_drishti_accounts.db`; use persistent storage and HTTPS for a deployed multi-user service.

### Updated account roles and image generation

- `Data Analyst` and `Viewer` are now one combined role: `Data Analyst & Viewer`. Existing account rows with either old role are migrated automatically; both previous demo logins now receive the combined role. The combined role keeps the Data Analyst pages and adds the Viewer map access.
## Updated account creation and AI future-view workflow

- The public entry page retains both **Sign in** and **Create account** tabs; see [AUTHENTICATION.md](AUTHENTICATION.md).
### NGO / Viewer role (merged) — view-only + dataset upload

- NGO and Viewer are now **one role, shown as `NGO / Viewer`**, using the same login page and identical permissions. Older `NGO`, `Viewer` and `NGO & Viewer` account rows are migrated automatically; the `ngo` and `viewer` demo logins and all self-registered accounts receive this role.
- **Can:** upload a dataset, open every page (Dashboard, Smart Priority Scoring, Advanced Analytics, ML Clustering, GIS Map, AI Recommendations, Scheme & Corporator Action, Early Warning System) and view/download the results, charts, maps and recommendations the app generates.
- **Cannot:** save or replace corporator directory records, send notifications, edit notification drafts, enter Early Warning inputs, use the AI photo/budget tools, or change any record, setting or existing dataset. Uploading a dataset is session-only and grants no extra permission.
- **Enforcement:** rules live in `backend/permissions.py`. The role is re-read from the account database on every run (a session value cannot elevate it), and the write operations in `backend/corporator_outreach.py` call `require(role, ...)` themselves, so hiding a button is not the only protection. Administrator, Government Officer and Data Analyst permissions are unchanged.
- **Tests:** `python tests/test_ngo_viewer_permissions.py` (run from the project root).

## Intro animation

On first open, `assets/vikas_intro.mp4` plays full screen (muted, once) before the login page, with a
**Skip intro** button (or press Esc). It is implemented in `intro_animation.py` and called from `app.py`
just before `login_page()`. Replace the video by overwriting `assets/vikas_intro.mp4`; delete it to disable the intro.

