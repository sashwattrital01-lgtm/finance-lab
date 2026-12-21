# Evidence and interpretation

The five tools answer different questions. All example results describe the bundled snapshots. Updating an input can change them.

## Filing debate

The four [saved financial statements](finance_lab/data/filings.json) were extracted from the [SEC Company Facts API](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) with a cutoff of December 18, 2026. The source document and accession are saved per issuer. The reports cover Apple, Microsoft, NVIDIA and Tesla. Fiscal endpoints differ.

Only original 10-K filings are used. Flow observations must span 350–380 elapsed days. Each metric compares the same concept for two adjacent fiscal years as presented in a single accession. Balance-sheet values are period-end observations. Percentage changes are omitted for nonpositive bases or losses. Standard concepts may miss issuer-specific reporting. Later restatements do not enter earlier snapshots.

Gross, operating and net margins divide the corresponding profit by positive revenue in each period. The change is the later margin minus the earlier margin, in percentage points. Free cash flow here means operating cash flow less purchases of property, plant and equipment. Its change is in USD. The calculation records the two fact IDs from that accession. Missing inputs suppress the measure. For example, the saved NVIDIA filing lacks a comparable capital spending fact, so no free cash flow is shown.

The checked-in case files contain outputs from independent bull, bear and judge calls to `gemma4:12b` through local Ollama. These are model opinions about operations. For example, Tesla’s operating income fell 38.45% while operating cash flow fell 1.18%. The filing supports that contrast. It cannot show how long the decline will last. The model’s qualitative interpretation and the winning label can change between runs. No trading rule is evaluated.

## Basket inflation

