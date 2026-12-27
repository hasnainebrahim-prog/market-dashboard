# Market terminal

A free market and fund industry dashboard: https://hasnainebrahim-prog.github.io/market-dashboard/

- `site/index.html` draws the page from `site/data.json`. It has five sections: Today, Funds, Markets, Economy and Calendar.
- `refresh.py` fetches prices and news. `deep.py` fetches fund industry data, market depth, RBI rates and US economic data. `funds.py` works out scheme rankings and specialised investment fund figures from AMFI's NAVs. `common.py` holds what they share. No keys are needed.
- `liquidity.py` reads RBI's press releases: daily system liquidity, repo and reverse repo auctions (VRR, VRRR), bond sales and purchases (OMO) and dollar swaps. `notices.py` lists scheme changes that fund houses announce in addenda, from Value Research's notes. Both fill in older items over several runs.
- `auto.py` fetches central bank rates and meeting dates, India's inflation and output, SIP money, and economy figures stated in newspaper headlines. It also checks how old every part of the page is; the results are on the page under "How current is the data?".
- `manual.json` holds what no free source refreshes: fund house outlooks, SIF assets by house, and a few event dates. It also keeps fallback figures. A newer figure read automatically wins. Edit it and push, and the page updates.
- `.github/workflows/refresh.yml` runs the refresh every 15 minutes on weekdays and every hour at weekends (GitHub may start a run late or skip one), and publishes the page. The last good data is carried over between runs, so one failed source never empties the page.
- `site/widget.json`, written at each refresh, feeds the iPhone widget.
- The PMS and detail part of Funds links to the pages of the separate `amfidasboard` repository. It copies none of their data.
