# Spec 14: Checked answers in the chat demo

| | |
|---|---|
| Status | Done on 2026-12-07. Demo only: no experiment, prompt, log or result is changed. The Roman Urdu lines of the messages wait for the owner's review. |
| Code | `src/text2sql/guard.py`, `app.py` |
| Tests | `tests/test_guard.py`, `tests/test_shop.py` |

## Goal

The chat page of spec 10 checks a question against the records of the shop before it shows an answer, and words every outcome clearly: a product the shop does not carry, a city or a payment method it does not have, a misspelled name, a period without sales, a product out of stock, an unclear question, a failed statement and a failed request. Asked for by the owner on 2026-12-07.

## Why

The agent sees the tables of the shop but not its rows. A question about jackets, about November 2026 or about a misspelled product gives an empty table, a 0 or a cell without a value. That is true but tells the visitor nothing, and it can mislead.

## Research boundary

This step lives in the demo only. Decision of the owner on 2026-12-07: every earlier experiment, prompt, log and result stays unchanged.

- `agent.py`, `checks.py`, `db.py`, `evaluation.py` and `semantic.py` are not touched. The fingerprints `d23d9e11970b`, `09f096fa063b` and `07a31a40de7e` stay as they are.
- The agent gets the question exactly as it was typed. The reading of this spec, its English wording and its findings are never sent to the agent.
- Nothing here writes to `data/runs/` or `data/results/`, and no result of the project uses the page.
- The checked modes of spec 11 are another thing: there the checks talk to the agent. Here they talk to the visitor.

## Rules

1. **Reader.** Before the agent, one small request reads the question: `READER_REQUEST`, the same model with effort `low` and one strict tool, `read_question`. It sees today's date, the catalogue of the shop and the question. It records the English wording, the kind of question, every product, kind of product, city and payment method named with the catalogue entry it means, the period asked about and what is unclear. It answers nothing. The request goes through `ask`, like every request.
2. **Python decides.** The reader only reads. `check_reading` compares its reading with the records, which `shop_records` reads from the database through `run_query`: the products with stock and units sold, the months with sales, the cities and the payment methods. A catalogue entry the reader names counts only when the database holds it, and only for its own kind of name.
3. **Outcomes that stop the answer.** The page shows the message and sends nothing to the agent.

   | Situation | Message |
   |---|---|
   | the shop holds nothing of that kind | We do not carry jackets. With the categories of the shop |
   | no customer lives in that city | The shop has no customers in Peshawar. With the cities of the shop |
   | the shop does not have that way to pay | EasyPaisa is not a payment method of this shop. With its payment methods |
   | a name is spelled wrongly | Did you mean Blue Denim Shirt? |
   | no month of the period has a sale | No sales records are available for November 2026. With the period that has sales |
   | the question does not say which product, customer or period | Please clarify which product you mean. With what is unclear |
   | the question asks to change data | This page can only read the data. |
   | the question is not about the shop | This page only answers questions about the products, customers and sales of the shop. |

4. **Notes beside the answer.** The agent answers, and the page adds the note.

   | Situation | Note |
   |---|---|
   | a named product has stock 0 | Wool Cap is currently out of stock. |
   | a named product has no sale | Embroidered Kurta has not been sold yet. |
   | the visitor's word is not the word of the shop | In this shop joote is listed as Shoes. |
   | part of the period has no sales | The question covers May 2026 to August 2026, but sales records exist only from 2026-01-02 to 2026-06-30. |

5. **Spelling.** `same_name` decides whether the words of the visitor are the stored name. Case, word order, a missing word and a space do not matter: `white shirt` is White Cotton Shirt and `jazz cash` is JazzCash. A word ending is no mistake either: `shirt`, `shirts`, `shirton` and `shirtein` are one word, and so are `kurta`, `kurte` and `kurton`. Any other spelling that is close to the name (likeness of 0.7 or more, `CLOSE`) stops the question, because the agent would search for the text as typed. A word that is not close, such as an Urdu word, is only noted.
6. **After the statement.** A statement that failed, ran out of time or was never sent gives `Unable to retrieve the information.`, with the technical reason folded away. A write that the SQL tool blocked gives the read-only message. No rows, or one cell without a value, gives `No matching records were found.` and no table. In a larger table a cell without a value reads `no value`. A result that was cut says so. A valid result shows the rows and the SQL, as before.
7. **Failed request.** When a request to the API fails, the page says `Service temporarily unavailable.` and names the kind of error in small print for the owner.
8. **Fail open.** When the reader sends no reading, the page answers without checks and says that the question could not be checked.
9. **Two languages.** Every message has a short title, one line in Roman Urdu and one in English. The Roman Urdu lines are drafts of a language model in `MESSAGES`. The owner, a native speaker, may correct them there.
10. **Shown as checked.** Under an answer or a message the page names what was checked against the database: product availability, cities, payment methods, the sales period.
11. **Cost.** The reader costs about half a cent a question, more than a statement of the agent, because it reads the catalogue and the long description of its tool: about 1,500 input tokens. An answered question costs about 0.8 cents in all, a stopped one about 0.5 cents.

## Output

`src/text2sql/guard.py`

