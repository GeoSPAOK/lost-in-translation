# Agent guide: set up this project on a new computer

For a coding agent such as Claude Code that is asked to bring this project to life on another computer. Follow the steps in order. The whole job takes about 30 minutes, needs no API key until step 6 and costs nothing until a question is typed into the chat page.

Read `CLAUDE.md` first: it holds the rules of the project. `REPRODUCE.md` explains the same steps for a person.

## Rules that matter here

- Start no paid run: no `python -m text2sql.agent ...`, no `--run`, no `--api-budget`, no `python -m text2sql.replay` under a new name. All runs are done and stored.
- Never edit, delete or rebuild by hand anything under `data/runs/`, `data/analysis/semantic/`, or a review sheet. They are research data.
- Never print, commit or ask for the API key in the chat. Only the owner types it into `.env`.
- If a step fails, stop and report the exact lines. Do not change data or code to make a check pass.

## Steps

**1. Clone.**

```powershell
git clone https://github.com/SafiUllahAdam/lost-in-translation.git
cd lost-in-translation
```

**2. Build the environment.** Try A. If it fails, use B, which is how the first environment was made.

```powershell
# A
conda env create -f environment.yml
# B
conda create -n ai-agents python=3.12 -y
conda activate ai-agents
pip install -r requirements.txt
```

`environment.yml` was solved by conda but never built to the end on the first computer. Tell the owner which way worked: spec 13 still lists this as not tried.

**3. Check the versions.**

```powershell
conda activate ai-agents
python -c "import sys, sqlite3; print(sys.version.split()[0], sqlite3.sqlite_version)"
```

Expected: Python `3.12.x`. The experiments ran on Python `3.12.16` with SQLite `3.54.1`. Another SQLite version is no error by itself: step 4 decides.

**4. Rebuild and compare every result.** 5 to 20 minutes. The first run downloads Spider, about 200 MB.

```powershell
python -m text2sql.reproduce
```

Expected last line: `REPRODUCED: every rebuilt file equals the committed one, byte for byte.` With `NOT REPRODUCED`, report the lines above it and stop. The check has already put the changed files back.

**5. Run the tests and print the headline table.**

```powershell
pytest
python -c "import pandas as pd; r = pd.concat([pd.read_csv('data/results/test_scores.csv'), pd.read_csv('data/results/test_verified_scores.csv')]); print((r.groupby(['mode', 'language'])['correct'].mean().unstack() * 100).round(1))"
```

Expected: every test passes, and the table shows execution accuracy in percent:

| mode | en | ur |
|---|---|---|
| correction | 85.0 | 82.5 |
| reflexion | 83.5 | 82.0 |
| single | 86.5 | 86.0 |
| verified | 86.5 | 83.0 |
| verified_reflexion | 83.5 | 83.0 |

These are the numbers of the README. The semantic numbers come from `data/results/semantic_test.csv`: 84.2 % by execution and 96.1 % by meaning over 2,000 runs.

**6. Start the chat demo.**

```powershell
streamlit run app.py
```

The page opens at `http://localhost:8501` and builds its shop database by itself. It loads without a key. A question needs the key: ask the owner to copy `.env.example` to `.env` and to type the key into it. Every question costs about 0.8 cents, so type none yourself unless the owner asks. The sidebar of the page lists what the shop holds: sales from January to June 2026, 14 products in 5 categories, 4 cities and 3 payment methods.

Hosting on Streamlit Community Cloud is done by the owner in a browser. The steps are in the README under "Chat demo".

**7. Optional.** `python -m text2sql.reproduce --notebooks` also runs the 12 notebooks, about 10 more minutes. `python -m ipykernel install --user --name ai-agents --display-name "Python (ai-agents)"` registers the kernel for VS Code.

## Before a commit

Give git the owner's name and email first, as on the first computer, so GitHub shows one author. Then follow the git rule of `CLAUDE.md`: commit and push only when the owner asks, on `main`, with no `Co-Authored-By` line.

## Report to the owner

About 100 words: which environment route worked, the versions of step 3, the last line of step 4, the number of tests passed, whether the table of step 5 matches, and whether the page of step 6 opened.
