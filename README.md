# Finance Lab

[![Finance Lab checks](https://github.com/sashwattrital01-lgtm/finance-lab/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/sashwattrital01-lgtm/finance-lab/actions/workflows/ci.yml)

Finance Lab is my portfolio of five financial research projects. I built a shared Streamlit dashboard and a command-line tool for each project. The included examples work offline after installation.

Start on **Research overview**. Compare year-over-year revenue, operating income or net income across four companies. Choose a ticker and open its filing debate to check the figures behind the verdict. The overview always shows the bundled examples, even when you work with your own data on another page.

| Project | Try this | Evidence |
|---|---|---|
| [Bull vs. bear](finance_lab/debate.py) | Select Tesla, open Financial checks and follow the operating margin calculation back to the 10-K. | Four US filings, twelve local model calls |
| [Personal inflation](finance_lab/inflation.py) | Try a smaller coffee bag at the same price. Check the size conversion and its effect in dollars. | Fictional receipts, US grocery CPI |
| [Insider radar](finance_lab/insiders.py) | Search for CIK 39368. See how seven purchases split across five buyers and open their filings. | SEC Form 4 purchases from 2026 Q3 |
| [Transfer rings](finance_lab/rings.py) | Inspect account B32 and reconcile each step. Try K13 to see an active account without a qualifying loop. | A synthetic ledger, chronological paths and a GraphSAGE baseline |
| [Earnings calls](finance_lab/calls.py) | Review missed predictions and the event with missing prices. Move the threshold and compare the rule with a constant prediction. | 15 real paired recordings and 14 matched next-session market outcomes |

## Run locally

Use [uv](https://docs.astral.sh/uv/) with Python 3.11. Clone the repository once and enter the project directory.

```sh
git clone https://github.com/sashwattrital01-lgtm/finance-lab.git
cd finance-lab
```

On Windows, run the examples or launch the dashboard in PowerShell.

```powershell
.\run.ps1 demo
.\run.ps1 app
```

The first command exercises all five examples in the terminal. The second opens the dashboard on localhost. On other platforms or without PowerShell, use the equivalent commands below.

```sh
uv sync --locked --python 3.11
uv run --locked streamlit run app.py --server.address=127.0.0.1
```

### Run projects individually

Each command prints JSON. The examples need no account, database, model server or API key. Use `--help` on a subcommand to see live and file options.

```sh
uv run finance-lab debate TSLA
uv run finance-lab inflation
uv run finance-lab insiders --as-of 2026-09-30 --buyers 3 --days 14
uv run finance-lab rings --hours 2
uv run finance-lab calls --threshold 50
```

In the dashboard, the ticker in a filing link opens the same company for another reader. Receipt edits and key filter settings stay in the current session when you switch pages. Use the reset controls to return to defaults. Export JSON to keep the evidence for a result. Uploaded files are processed by the local app and are excluded from the repository.

## Bring your own inputs

### 1. Debate a filing

The two advocates receive the same facts independently. The judge receives both cases. Each case supplies a supporting fact and a different counterpoint. The program verifies the IDs against the filing. A model can still draw a weak inference. Use **Financial checks** for margins and free cash flow, then **Source facts** for the underlying SEC concepts. The JSON includes the inputs to each calculation.

Start a local Ollama instance with the model you intend to use. To rerun saved facts or look up another issuer, use the examples below. Set `SEC_USER_AGENT` to your research name and genuine contact email before any live SEC call. The filing selector supports US GAAP annual 10-K filers with comparable annual USD facts.

```sh
uv run finance-lab debate AAPL --provider ollama --model gemma4:12b
uv run finance-lab debate AMD --edgar --as-of 2026-09-30 --provider ollama --model llama3.2:3b
```

For Claude, install the `providers` extra and set `ANTHROPIC_API_KEY` in your shell. Pick your available model via `--model` or `ANTHROPIC_MODEL`. Choosing `--provider claude` sends public financial facts and the resulting arguments to that provider and may incur charges. Never put credentials in the repository. Price context in the dashboard is a separate, optional Yahoo Finance lookup.

### 2. Compare grocery receipts

The example images are [the earlier basket](finance_lab/data/before.png) and [the later basket](finance_lab/data/after.png). Open **Edit receipts or scan images** to enter one product per line, such as `RICE 2LB 4.50` or `APPLES LB 3 x 1.89`. For text files, use a `.txt` extension. A quantity is the number of units bought at the quoted unit price.

By default, labels and package sizes must match. To compare `COFFEE 12OZ 8.00` with `COFFEE 10OZ 8.00`, turn on **Adjust for package size** or add `--adjust-sizes` to the CLI. The second bag costs USD 9.60 per 12 oz, a 20% increase for that product. Review each conversion and any excluded lines.

```sh
uv run --extra ocr finance-lab setup-ocr
uv run --extra ocr finance-lab inflation --before finance_lab/data/before.png --after finance_lab/data/after.png --start 2024-09 --end 2025-09
```

The setup command downloads and verifies the English Tesseract dictionary. A system Tesseract CLI with English data also works without that step. Some platforms require native Tesseract build libraries for the Python binding. Inspect OCR, totals and unmatched products before using a comparison. Add `--bls` to fetch an updated grocery index. This version handles US-dollar grocery prices and does not infer coupons or currency conversions.

### 3. Screen recent disclosures

For an offline search, run `uv run finance-lab insiders --search 39368 --sort value`. Search accepts a company name, ticker or CIK. Sorting options are `recent`, `value` and `buyers`. The dashboard can export one alert with a buyer breakdown or all matching alerts with their underlying trades.

```sh
uv run finance-lab insiders --cik 39368 --as-of 2026-09-30 --days 14
uv run finance-lab insiders --quarter 2026q2 --quarter 2026q3 --days 14 --new sqlite
```

The first command uses the issuer’s SEC recent submissions list and original XML documents. Omit `--as-of` for the current date. The recent feed is bounded to 50 original filings per lookup. A historical range may age out. The second command loads adjacent releases to include purchases near a quarter boundary. Both require `SEC_USER_AGENT`. On each invocation, `--new sqlite` persists alert identities in `.local/alerts.sqlite` and prints unseen alerts only. For PostgreSQL use `--new postgres` with `DATABASE_URL` and the `providers` extra. This creates the `radar_alerts` table if needed. There is no polling service or outbound messaging.

### 4. Review a transfer network

Use the [example ledger](finance_lab/data/transfers.json) as the JSON schema. Each entry needs a unique `id`, pseudonymous `source` and `target`, an ISO timestamp with a timezone, and positive `usd` with at most two decimal places. Do not use identifiable customer records. The network explorer does not need a database.

```sh
uv run finance-lab rings --input finance_lab/data/transfers.json --account B32 --max-hops 5 --retention 0.85
uv run --extra models python -m scripts.train_graph
```

The account filter limits the returned paths. The CLI traces the largest matching path. In the dashboard, choose any matching path to export its exact transfer IDs, elapsed minutes and amount changes. The model always scores the full ledger.

The training command replaces the saved synthetic weights. For explicit Neo4j writes, configure `NEO4J_URI`, `NEO4J_USER` and `NEO4J_PASSWORD` and run `uv run --extra providers finance-lab rings --neo4j-case demo01`. This merges case-specific `LabAccount` nodes and `LAB_TRANSFER` edges. Use a fresh case ID for a revised ledger. Model ranks and closed payment paths are review aids. Neither establishes wrongdoing.

### 5. Compare earnings-call clips

The historical study shows results for above-threshold and at-or-below-threshold calls separately. The benchmark is the more accurate of always predicting outperformance or always predicting underperformance, chosen in hindsight. Explore the sample with `uv run finance-lab calls --threshold 35`.

Use two clips of the same speaker with no music or interruptions, each 3–90 seconds, WAV or FLAC. Use a verified CEO pair for a CEO-specific comparison. The public examples establish same-executive identity within a call only.

```sh
uv run finance-lab calls --prepared remarks.wav --answer answer.wav
uv run --extra models finance-lab calls --prepared remarks.wav --answer answer.wav --transcribe --ticker AMD --date 2019-01-29
```

Supply the actual issuer and call date for your own clips. The second example enables local Whisper transcription, FinBERT sentiment and an optional online price lookup. Initial model setup downloads large weights. The dashboard also accepts a manually corrected answer transcript. The delivery score is a speech measurement with no validated psychological interpretation.

## Verification

```sh
uv run --locked pytest -W error
uv run --locked ruff check .
uv run --locked ruff format --check .
```

For all optional local features use `uv sync --locked --all-extras` and `uv run --all-extras finance-lab setup-ocr`. Three OCR integration tests skip when either the language data or binding is missing. Run `uv run --all-extras pytest -W error` to include them.

See [evidence, methods and limitations](METHODS.md) for source attribution, selection effects, recalculation steps and interpretation. Raw audio, SEC archives, database files, local credentials and caches stay out of Git.
