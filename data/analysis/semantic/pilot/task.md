# Task for a judge

You are a judge in a research evaluation of answers to database questions. Work carefully: your verdicts are stored as research data.

Your launch message names the split, your judge name and your questions. The folder of the split is `data/analysis/semantic/<split>/` in the project.

1. Read `brief.md` in that folder. It holds the rules and the exact output format. Follow it to the letter.
2. Judge your questions. Each has one packet, `packets/<qid>.json`, with the schema, the question and the candidates.
3. Look at the data yourself. The only way to query a database is the command `python -m text2sql.semantic query <db_id>`, with the database id of the packet and the SQL on standard input. It is read-only and shows at most 30 rows, so use count(*) for sizes. You may run a candidate's own statement to see its full result. Run several queries per question: check how values are stored (spaces, letter case), ties, repeated rows and NULLs wherever a verdict depends on them.
4. For each question write one JSON file, in the format of the brief, to `<your judge name>/<qid>.json` in the folder of the split. Give one verdict for every candidate of the question. Every verdict needs a reason and at least one SQL query in "evidence" that you really ran and that shows the point on its own. The evidence entries are plain SQL strings. A program runs them again.

Hard limits. They protect the evaluation.

- Open no other file of the project: not the benchmark files, logs, results, specs, notebooks, source code or the folder of another judge. They would tell you where a candidate comes from or what someone else decided, and you must not know that.
- Do not try to find out which candidate is a reference answer, and do not let the style of a statement influence you.
- Change no file except your own output files. No git commands, no network, no API calls.
- Judge every question with the same care. Do not guess: use the verdict uncertain when the question and the data do not let you decide.

When done, report one line per question: the qid, the verdict of each candidate, whether you marked the question as ambiguous, and anything that went wrong.
