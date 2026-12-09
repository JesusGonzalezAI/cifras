# cifras

A small Python library that checks that every number in an LLM answer comes from the data the model was given, or from a simple calculation between numbers of the answer. No model call, no dependencies.

**If you decide**
- If your agent answers questions about money, invoices or measurements, a wrong digit is worse than a wrong sentence, and a second model call to review the answer is slow.
- In my agent, that review took about a third of the total time of a turn. Plain Python was enough to clear 11 of 12 questions; only the doubtful ones go to the model.
- It does not prove an answer is right. It proves that no number was made up, and tells you which ones to look at.

**If you build**

```bash
pip install .          # from a clone; not published on PyPI
```

```python
import json
from cifras import sin_explicar

sales = json.dumps({"rows": [{"mes": "2026-09", "total": 4120.50},
                             {"mes": "2026-08", "total": 4384.29}]})

# Every number comes from the tool result (note the Spanish format "4.120,50 €"):
sin_explicar("Septiembre: 4.120,50 € frente a 4.384,29 € de agosto, 263,79 € menos.", [sales])
# -> []      (263,79 is the difference of the two figures in the answer)

# A made-up number is returned:
sin_explicar("En septiembre el total fue 4.250,00 €.", [sales])
# -> ['4.250,00']
```

`sin_explicar(answer, sources)` takes the answer text and a list of source strings (tool results, the user question, instructions) and returns the list of numbers it could not explain. An empty list means every figure is traceable. A non-empty list is your cue to run the slower check, for example with a second model call, only on those numbers.

## What it understands

- **Spanish and JSON number formats.** `4.858,34 €` in the answer matches `4858.34` in the data. An ambiguous number such as `1.046` or `1,234` is checked under every possible reading.
- **Rounding.** The tolerance is half of the last written digit, plus 0.1 % for large rounded figures.
- **Things that are not figures.** Dates, times, versions, model names with digits (`UM580`, `gfx1151`), links, code and years are ignored. `2010 €` is an amount and is checked; `2026` is a year and is not.
- **Simple calculations.** A number can be the sum, difference, product or ratio of two numbers that appear in the answer itself, or the total of a column of a table in the answer.
- **Percentages are stricter.** A percentage that is not in the sources is only accepted if it adds or subtracts other percentages, or if a calculator result in the sources contains it. A division done "in the head" goes to review: the division may be right while the chosen operands are wrong.
- **Units.** `2,45 GHz` matches `2450 MHz`, `99,6 mm` matches `9,96 cm`, and a byte count matches `TB` or `TiB` exactly.
- **Dirty sources.** Escaped JSON dumped as text, URLs glued to JSON and units glued to numbers (`240W`, `2.5s/it`) are cleaned before reading.

## Tests

```bash
python3 -m pytest -q
```

The suite has 19 cases, taken from real answers that failed in the first weeks of use (rewritten with neutral data).

## Why it exists

My agent reviewed its own answers with the model before sending them. That review cost a third of the time of a turn, with thousands of reasoning tokens to end up saying "OK". Looking at the doubts it raised, almost all were numbers that were right but written in a format the check could not read. Teaching Python those formats cleared 11 of 12 questions without the model, and the model review stays as the safety net for the rest.

The code comments and function names are partly in Spanish, because the answers it checks are.

## License

MIT, see [LICENSE](LICENSE). Copyright (c) 2026 Jesús González Asenjo.