US Bureau of Labor Statistics [series CUUR0000SAF11](https://data.bls.gov/timeseries/CUUR0000SAF11) measures US city average CPI-U for food at home, monthly, unadjusted. [BLS API](https://www.bls.gov/developers/api_signature_v2.htm) responses supply the saved 2023–2026 levels. The snapshot contains published monthly observations only. Annual averages and unavailable months are excluded.

For each matched product, divide total spend by units bought in each period to obtain comparable unit prices. Hold every earlier quantity fixed. The index is the later cost of this basket divided by its original cost, minus one. An item contributes its change in cost divided by the original matched cost. Coverage is the share of all parsed earlier spending represented by matched products.

An optional size adjustment matches the same product name with one unambiguous package label in each period. Supported units are grams and kilograms, millilitres and litres, ounces and pounds, and item counts. Each family is independent. For a size change, multiply the later package price by the earlier size divided by the later size. The export keeps the shelf price, conversion factor and equivalent price. Exact matches survive ambiguous groups. Alternative sizes are excluded when multiple labels could qualify. A price per equivalent amount assumes that a fraction of a package can be valued proportionally.

The two fictional examples compare September 2024 with September 2025. Six matched products account for 94.8% of earlier spending. The matched basket rises 5.75%, versus 2.69% for the national index. Coffee contributes the largest increase. Newly purchased mangoes and missing lemons do not enter the index. Coupons, misspelled labels, different stores, quality changes and package substitutions can bias the result. The OCR dependency uses [Tesseract English data](https://github.com/tesseract-ocr/tessdata_fast).

## Insider activity

The [SEC quarterly files](https://www.sec.gov/data-research/sec-markets-data/insider-transactions-data-sets) supply the [2026 Q3 sample](https://www.sec.gov/files/datastandardsinnovation/data/insider-transactions-data-sets/2026q3_form345.zip). The extraction joins submission, reporting owner and non-derivative transaction records by accession. It excludes amendments, multi-owner filings, swaps, derivative positions, grants, sales and rows without a positive price or share count. A title filter selects common or ordinary shares. Stock class wording varies. Code P includes private purchases under the [Form 4 instructions](https://www.sec.gov/files/form4.pdf).

The default alert uses three distinct officer or director CIKs for the same issuer CIK, a 14-calendar-day window and no dollar minimum. Each disclosure date uses only purchases already filed with a trade date in that inclusive window. The original alert freezes its evidence. A new alert must be at least one window later. The method uses calendar dates without intraday execution assumptions. Short input windows can miss earlier trades. Original filings may later be corrected. The SQLite and PostgreSQL keys include issuer, date and rule settings.

The quarter contains 2,447 eligible transactions across 642 issuers. There are 110 default alerts across 100 issuers. A check of seven FUL transactions disclosed through September 30 found five distinct buyers in both sources. The original XML totals USD 499,067.96 and the quarterly file totals USD 499,074.67. Rounding three unit prices to cents accounts for the USD 6.71 difference. The app keeps each source’s precision. A purchase alone does not explain an insider’s motive.

Issuer search and sort apply after the alert rules. Within a selected alert, the buyer’s share is the sum of that owner’s reported transaction values divided by the frozen total. Multiple purchases by one owner contribute to the dollar total but count as a single buyer.

## Transfer networks

Each directed edge retains an identifier, UTC timestamp and integer cents. The NetworkX search requires at least three different accounts, strictly increasing timestamps, no increase at any hop, a return to the origin, and a minimum retained fraction of the first payment. The default window is 24 hours, at most five transfers and at least 85% returned. A work limit stops very dense searches with an explicit error. Overlapping paths can reuse payments. Splits, mergers, currency changes and simultaneous timestamps can hide real flows.

The fictional ledger contains 21 transfers across 20 accounts. Two paths pass the default checks. A third directed cycle has incompatible times. Another returns too little. The separate [training script](scripts/train_graph.py) uses PyTorch Geometric GraphSAGE with degree, turnover balance, time span and volume features. It trains on 48 synthetic graphs and evaluates on 16 different random seeds from the same simulator. The exported mean-aggregation computation is checked against PyTorch on another seed.

Each path is reconstructed by source, destination and transfer ID so parallel payments remain distinct. Elapsed time starts at the first transfer. The difference from the previous payment is measured in cents and then reported in dollars. The sum of those differences equals the first amount less the returned amount. The ledger alone cannot distinguish fees, retained funds or unrelated payments.

Synthetic average precision is about 0.91 at 18.3% seeded prevalence. This measures recovery of the simulation rules alone. For instance, the model ranks K13 highly despite the lack of a chronological loop. The model sees aggregated account features, while the path search checks each transfer. A labeled independent financial institution sample would be needed to assess operational performance.

## Earnings calls

The study uses 15 events from [EarningsCallVoice Core-100](https://huggingface.co/datasets/gmarti/EarningsCallVoice/tree/60ac0e1227b8124529439bac982e0779b5af4806), derived from [FinCall-Surprise](https://github.com/Tizzzzy/FinCall-Surprise). The [calendar](finance_lab/data/calendar.json) maps selected early 2019 recordings to company events, with a date source per row. Call IDs were matched to issuer and period in the upstream transcripts. These are selected examples with identifiable events, so selection effects remain. Speaker identity is verified within each pair. Executive names and roles are not inferred. This is not a CEO-only sample.

[Attribution notice](finance_lab/data/NOTICE-EarningsCallVoice.txt) and [Apache 2.0 license](finance_lab/data/LICENSE-EarningsCallVoice.txt) apply to the source corpus. The included [derived records](finance_lab/data/calls.json) add acoustic features, sentiment and market deltas. They exclude raw recordings and verbatim transcripts.

Librosa resamples to 16 kHz and estimates pitch via YIN. Active frames use a threshold of 28 dB below the 95th percentile of frame RMS. Interior pauses of at least 200 ms count toward pause share. Low-energy frames and pitch estimates near the search limits are omitted from pitch summaries. We compare the answer with the same speaker’s prepared remarks.

- Median pitch change is measured in semitones and divided by four.
- The change in interquartile pitch range is measured in semitones and divided by four.
- The change in pause share is measured in percentage points and divided by fifteen.

Clip each change to the interval from −1 to 1. Add 50 times the average to a baseline of 50. The weights and scales are illustrative assumptions. Microphones, conversational style, interruptions and the choice of clips can all move the score. [FinBERT](https://huggingface.co/ProsusAI/finbert) scores answer language independently using supplied transcripts for the historical set. [Faster Whisper](https://github.com/SYSTRAN/faster-whisper) is available for user audio.

The market comparison uses [yfinance adjusted closes](https://ranaroussi.github.io/yfinance/reference/api/yfinance.Ticker.history.html) on the call date and the next SPY session. Subtract the SPY percentage return from the stock return. If either close is missing, omit that event from directional accuracy. AES had no matched price pair. The exact intraday timing of a call can differ from the close, so this is a descriptive comparison without an assumed fill price.

The fixed rule expects a negative excess return above 50 and a positive return otherwise. It matches 9 of 14 outcomes against 8 of 14 for always predicting outperformance. Only one event exceeds the threshold. This offers too little evidence to claim predictive power. Threshold exploration on these same observations is in-sample.

At any selected cutoff, equality predicts outperformance. A return exactly equal to SPY counts as a miss for either direction. The comparison uses the better of the two constant directions on that same priced sample, chosen in hindsight. Empty groups have no mean return. An event with missing prices retains its acoustic measurements and is excluded from both accuracy denominators and the flagged count.

## Recreate the data

Run from the repository root. Public lookups require network access. Set `SEC_USER_AGENT` before requesting SEC data. The filing refresh also uses a running Ollama model. Check revised evidence against the original filing before accepting any generated debate.

```sh
uv run python -m scripts.build_data filings
uv run python -m scripts.build_data cpi
uv run python -m scripts.build_data purchases
uv run --extra models python -m scripts.build_calls --finbert
uv run --extra models python -m scripts.train_graph
```

The first four commands write to `.local/refresh`. The last command regenerates the bundled graph weights. The call builder checks the source hashes for each audio clip and caches downloads under `.cache`. Price providers can revise availability. Review the refresh before replacing a verified snapshot.
