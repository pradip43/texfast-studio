# Deploying TeXFast Studio 24/7 for \$0 (Oracle Cloud Always Free + Cloudflare)

Run TeXFast Studio online 24/7 for remote magazine teams (20–40+ users) without keeping your laptop open:

## 1. Create the Free Cloud Server (Oracle Cloud Always Free)
1. Sign up for **Oracle Cloud Free Tier** (always-free ARM Ampere A1 VM: **2 OCPUs, 12 GB RAM**, Ubuntu 24.04).
2. Open a terminal via SSH on your new VM and install Docker + Git + TeX Live:
   ```bash
   sudo apt update && sudo apt install -y docker.io docker-compose-plugin git latexmk texlive-latex-base texlive-latex-recommended
   sudo usermod -aG docker $USER
   ```
3. Clone or upload `texfast-studio` to `/opt/texfast-studio`:
   ```bash
   cd /opt/texfast-studio
   docker compose up -d
   ```

## 2. Add Free HTTPS + Login (Cloudflare Zero Trust Free — up to 50 users, \$0 forever)
1. Create a free Cloudflare account and add a **Cloudflare Tunnel** (`cloudflared`) pointing to `http://127.0.0.1:8765`.
2. In **Cloudflare Zero Trust → Access → Applications**, create a rule for your hostname listing your editors' emails (or enabling Google Sign-In / email OTP codes).
   - Zero router port-forwarding needed.
   - Zero password database for you to manage or secure.
   - Note free limits: 100 MB max per single upload, 100s request timeout.

## 3. Optional: Enable Shared Team AI Proxy (No Ollama Needed on Collaborator Laptops)
Create a `.env` file next to `docker-compose.yml` (never commit `.env` to Git):
```env
TEXFAST_AI_API_KEY=your_api_key_here
TEXFAST_AI_API_URL=https://api.openai.com/v1
TEXFAST_AI_MODEL=gpt-4o-mini
TEXFAST_AI_DAILY_LIMIT=30
```
Then restart with `docker compose up -d`.

## 4. Nightly Free Off-Site Backup to GitHub
Push `/data/projects` (excluding `.build/` and `.trash/`) to a private GitHub repository using a cron job or GitHub deploy key so every article, comment, and version history stays safe off-server.
