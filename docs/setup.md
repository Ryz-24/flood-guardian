# Team setup guide

How to get from a normal Windows laptop to running our project, step by step. No Linux experience needed.

**Time:** about 1 to 1.5 hours, most of it waiting for downloads.
**You'll end up with:** Ubuntu Linux running inside Windows, Python 3.12, git connected to GitHub, VS Code, and the project running on your laptop.

If something goes wrong, check [Troubleshooting](#14-troubleshooting) at the end before asking.

---

## 1. Install Ubuntu inside Windows (WSL)

**WSL** (Windows Subsystem for Linux) lets you run real Linux inside Windows, with no second computer and no dual boot. **Ubuntu** is the version of Linux we use. All three of us use the same setup, so code that works on one laptop works on the others.

You need Windows 10 (version 2004 or newer) or Windows 11.

1. Click Start, type **PowerShell**, right-click it and choose **Run as administrator**.
2. Run:
   ```powershell
   wsl --install -d Ubuntu-24.04
   ```
3. **Restart the computer** when it asks.
4. After the restart, an Ubuntu window opens by itself. If it doesn't, open **Ubuntu** from the Start menu. Wait for it to finish installing.
5. It asks you to create a **Linux username and password**:
   - Use a short lowercase username, for example `layla`.
   - **While you type the password, nothing appears on screen.** That is normal in Linux. Type it and press Enter.
   - Remember this password. You'll need it every time a command starts with `sudo`.

**Check it worked.** In PowerShell (not as administrator), run:
```powershell
wsl -l -v
```
You should see a line with `Ubuntu-24.04` and a **2** in the VERSION column.

---

## 2. Linux in ten minutes

Everything from now on happens in the **Ubuntu window** (the terminal). You type a command, press Enter, and it runs.

| Command | What it does |
| --- | --- |
| `pwd` | Shows which folder you're in |
| `ls` | Lists the files in this folder |
| `cd folder` | Goes into a folder. `cd ..` goes up one level. `cd ~` goes to your home folder. |
| `mkdir name` | Creates a folder |
| `code .` | Opens the current folder in VS Code (after step 5) |
| `explorer.exe .` | Opens the current folder in Windows File Explorer |
| `sudo command` | Runs a command as administrator. It asks for your Linux password. |

Useful to know:
- **`~`** means your Linux home folder (`/home/yourname`).
- **Your Windows C: drive** is at `/mnt/c` inside Ubuntu.
- **Paste** into the terminal with **Ctrl+Shift+V** or a right click. Ctrl+V alone may not work.
- **Ctrl+C** in the terminal **stops** the running program. It does not copy.
- Press **Tab** to auto-complete file and folder names.
- In the commands below, a line starting with `#` is a comment explaining the next line. You can paste it too; Linux ignores it.

---

## 3. Prepare Ubuntu

Update the system and install the tools the project needs:

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y python3-venv python3-pip git curl \
  libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz0b fonts-noto-core
```

- The first line updates Ubuntu.
- The second installs Python tools, git, and the libraries and Arabic fonts we need to make PDF files.
- It asks for your Linux password once, then takes a few minutes.

Check the versions:
```bash
python3 --version
git --version
```
Python should be **3.12.x**.

---

## 4. Git and GitHub

**git** keeps the history of our code. **GitHub** is where the shared copy lives.

1. If you don't have a GitHub account, create one at github.com.
2. **Accept the repo owner's invitation** to the repo. It's in your email, or at https://github.com/<OWNER>/flood-guardian/invitations (`<OWNER>`: the account that owns the repo).
3. Tell git who you are (use your GitHub email):
   ```bash
   git config --global user.name "Your Name"
   git config --global user.email "you@example.com"
   git config --global init.defaultBranch main
   ```
4. Install the GitHub command-line tool and log in:
   ```bash
   sudo apt install -y gh
   gh auth login
   ```
   Choose **GitHub.com → HTTPS → Yes (authenticate git) → Login with a web browser**. It shows a code; copy it, press Enter, and paste the code in the browser page that opens.

Check it worked:
```bash
gh auth status
```
It should say **Logged in to github.com**.

---

## 5. VS Code

1. Install **Visual Studio Code** on Windows from code.visualstudio.com, if you don't have it.
2. In VS Code, open **Extensions** (Ctrl+Shift+X), search for **WSL** (by Microsoft) and install it.
3. From now on, open projects **from the Ubuntu terminal** with `code .`. The bottom-left corner of VS Code should say **WSL: Ubuntu-24.04**. That means VS Code is working inside Linux.

---

## 6. Get the project

Keep the project **inside Linux** (in `~/projects`). It's much faster than the C: drive.

```bash
mkdir -p ~/projects
cd ~/projects
gh repo clone <OWNER>/flood-guardian
cd flood-guardian
```

Check: `ls` should show `backend`, `docs`, `frontend`, `README.md`.

---

## 7. Python environment

A **virtual environment** ("venv") is a private box of Python libraries for this project only, so it never conflicts with anything else on your laptop. We keep it in `~/.venvs/flood`.

```bash
python3 -m venv ~/.venvs/flood
source ~/.venvs/flood/bin/activate
python -m pip install --upgrade pip
pip install -r backend/requirements-dev.txt
```

After `source ...activate`, the start of your terminal line shows **`(flood)`**. That means the environment is on.

> **Every time you open a new Ubuntu window to work on the project**, run:
> ```bash
> cd ~/projects/flood-guardian
> source ~/.venvs/flood/bin/activate
> ```

---

## 8. The keys file (`.env`)

The project needs a few secret keys (for the AI model, maps and email). They live in a file called `.env` that **never goes to GitHub**.

```bash
cp .env.example .env
code .env
```

Fill in only the values you need for your part:

| Key | Who needs it | Where it comes from |
| --- | --- | --- |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | Backend (agent) | Google AI Studio (free tier), made by a team member aged 18+ |
| `ORS_API_KEY` | Backend | Free account at openrouteservice.org. Each person can make their own. |
| `EMAIL_FROM`, `GMAIL_CLIENT_ID`, `GMAIL_CLIENT_SECRET` | Backend (actions) | The team Gmail's Google Cloud project; then run `python scripts/gmail_authorize.py` to fill `GMAIL_REFRESH_TOKEN` |
| Everything else | Nobody yet | Leave as it is |

**Rules for keys:**
- Never paste a key into WhatsApp, a screenshot, a commit or the video.
- To share one, use a one-time link that expires (for example Bitwarden Send), or each person creates their own.
- If a key leaks, tell the team at once. We delete it and make a new one.

---

## 9. Turn on the key-leak check

```bash
pre-commit install
```

From now on, every `git commit` first runs **gitleaks**, which blocks the commit if it finds a key in your changes. The first commit takes a minute while it downloads.

---

## 10. Check that everything works

```bash
cd backend
uvicorn app.main:app --reload
```

Open **http://localhost:8000/health** in your Windows browser. You should see:
```json
{"status":"ok"}
```
Go back to the terminal and press **Ctrl+C** to stop it, then `cd ..` to return to the project folder.

If you see that, your setup is done.

---

## 11. Extra for the web pages: Node.js for React

React needs **Node.js**. Install it inside Ubuntu with **nvm**, which makes switching Node versions easy:

```bash
curl -o- https://raw.githubusercontent.com/nvm-sh/nvm/v0.40.1/install.sh | bash
```

**Close the Ubuntu window and open a new one**, then:
```bash
nvm install --lts
node --version
npm --version
```

Both should print a version number. Creating the React app itself is your first task in the project, not part of setup.

---

## 12. How we work every day

```bash
# 1. Start of the day: open Ubuntu, go to the project, turn on the environment
cd ~/projects/flood-guardian
source ~/.venvs/flood/bin/activate

# 2. Get everyone's latest work
git checkout main
git pull

# 3. Make a branch for your task (your name / what you're doing)
git checkout -b yourname/planner

# 4. ...work, save files...

# 5. Save your work in git
git add .
git commit -m "Planner: LLM writes a step list for each trip"

# 6. Send it to GitHub and open a pull request
git push -u origin yourname/planner
gh pr create --fill
```

Then one teammate reviews the pull request on GitHub and merges it:
- Reviews go in a circle: each member reviews another member's work.

**Branch names start with your name:** `yourname/...`.

---

## 13. Team rules

- **Never push straight to `main`.** Always use a branch and a pull request.
- **Never commit `.env`** or any key. `git status` before every commit: `.env` must not be in the list.
- **`git pull` on `main` every morning** before starting a new branch.
- **Small pull requests, often.** One feature each, merged the same day if possible.
- **Stuck for more than an hour?** Post in the group what you tried. 20 minutes of pairing beats a lost day.
- **No fake tool results in `backend/app/`.** Fakes for testing go only in `backend/tests/`. The competition disqualifies teams for fake tools.

---

## 14. Troubleshooting

| Problem | Fix |
| --- | --- |
| `wsl --install` gives error **0x80370102** | Virtualization is off. Turn on "Virtualization" or "SVM"/"VT-x" in the BIOS (search your laptop model + "enable virtualization"), then try again. |
| Ubuntu shows **VERSION 1** in `wsl -l -v` | In PowerShell: `wsl --set-version Ubuntu-24.04 2` |
| Nothing shows when typing the password | Normal. Type it and press Enter. |
| `python: command not found` | Use `python3`, or turn on the environment with `source ~/.venvs/flood/bin/activate`. |
| `(flood)` isn't at the start of the line | You opened a new window. Run the `source` command again. |
| `pip install` fails while building **weasyprint** | Step 3's second command didn't finish. Run it again. |
| `localhost:8000` doesn't open | Is `uvicorn` still running in the terminal? Try http://127.0.0.1:8000/health. |
| `git push` asks for a password | Run `gh auth login` again and choose "authenticate git: Yes". |
| **gitleaks** blocks your commit | It found a key. Remove the key from the file (it belongs in `.env`) and commit again. Never skip the check. |
| `code .` does nothing | Install the WSL extension in VS Code (step 5), then close and reopen the Ubuntu window. |
