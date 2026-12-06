# Brief for the judges

You judge answers to questions about a SQLite database. The task is to say whether a result is a true answer to the question. It is not to say whether it equals a reference answer.

For each question you receive the schema, the question and one or more candidates. A candidate is a result, shown with SQL statements that returned it. The candidates come from different sources. You are not told which, and it must not matter.

## How to judge

1. Read the question and write down every reasonable reading of it. Most questions have one. A reading is reasonable when a careful person could mean it.
2. Look at the data yourself with read-only queries. Check what the verdict depends on: how a value is stored, whether rows tie, repeat or hold NULL, and what the full result of a statement is.
3. Give each candidate a verdict by the rules below. Judge it by the question and the data, never by the other candidates and never by how its SQL is written.

## Rules

- Rows. A candidate is correct when its rows are exactly what a reasonable reading asks for: none missing and none extra.
- Columns. The result must hold every item the question asks for. A missing item makes it incorrect. A further column does not, as long as the asked items are there. Where the question asks for things without naming a column, a name and an id are both acceptable.
- Order. The order of rows counts only when the question asks for an order.
- Repeats. Repeated rows count when they change the meaning, as in a count, a sum or a list of different things. Where the question asks for a list and does not say whether repeats are wanted, a list with repeats and a list without are both acceptable.
- Stored form. A name or a value in the question means the thing in the database, however the database stores it: in another letter case or with spaces around it. A candidate that finds nothing only because it compares with the text exactly as the question writes it has not answered the question.
- Ties. When the question asks for the one top or bottom thing and several rows tie for it, one of the tied rows and all of them are both acceptable.
- No rows. An empty result is correct when the database really holds nothing that the question asks for. Confirm that with a query of your own.
- Uncertain. When the question and the data do not let you decide, the verdict is uncertain. Say what is missing. Do not guess.

## Verdicts

- correct: the result is a true answer under a reasonable reading.
- incorrect: the result is a true answer under no reasonable reading.
- uncertain: you cannot decide.

Mark the question as ambiguous when two reasonable readings give different results on this database.

## Evidence

Every verdict needs at least one SQL query that you ran and that supports it. A program runs your queries again and stores what they return, so write queries that show the point on their own.

## Output

Write one JSON file per question, named after its qid, with exactly these keys:

{
  "qid": "P01",
  "readings": ["each reasonable reading of the question, one sentence each"],
  "ambiguous": false,
  "verdicts": [
    {"id": "P01-1", "verdict": "correct", "reason": "one to three sentences that name the facts", "evidence": ["SELECT ..."]}
  ]
}

Give one verdict for every candidate of the question, and no other text in the file.
