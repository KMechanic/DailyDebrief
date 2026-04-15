"""
╔══════════════════════════════════════════════════════════════════╗
║              DAY 13 — DAILY DEBRIEF (DailyDebrief)             ║
║   A "flight data recorder" for your developer day               ║
║   Tech: ollama · gitpython · pathlib · rich · subprocess        ║
╚══════════════════════════════════════════════════════════════════╝

HOW THE WHOLE THING WORKS (Big Picture):
  1. Collect raw data from 4 sources (git, shell, files, clipboard)
  2. Merge everything into one big text block
  3. Send that text to a local LLM (Ollama) with a tight prompt
  4. The LLM returns a 5-section structured debrief
  5. Rich prints it beautifully in your terminal

DEPENDENCIES (install inside your venv):
  pip install gitpython rich requests
  (ollama must be running: `ollama serve`)
"""

# ─────────────────────────────────────────────────────────────────
# SECTION 1 — IMPORTS
# Each import gives us a specific superpower.
# ─────────────────────────────────────────────────────────────────

import subprocess          # Lets us run shell commands from Python
import json                # For parsing JSON responses from Ollama API
import requests            # HTTP library — we use it to talk to Ollama's local server
from pathlib import Path   # Modern, clean way to work with file system paths
from datetime import datetime, timedelta  # For comparing timestamps ("was this modified today?")

# git — from the gitpython package — lets us read commit history programmatically
try:
    import git
    GIT_AVAILABLE = True
except ImportError:
    GIT_AVAILABLE = False
    print("[WARNING] gitpython not installed. Run: pip install gitpython")

# rich — for beautiful, colored terminal output
from rich.console import Console
from rich.panel import Panel
from rich.text import Text
from rich.rule import Rule
from rich import print as rprint

# ─────────────────────────────────────────────────────────────────
# SECTION 2 — CONFIGURATION
# Change these settings to match your setup.
# ─────────────────────────────────────────────────────────────────

# Where Ollama is running (default is localhost port 11434)
OLLAMA_URL = "http://localhost:11434/api/generate"

# Which Ollama model to use — change to whatever you have pulled
# Common options: "llama3", "mistral", "phi3", "gemma2"
OLLAMA_MODEL = "llama3"

# How many hours back to look for "today's" activity
LOOKBACK_HOURS = 24

# The folder to scan for recently modified files
# Path.home() = your home directory e.g. /Users/yourname
SCAN_DIR = Path.home()

# File extensions we care about (developer-relevant files)
INTERESTING_EXTENSIONS = {".py", ".js", ".ts", ".sh", ".md", ".json", ".yaml", ".yml", ".txt", ".rs", ".go"}

# How many shell history lines to grab
SHELL_HISTORY_LINES = 50

# ─────────────────────────────────────────────────────────────────
# SECTION 3 — DATA SOURCE 1: GIT COMMITS
#
# CONCEPT: We look for any git repository on your machine and read
# the commit log for today. Each commit = a unit of work you shipped.
# gitpython gives us Python objects for commits so we don't have to
# parse raw `git log` output ourselves.
# ─────────────────────────────────────────────────────────────────

def collect_git_data() -> str:
    """
    Finds git commits made in the last LOOKBACK_HOURS hours.
    Returns a string summary of those commits.
    """
    # If gitpython wasn't importable, skip this source
    if not GIT_AVAILABLE:
        return "Git data unavailable (gitpython not installed)."

    # Calculate the cutoff time — anything before this is "not today"
    cutoff = datetime.now() - timedelta(hours=LOOKBACK_HOURS)

    commits_found = []  # We'll collect commit messages here

    # Search common places where you might have git repos
    # Path(".")  = current directory where you run this script
    search_paths = [Path("."), Path.home() / "projects", Path.home() / "code", Path.home() / "dev"]

    for search_path in search_paths:
        # Skip paths that don't exist on your machine
        if not search_path.exists():
            continue

        # Walk through subdirectories looking for .git folders
        # rglob("*.git") would be slow; instead we check direct children
        for candidate in [search_path] + list(search_path.iterdir() if search_path.is_dir() else []):
            if not (candidate / ".git").exists():
                continue  # Not a git repo, skip

            try:
                # Open the repo with gitpython
                repo = git.Repo(candidate)

                # Iterate through the commit history (most recent first)
                for commit in repo.iter_commits():
                    # Convert Unix timestamp → Python datetime for comparison
                    commit_time = datetime.fromtimestamp(commit.committed_date)

                    # Stop looking if we've gone past our time window
                    if commit_time < cutoff:
                        break

                    # Format a readable one-liner for this commit
                    commits_found.append(
                        f"[{commit_time.strftime('%H:%M')}] {repo.working_dir.split('/')[-1]}: "
                        f"{commit.message.strip()[:80]}"  # Truncate long messages
                    )

            except (git.InvalidGitRepositoryError, git.GitCommandError, PermissionError):
                # Silently skip repos we can't read
                continue

    # If no git repo exists anywhere, create a tiny test repo so the script still works
    if not commits_found:
        test_repo_path = Path("/tmp/debrief_test_repo")
        if not test_repo_path.exists():
            test_repo_path.mkdir(parents=True, exist_ok=True)
            test_repo = git.Repo.init(test_repo_path)
            (test_repo_path / "hello.py").write_text("print('hello world')\n")
            test_repo.index.add(["hello.py"])
            test_repo.index.commit("Initial commit: hello world test")
            commits_found.append("[test] debrief_test_repo: Initial commit: hello world test")

        return "No real git commits today. Created test repo at /tmp/debrief_test_repo."

    return "\n".join(commits_found)