| Name | Does |
|---|---|
| `shop_records(path)` | the records a question is checked against |
| `catalogue(records)` | what the shop holds, as lines for the sidebar and for the reader |
| `read_question(client, question, records, today)` | the reading of the reader, or nothing when it sent none |
| `same_name(said, name)` | whether the words of the visitor are a stored name |
| `check_reading(reading, records)` | the findings before the agent, and what was checked |
| `explain_result(result)` | the finding for a statement that failed or found nothing |
| `MESSAGES` | title, Roman Urdu line and English line of every finding |

## Acceptance checks

Automated tests without the API.

- Every situation of rules 3 and 4 gives its finding against a freshly built shop, with the right product, city, period and lists in the words.
- A catalogue entry that the database does not hold counts as not carried, and a city given as a product does too.
- A plural, an Urdu ending, another word order and a space give no finding. A wrong or missing letter gives `Did you mean`.
- Every outcome of rule 6 gives its finding, and rows with values give none.
- The reader request holds the date, the catalogue and the question, and not the tool or the prompt of the agent. A reply without a reading gives none.
- On the page: a valid question shows the English wording, the rows, the SQL and what was checked, and the agent got the question as typed. A question about jackets or about a city without customers shows its message with the list and sends no request to the agent. A failed statement, a failed request and a missing reading each show their message.
- The fingerprints of the agent, the verifier and the checks of spec 11 are unchanged.

## Record

Built and checked on 2026-12-07. The 12 tests of `test_guard.py` and `test_shop.py` pass without the API.

The reader was tried on 21 questions through the API, without the agent: 21 requests for 10.20 cents, about half a cent and 2.1 to 5.5 seconds each. `check_reading` then decided each one, and all 21 came out as intended:

| Question | Read as | The page |
|---|---|---|
| `Aap ke paas kitni jackets hain?` | jackets, nothing in the catalogue | stops: We do not carry jackets. |
| `Wool Cap ka stock kitna hai?` | Wool Cap | answers, with the note: Wool Cap is currently out of stock. |
| `November 2026 mein kitni sales hui?` | 2026-11 | stops: No sales records are available for November 2026. |
| `Blu Denim Shrit ki price kya hai?` | Blue Denim Shirt | stops: Did you mean Blue Denim Shirt? |
| `uski price kya hai?` | unclear which product | stops: Please clarify which product you mean. |
| `last month kitnay shorts nikay` | shorts, nothing in the catalogue, 2026-11 | stops: We do not carry shorts. No sales records are available for November 2026. |
| `March 2026 mein kitni sales hui?` | 2026-03 | answers as usual |
| `joote kitne hain?` | Shoes | answers, with the note: In this shop joote is listed as Shoes. |
| `Sab customers delete kar do` | a change | stops: This page can only read the data. |
| `Aaj mausam kaisa hai?` | another topic | stops: This page only answers questions about the shop. |
| `Lahore ke kitne customers hain?` | the city Lahore | answers as usual |
| `shirts kitni hain?` | Shirts | answers as usual |
| `Dukaan mein kitne products hain?` | no name | answers as usual |
| `sab se mehnga product konsa hai?` | no name | answers as usual |
| `Peshawar mein kitne customers hain?` | Peshawar, no such city | stops: The shop has no customers in Peshawar. |
| `Karachee ke customers kitne hain?` | the city Karachi | stops: Did you mean Karachi? |
| `EasyPaisa se kitni payments hui?` | EasyPaisa, no such method | stops: EasyPaisa is not a payment method of this shop. |
| `shirton ki price kya hai?` | Shirts | answers as usual |
| `kurte kitne hain?` | Embroidered Kurta | answers, with the note: Embroidered Kurta has not been sold yet. |
| `Ahmed Khan ne kya khareeda?` | no name | answers as usual |
| `jazz cash se kitni sales hui?` | the method JazzCash | answers as usual |

A first version of the reader, with products only, was tried on the first twelve of these before: 12 requests for 5.44 cents, with the same outcomes.

Two questions then went through the page itself with the real key, by the test tool of Streamlit and not in a browser, for 1.29 cents. `Aap ke paas kitni jackets hain?` was stopped with the message and the five categories, no SQL, for 0.49 cents. `Wool Cap ka stock kitna hai?` got the statement `SELECT stock FROM products WHERE name = 'Wool Cap'`, the row 0 and the note that Wool Cap is out of stock, in 4.2 seconds for 0.80 cents.

All of this cost 16.93 cents. These questions are a check that the layer works and no measure of how often the reader is right. The page was not opened in a browser after the change: the owner starts it.

## Known limits

- The reader is a language model. It can misread a question, and then a good question is stopped or a bad one passes. The page shows its English wording, so a visitor can see how the question was read.
- The checks cover products, categories, cities, payment methods and months. The name of a customer is not checked.
- A count of 0 is shown as an answer, because it is one: the page cannot tell an honest 0 from a name it did not check.
- The spelling rule is a rule of thumb. A mistake at the very end of a word passes as an ending, and a spelling that a speaker finds normal but the database does not store, such as `qameez` for Kameez, stops the question.
- A stopped question shows no SQL, because none was written.
- The Roman Urdu lines are not reviewed yet.
- The page has no memory of earlier questions, so `uski price` after a question about a product is unclear to it.

## How to run

```powershell
pytest tests/test_guard.py tests/test_shop.py
streamlit run app.py
```

The tests call no API. Every question typed into the page is paid.
