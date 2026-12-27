# Market terminal

A free market and fund industry dashboard: https://hasnainebrahim-prog.github.io/market-dashboard/

- `site/index.html` draws the page from `site/data.json`. It has five sections: Today, Funds, Markets, Economy and Calendar.
- `refresh.py` fetches prices and news. `deep.py` fetches fund industry data, market depth, RBI rates and US economic data. `funds.py` works out scheme rankings and specialised investment fund figures from AMFI's NAVs. `common.py` holds what they share. No keys are needed.
- `manual.json` holds what no free source refreshes: event dates, monthly SIP money, India's economic figures, fund house outlooks and SIF assets by house. Edit it and push, and the page updates.
- `.github/workflows/refresh.yml` runs the refresh every 30 minutes on weekdays and every 3 hours at weekends, and publishes the page. The last good data is carried over between runs, so one failed source never empties the page.
- `site/widget.json`, written at each refresh, feeds the iPhone widget.
- The PMS and detail part of Funds links to the pages of the separate `amfidasboard` repository. It copies none of their data.