# ─────────────────────────────────────────────────────────────────
# SECTION 4 — DATA SOURCE 2: SHELL HISTORY
#
# CONCEPT: Your shell (zsh or bash) keeps a log of every command
# you've typed. We read the last N lines of that file.
# On macOS, zsh is default → ~/.zsh_history
# Bash uses → ~/.bash_history
# zsh stores lines like: ": 1713000000:0;git commit -m 'fix'"
# We strip the timestamp prefix to get just the command.
# ─────────────────────────────────────────────────────────────────

def collect_shell_history() -> str:
    """
    Reads your recent shell command history.
    Returns the last SHELL_HISTORY_LINES commands as a string.
    """
    # Try zsh first (default on macOS), then bash
    history_paths = [
        Path.home() / ".zsh_history",   # zsh (macOS default)
        Path.home() / ".bash_history",  # bash
    ]

    for history_path in history_paths:
        if not history_path.exists():
            continue  # This shell history file doesn't exist, try next

        try:
            # Read the file as bytes first to handle encoding issues
            # zsh history can have weird byte sequences
            raw_bytes = history_path.read_bytes()
            raw_text = raw_bytes.decode("utf-8", errors="replace")

            lines = raw_text.strip().splitlines()

            # Grab the last N lines
            recent_lines = lines[-SHELL_HISTORY_LINES:]

            # zsh history lines look like: ": 1713000000:0;actual command here"
            # We only want "actual command here" — so we split on ";" and take everything after
            cleaned = []
            for line in recent_lines:
                if line.startswith(":") and ";" in line:
                    # This is a zsh-formatted line — strip the timestamp prefix
                    command = line.split(";", 1)[-1].strip()
                else:
                    # Plain bash-style line — use as-is
                    command = line.strip()

                if command:  # Skip empty lines
                    cleaned.append(command)

            return "\n".join(cleaned) if cleaned else "Shell history is empty."

        except (PermissionError, OSError) as e:
            return f"Could not read shell history: {e}"

    return "No shell history file found (checked ~/.zsh_history and ~/.bash_history)."


# ─────────────────────────────────────────────────────────────────
# SECTION 5 — DATA SOURCE 3: RECENTLY MODIFIED FILES
#
# CONCEPT: pathlib lets us walk the filesystem. We look at every
# file's "last modified" timestamp. If it was touched in the last
# LOOKBACK_HOURS hours AND has an interesting extension, we log it.
# This tells us WHAT FILES we worked on today.
# ─────────────────────────────────────────────────────────────────

