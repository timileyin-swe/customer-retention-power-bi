# Customer Retention and Revenue

A Power BI report on two years of real sales from a UK online gift retailer. It answers three questions: is revenue growing, which customers are slipping away, and how many new customers come back?

![Overview page of the report](images/overview.png)

## What it found

- **Revenue grew 2.7% in 2011**, comparing the same dates in both years. September to November brought in 39% of the year's revenue.
- **The top fifth of customers bring in 77% of identified revenue.**
- **589 customers are slipping away.** They spent £442k in the last 12 months, and 95 high-value customers account for £197k of that. The report lists them for a win-back campaign.
- **About one in five new customers buys again the next month**, so an early second-order offer is worth testing.
- **Two mistaken orders make up a third of all cancelled value.** Both were cancelled within 16 minutes. Without them the cancellation rate is 2.4%, not 3.6%.

![Retention page: heatmap of customers who bought again](images/retention.png)

See also the [Customers](images/customers.png) and [Products and cancellations](images/products.png) pages.

## Open the report

Download [CustomerRetention.pbix](CustomerRetention.pbix) and open it in [Power BI Desktop](https://www.microsoft.com/power-platform/products/power-bi/desktop), which is free and runs on Windows. The data is already inside.

The same report is also saved as text files, so changes can be reviewed on GitHub. To use that version, open `CustomerRetention.pbip`, set the `DataFolder` parameter to your own `data` folder (ending with a backslash) under **Transform data > Edit parameters**, then refresh. Keep the folder path short, because Power BI can't open very long paths.

## The data

[Online Retail II](https://archive.ics.uci.edu/dataset/502/online+retail+ii) has 1,067,371 invoice lines from 1 December 2009 to 9 December 2011. The raw file needs care:

| Step | Rows | Value |
|---|---:|---:|
| Source workbook | 1,067,371 | £19,287,251 |
| Repeated in both yearly sheets | -22,523 | -£377,488 |
| Exact duplicate lines | -11,812 | -£54,228 |
| Bad debt adjustments | -6 | +£147,614 |
| Zero price (stock corrections and giveaways) | -6,014 | £0 |
| Not products (postage, fees, vouchers, tests) | -5,744 | -£75,749 |
| **Used in the report** | **1,021,272** | **£18,927,399** |

The first row is the easiest to miss. The two yearly sheets both contain 1 to 9 December 2010, so stacking them counts those days twice.

## Data model

A star schema: one sales table and three lookup tables.

```mermaid
erDiagram
    Customers ||--o{ Sales : "Customer ID"
    Products ||--o{ Sales : "Stock Code"
    Dates ||--o{ Sales : "Date"
```

The 19 measures are in [Key Measures.tmdl](CustomerRetention.SemanticModel/definition/tables/Key%20Measures.tmdl). Two are worth a look:

- **Net Revenue Last Year** stops at the last date in the data. December 2011 has only 9 days, so a plain year-on-year comparison would show a fall that didn't happen.
- **Retention Rate** only counts customers who have had time to reach each month. Without that, recent customers drag the average down.

The headline totals, 2011 growth and 12 months of retention rates were calculated separately in Python and match the report.

## Limits

- 14% of revenue has no customer ID. It counts towards revenue but not towards any customer figure.
- The data starts in December 2009, so customers who first bought earlier look new that month. The retention page leaves that month out.
- "Slipping away" means 91 to 180 days since the last purchase. That is a judgement, not something in the data, and a real retailer should set it from its own buying cycle.
- The report shows what happened, not why. The suggested actions are ideas to test.
- The data doesn't say why an order was cancelled. The two huge orders are called mistaken because of their size and how quickly they were reversed.
- Removing exact duplicate lines assumes they are entry errors. Keeping them would add £54k, or 0.3%.

## Rebuild the data

```bash
pip install -r requirements.txt
python scripts/prepare_data.py online_retail_ii.zip data
python -m pytest
```

The prepared files are already in `data/`, so you only need this to check or change the cleaning rules.

## Credits

Data: Chen, D. (2019). *Online Retail II*. UCI Machine Learning Repository. [doi.org/10.24432/C5CG6D](https://doi.org/10.24432/C5CG6D). Licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The files in `data/` are a cleaned and restructured version of it.

Code: MIT licence. Development used AI assistance.
