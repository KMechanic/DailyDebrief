# Day 13 — DailyDebrief 🧠

> *"A flight data recorder for your developer day."*  
> Collect · Aggregate · Summarize · Display

---

## What This Does

Pulls raw activity data from **4 sources**, feeds it to a **local LLM** (Ollama), and prints a beautiful **5-section structured debrief** in your terminal.

| # | Data Source | Tool Used | What It Captures |
|---|-------------|-----------|-----------------|
| 1 | Git commits | `gitpython` | What you shipped |
| 2 | Shell history | `subprocess` + pathlib | Commands you ran |
| 3 | Modified files | `pathlib` | Files you touched |
| 4 | Clipboard *(bonus)* | `subprocess` (pbpaste) | What you last copied |

---

## Setup (macOS M4)

### Step 1 — Create and activate a virtual environment

```bash
# Navigate to your project folder
mkdir day13_debrief && cd day13_debrief

# Create the virtual environment
python3 -m venv venv

# Activate it — you'll see (venv) in your prompt
source venv/bin/activate
```

### Step 2 — Install dependencies

```bash
# Core dependencies for Day 13
pip install gitpython rich requests

# Install mediapipe (required for the course, pinned version)
pip install mediapipe==0.10.33
```

### Step 3 — Make sure Ollama is running

```bash
# In a SEPARATE terminal tab, start Ollama
ollama serve

# Pull a model if you haven't yet (in another tab)
ollama pull llama3
# or: ollama pull mistral
# or: ollama pull phi3
```

### Step 4 — Copy the script and run it

```bash
# Copy day13_debrief.py into your project folder, then:
python day13_debrief.py
```

---

## What the Output Looks Like

```
╭─────────────────────────────────────────╮
│  🚀 Day 13 · BuildCored                 │
│  DailyDebrief — Your AI-powered report  │
╰─────────────────────────────────────────╯

📊 RAW DATA COLLECTED TODAY
┌─ 🔀 Git Commits ────────────────────────┐
│ [14:32] myproject: add clipboard source │
└─────────────────────────────────────────┘

📋 Daily Debrief — Wednesday, April 15 2025

WHAT I BUILT:  Implemented a 4-source data aggregation pipeline...
WHAT BROKE:    Shell history parsing failed initially due to zsh...
WHAT I LEARNED: Learned how subprocess.run() captures stdout...
WHAT'S NEXT:   Add a 5th source: active browser tabs via...
OVERALL RATING: 8/10 — Solid day with clear progress on the pipeline.
```

---

## Troubleshooting

| Problem | Fix |
|---------|-----|
| `Cannot connect to Ollama` | Run `ollama serve` in a separate terminal |
| `No module named 'git'` | Run `pip install gitpython` inside venv |
| `Shell history empty` | Check if `~/.zsh_history` exists: `ls -la ~/` |
| `LLM ignores structure` | Change `OLLAMA_MODEL` to a larger model like `llama3` |
| `No git commits found` | Script auto-creates a test repo at `/tmp/debrief_test_repo` |

---

## Architecture (The "Flight Recorder" Pattern)

```
[Git Commits] ──┐
[Shell History]─┤──→ [Aggregator] ──→ [LLM Prompt] ──→ [Ollama] ──→ [Rich Display]
[Modified Files]┤
[Clipboard] ────┘
```

This mirrors real-world **telemetry systems**:
- **Git** = version control sensor
- **Shell** = command execution log
- **Files** = filesystem sensor  
- **Clipboard** = active context sensor

---

## Files

```
day13_debrief/
├── venv/                  ← virtual environment (don't commit this)
├── day13_debrief.py       ← main script
└── README.md              ← this file
```

---

*Built for BuildCored Day 13 · Tech: ollama · gitpython · pathlib · rich*