def collect_modified_files() -> str:
    """
    Scans your home directory for files modified in the last 24 hours.
    Returns a list of file paths with their modification times.
    """
    cutoff = datetime.now() - timedelta(hours=LOOKBACK_HOURS)
    modified_files = []

    # Directories to skip — they're either system-level or too large to scan
    skip_dirs = {
        ".git", "node_modules", "__pycache__", ".venv", "venv",
        "env", ".env", "Library", "Applications", ".Trash",
        "Movies", "Music", "Pictures"
    }

    try:
        # rglob("*") recursively finds EVERY file under SCAN_DIR
        for file_path in SCAN_DIR.rglob("*"):
            # Skip directories themselves (we only want files)
            if not file_path.is_file():
                continue

            # Skip if any parent folder is in our skip list
            if any(part in skip_dirs for part in file_path.parts):
                continue

            # Skip files with extensions we don't care about
            if file_path.suffix.lower() not in INTERESTING_EXTENSIONS:
                continue

            try:
                # Get when this file was last modified
                mod_time = datetime.fromtimestamp(file_path.stat().st_mtime)

                # Only include files modified within our time window
                if mod_time >= cutoff:
                    modified_files.append(
                        f"[{mod_time.strftime('%H:%M')}] {file_path}"
                    )
            except (PermissionError, OSError):
                continue  # Skip files we can't read metadata for

    except PermissionError:
        return "Permission denied scanning home directory."

    if not modified_files:
        return "No developer files were modified today."

    # Sort by time (the timestamp is at the start of each string)
    modified_files.sort()

    # Return max 30 files to avoid overwhelming the LLM
    return "\n".join(modified_files[:30])


# ─────────────────────────────────────────────────────────────────
# SECTION 6 — DATA SOURCE 4 (YOUR ADDITION): CLIPBOARD CONTENT
#
# CONCEPT: Whatever is on your macOS clipboard right now tells us
# what you were last working with — code you copied, an error
# message, a URL, a command. `pbpaste` is a built-in macOS tool
# that prints the current clipboard to stdout.
# subprocess.run() lets us call that tool from Python.
#
# WHY THIS IS USEFUL: Developers copy error messages, Stack Overflow
# snippets, function signatures. The clipboard is a real-time signal
# of what you were debugging or building.
# ─────────────────────────────────────────────────────────────────

def collect_clipboard() -> str:
    """
    Reads the current macOS clipboard using the `pbpaste` command.
    Returns the clipboard content as a string.
    This is Data Source 4 — the 'bonus' source we added.
    """
    try:
        # subprocess.run() executes a shell command
        # capture_output=True means we capture stdout/stderr instead of printing them
        # text=True means we get a string back instead of bytes
        result = subprocess.run(
            ["pbpaste"],          # The command to run (macOS only)
            capture_output=True,  # Capture the output
            text=True,            # Decode bytes → string automatically
            timeout=5             # Don't hang forever if something goes wrong
        )

        # result.stdout contains what pbpaste printed
        clipboard_text = result.stdout.strip()

        if not clipboard_text:
            return "Clipboard is empty."

        # Truncate to 500 chars so we don't flood the LLM prompt
        if len(clipboard_text) > 500:
            clipboard_text = clipboard_text[:500] + "\n... [truncated]"

        return clipboard_text

    except FileNotFoundError:
        # pbpaste doesn't exist (non-macOS system)
        return "pbpaste not available (this source requires macOS)."
    except subprocess.TimeoutExpired:
        return "Clipboard read timed out."
    except Exception as e:
        return f"Could not read clipboard: {e}"


# ─────────────────────────────────────────────────────────────────
# SECTION 7 — DATA AGGREGATION
#
# CONCEPT: Now we call all 4 collector functions and bundle their
# output into one structured text block. This is the "aggregation"
# step — like a black box recorder pulling from multiple sensors.
# ─────────────────────────────────────────────────────────────────

def aggregate_all_data() -> dict:
    """
    Calls all 4 data sources and returns a dict of {source_name: data_string}.
    The dict makes it easy to both display AND feed to the LLM.
    """
    console = Console()  # Rich console for status messages

    console.print("[bold cyan]📡 Collecting data from 4 sources...[/bold cyan]\n")

    # ── Source 1: Git commits ──────────────────────────────────────
    console.print("[yellow]  [1/4] Scanning git repositories...[/yellow]")
    git_data = collect_git_data()

    # ── Source 2: Shell history ────────────────────────────────────
    console.print("[yellow]  [2/4] Reading shell history...[/yellow]")
    shell_data = collect_shell_history()

    # ── Source 3: Modified files ───────────────────────────────────
    console.print("[yellow]  [3/4] Finding recently modified files...[/yellow]")
    files_data = collect_modified_files()

    # ── Source 4: Clipboard ────────────────────────────────────────
    console.print("[yellow]  [4/4] Reading clipboard content...[/yellow]")
    clipboard_data = collect_clipboard()

    console.print("\n[bold green]✅ All sources collected![/bold green]\n")

    return {
        "git_commits": git_data,
        "shell_history": shell_data,
        "modified_files": files_data,
        "clipboard": clipboard_data,
    }


