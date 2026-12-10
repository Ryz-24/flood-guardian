# Flash-Flood Trip Guardian

An AI agent that checks a planned trip in Jordan against rain falling over the **upstream basin** of each wadi on the route and against official warnings, recommends go / change / stop, waits for a human to decide, then sends the briefing.

Team visionZ · RoboCraft 2.0.0 · Track 05 (Emergency & Crisis Management)

> **New to the project?** Start with the [team setup guide](docs/setup.md).


## Run it locally
```bash
cd backend
python3 -m venv ~/.venvs/flood && source ~/.venvs/flood/bin/activate
pip install -r requirements-dev.txt
cp ../.env.example ../.env   # then fill in the keys
uvicorn app.main:app --reload
```
## to activate use:
```bash
source ~/.venvs/flood/bin/activate
```

## Project structure
| Folder | What it holds | Owner |
| --- | --- | --- |
| `backend/app/agent` | The agent: understanding, planning, approval pause | Sondos |
| `backend/app/risk` | Priority rule and rain maths | Sondos |
| `backend/app/tools` | Calls to outside services | Ruba |
| `backend/app/actions` | PDF briefing, email, trip log | Ruba |
| `backend/scripts` | One-off data preparation | Ruba |
| `frontend` | The web app | Hadeel |
| `docs` | Contract, technical description, data statement | all |
