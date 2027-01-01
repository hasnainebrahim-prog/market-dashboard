# Market terminal

A free market and fund industry dashboard: https://hasnainebrahim-prog.github.io/market-dashboard/

- `site/index.html` draws the page from `site/data.json`. It has five sections: Today, Funds, Markets, Economy and Calendar.
- `refresh.py` fetches prices and news. `deep.py` fetches fund industry data, market depth, RBI rates and US economic data. `funds.py` works out scheme rankings and specialised investment fund figures from AMFI's NAVs. `arb.py` works out arbitrage spreads from NSE's daily futures and share files. `common.py` holds what they share. No keys are needed.
- `schemes.py` reads two AMFI files: average assets of every scheme each quarter, and the daily expense ratios of the whole industry (one spreadsheet a month). It joins them by scheme name into `site/funds.json`, which feeds Compare, Costs, the page of each fund and the search. A new quarter counts only once nearly all houses have filed.
- `liquidity.py` reads RBI's press releases: daily system liquidity, repo and reverse repo auctions (VRR, VRRR), bond sales and purchases (OMO) and dollar swaps. `notices.py` lists scheme changes that fund houses announce in addenda, from Value Research's notes. Both fill in older items over several runs.
- `auto.py` fetches central bank rates and meeting dates, India's inflation and output, SIP money, and economy figures stated in newspaper headlines. It also checks how old every part of the page is; the results are on the page under "How current is the data?".
- `manual.json` holds what no free source refreshes: fund house outlooks, SIF assets by house, and a few event dates. It also keeps fallback figures. A newer figure read automatically wins. Edit it and push, and the page updates.
- `.github/workflows/refresh.yml` runs the refresh every 15 minutes on weekdays and every hour at weekends (GitHub may start a run late or skip one), and publishes the page. The last good data is carried over between runs, so one failed source never empties the page.
- `site/widget.json`, written at each refresh, feeds the iPhone widget.
- The PMS and detail part of Funds links to the pages of the separate `amfidasboard` repository. It copies none of their data.

## How the worked-out figures are made

- Rolling returns: month-end NAVs from AMFI for ten years, regular plan, growth. Returns over 1, 3 and 5 years ending in each of the last 61 months. A fund needs 24 readings. The order is the average lead over the category's middle fund in the same periods.
- Arbitrage spread: the day's average futures price against the day's average share price for each stock, weighted by the value of open positions. Only stocks whose future costs more count. Checked on 27 December 2026: open interest, rollovers and the market's move matched a fund house's published expiry figures for August and September, and the yearly roll spread was within 0.7 of a point in each of 11 months.
- Commission paid to distributors (Funds > Commission) is typed into `manual.json` → `commission` once a year, when each house publishes its file (about August to November). Add up all rows of the file, check that A + B = the total on each row, and compare the sums with press totals. ICICI Prudential marks its own group as “Sponsor” and “Group Company”, not “Yes”. Kotak's site refuses automatic readers, so its file has to be downloaded by hand. UTI's was not found. The expense ratios beside it are AMFI's for the same year.
- GIFT City funds (`gift.py`, twice a day): GLEIF's open register of legal entities (CC0) for each fund's IFSCA registration number, set-up date and manager; giftcityfunds.in's CSV (free to use with a link) for retail terms. `manual.json` → `gift` holds IFSCA's quarterly totals, offer dates and fund sizes. Update the totals when IFSCA's bulletin comes out, about two months after each quarter. Funds without an LEI are missing.
- SIF launches: dates from AMFI's scheme summary documents (`SSD_S-<number>.pdf`), and from SIF360 where AMFI has none. Amounts from AMFI's monthly report.

- Expense ratios: AMFI's base ratio, without brokerage and taxes. A change is listed from 0.05 points, first against last figure of the last 100 days. "Regular minus direct" is the gap between the two plans' base ratios.
- RBI moved to a new website on 1 January 2027. Everything here reads its classic site, `web.rbi.org.in`. If RBI closes that, `deep.py` (`rbi`), `liquidity.py` and the RBI feed in `refresh.py` need the new site's pages.

## Page addresses

`#amc/compare/<fund house>` compares a house with its rivals. `#fund/<fund name>` opens one fund.

## Refresh times

`next.yml` starts a refresh every 15 minutes on weekdays and hourly at weekends, because the timer in `refresh.yml` often starts hours late. It needs a 15-minute wait timer on the environment `every-15-minutes`. Without the timer it stops after one step. To pause it, disable the workflow "Start the next refresh" on the Actions tab.