# ─────────────────────────────────────────────────────────────────
# SECTION 8 — BUILD THE LLM PROMPT
#
# CONCEPT: The prompt is the most important part. A vague prompt
# gets a vague response. We use a technique called "structured
# output prompting" — we tell the LLM exactly what format to use,
# what sections to fill in, and that it MUST follow the structure.
# This "tightened" prompt is what the task asks us to tune.
# ─────────────────────────────────────────────────────────────────

def build_prompt(data: dict) -> str:
    """
    Constructs the full prompt we'll send to the LLM.
    Combines all 4 data sources into a single context block,
    then gives the LLM strict instructions on how to respond.
    """

    # Format the raw data into a readable context block
    context = f"""
=== GIT COMMITS (today) ===
{data['git_commits']}

=== SHELL HISTORY (recent commands) ===
{data['shell_history']}

=== RECENTLY MODIFIED FILES ===
{data['modified_files']}

=== CLIPBOARD CONTENT (last copied) ===
{data['clipboard']}
"""

    # The prompt itself — tightly structured so the LLM can't wander off
    # The key trick: we give it LABELED SECTIONS it must fill in.
    # We also say "exactly 1-2 sentences each" to prevent essays.
    prompt = f"""You are a senior developer's personal AI assistant that writes end-of-day debriefs.

Analyze the following raw developer activity data collected today and produce a structured daily debrief.

--- ACTIVITY DATA ---
{context}
--- END DATA ---

You MUST respond with EXACTLY this structure. Do not add any extra text before or after. Each section must be 1-2 sentences only.

WHAT I BUILT:
[Summarize the main thing(s) created or worked on based on git commits and modified files]

WHAT BROKE:
[Identify errors, failed commands, debugging sessions, or problems from the shell history and clipboard]

WHAT I LEARNED:
[Infer one key technical concept or lesson based on the commands used and files touched]

WHAT'S NEXT:
[Suggest 1-2 logical next steps based on today's progress]

OVERALL RATING:
[Rate today's productivity as a fraction (e.g. 7/10) with one sentence of justification]
"""

    return prompt


# ─────────────────────────────────────────────────────────────────
# SECTION 9 — CALL THE LOCAL LLM (OLLAMA)
#
# CONCEPT: Ollama runs a local AI model on your machine (no internet
# needed). It exposes a simple HTTP API at localhost:11434.
# We send a POST request with our prompt and model name,
# and get a streaming response back.
# "stream: false" means we wait for the FULL response before
# processing it (simpler for beginners; streaming is more complex).
# ─────────────────────────────────────────────────────────────────

def query_ollama(prompt: str) -> str:
    """
    Sends the prompt to Ollama's local HTTP API.
    Returns the LLM's response text.
    """
    # The payload (body) we send to Ollama
    payload = {
        "model": OLLAMA_MODEL,   # Which model to use (e.g. "llama3")
        "prompt": prompt,         # Our carefully crafted prompt
        "stream": False,          # Wait for full response (not streaming)
        "options": {
            "temperature": 0.3,   # Low temperature = more focused/predictable output
            "num_predict": 512,   # Max tokens in the response (~400 words)
        }
    }

    try:
        # Send the HTTP POST request to Ollama
        # timeout=120 means wait up to 2 minutes for a response (LLMs can be slow)
        response = requests.post(
            OLLAMA_URL,
            json=payload,         # Automatically sets Content-Type: application/json
            timeout=120
        )

        # Raise an exception if Ollama returned an error status (4xx, 5xx)
        response.raise_for_status()

        # Parse the JSON response body
        result = response.json()

        # Ollama returns: {"response": "..the LLM output..", "done": true, ...}
        return result.get("response", "No response from model.")

    except requests.exceptions.ConnectionError:
        return (
            "❌ ERROR: Cannot connect to Ollama.\n"
            "Make sure Ollama is running: open a new terminal and type `ollama serve`\n"
            f"Then make sure you have the model: `ollama pull {OLLAMA_MODEL}`"
        )
    except requests.exceptions.Timeout:
        return "❌ ERROR: Ollama timed out. The model may be too large or busy. Try a smaller model."
    except requests.exceptions.HTTPError as e:
        return f"❌ ERROR: Ollama HTTP error: {e}"
    except json.JSONDecodeError:
        return "❌ ERROR: Ollama returned invalid JSON. Is it running correctly?"


# ─────────────────────────────────────────────────────────────────
# SECTION 10 — DISPLAY THE RESULTS WITH RICH
#
# CONCEPT: `rich` is a Python library for beautiful terminal output.
# Panel = a bordered box with a title
# Rule = a horizontal line divider
# Text = colored/styled text
# We display:
#   1. The raw collected data (so you can verify it's right)
#   2. The LLM's structured debrief in a nice box
# ─────────────────────────────────────────────────────────────────

def display_results(data: dict, debrief: str) -> None:
    """
    Uses rich to display the raw data and the LLM debrief beautifully.
    """
    console = Console()

    # ── Show raw data summary ──────────────────────────────────────
    console.print(Rule("[bold blue]📊 RAW DATA COLLECTED TODAY[/bold blue]"))

    # Git commits panel
    console.print(Panel(
        data["git_commits"],
        title="[bold green]🔀 Git Commits[/bold green]",
        border_style="green"
    ))

    # Shell history panel (show just last 10 lines to save space)
    shell_preview = "\n".join(data["shell_history"].splitlines()[-10:])
    console.print(Panel(
        shell_preview + "\n[dim]... (showing last 10 commands)[/dim]",
        title="[bold yellow]💻 Shell History (preview)[/bold yellow]",
        border_style="yellow"
    ))

    # Modified files panel
    console.print(Panel(
        data["modified_files"],
        title="[bold magenta]📁 Modified Files[/bold magenta]",
        border_style="magenta"
    ))

    # Clipboard panel
    console.print(Panel(
        data["clipboard"],
        title="[bold cyan]📋 Clipboard Content[/bold cyan]",
        border_style="cyan"
    ))

    # ── Show the LLM debrief ───────────────────────────────────────
    console.print("\n")
    console.print(Rule("[bold white]🤖 AI-GENERATED DAILY DEBRIEF[/bold white]"))

    # Color each section differently for readability
    # We parse the debrief by looking for our known section headers
    sections = {
        "WHAT I BUILT:": "bold green",
        "WHAT BROKE:": "bold red",
        "WHAT I LEARNED:": "bold cyan",
        "WHAT'S NEXT:": "bold yellow",
        "OVERALL RATING:": "bold magenta",
    }

    # Build a Rich Text object with colored section headers
    styled_debrief = Text()
    current_line_buffer = ""

    for line in debrief.splitlines():
        line_stripped = line.strip()
        matched_section = None

        for header, style in sections.items():
            if line_stripped.upper().startswith(header.upper()):
                matched_section = (header, style)
                break

        if matched_section:
            # Print the header in color, rest of line in white
            header, style = matched_section
            rest_of_line = line_stripped[len(header):].strip()
            styled_debrief.append(f"\n{header} ", style=style)
            styled_debrief.append(rest_of_line + "\n")
        else:
            # Regular body text
            styled_debrief.append(line + "\n")

    # Wrap the styled text in a panel
    console.print(Panel(
        styled_debrief,
        title=f"[bold white]📋 Daily Debrief — {datetime.now().strftime('%A, %B %d %Y')}[/bold white]",
        border_style="white",
        padding=(1, 2)
    ))

    console.print(Rule("[dim]Generated by DailyDebrief · Day 13[/dim]"))


# ─────────────────────────────────────────────────────────────────
# SECTION 11 — MAIN ENTRY POINT
#
# CONCEPT: In Python, `if __name__ == "__main__"` means:
# "Only run this block if the script is executed directly"
# (not imported as a module by another script).
# This is the standard Python pattern for runnable scripts.
# ─────────────────────────────────────────────────────────────────

def main():
    """
    Orchestrates the full pipeline:
      collect → aggregate → prompt → LLM → display
    """
    console = Console()

    # Welcome banner
    console.print(Panel(
        "[bold white]DailyDebrief[/bold white] — Your AI-powered end-of-day report\n"
        "[dim]Collecting from: Git · Shell History · Modified Files · Clipboard[/dim]",
        title="[bold cyan]🚀 Day 13 · BuildCored[/bold cyan]",
        border_style="cyan"
    ))
    console.print()

    # STEP 1: Collect all data from 4 sources
    data = aggregate_all_data()

    # STEP 2: Build the structured LLM prompt
    console.print("[bold cyan]🧠 Building LLM prompt...[/bold cyan]")
    prompt = build_prompt(data)

    # STEP 3: Query Ollama
    console.print(f"[bold cyan]⏳ Querying Ollama ({OLLAMA_MODEL})... this may take 30-60 seconds...[/bold cyan]\n")
    debrief = query_ollama(prompt)

    # STEP 4: Display everything beautifully
    display_results(data, debrief)


# This is the entry point — Python runs main() when you execute the script
if __name__ == "__main__":
    main()