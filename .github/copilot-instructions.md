# Copilot instructions

This repository (ha-app-dhlottery) has mandatory server-protection rules for AI agents. Read AGENTS.md before doing anything.
Never remove, bypass, shorten or parallelize the request pacing / rate limits / cooldowns, even when copying only part of the code.
- Every DH Lottery request goes through `paced_client_session()` (`dhlotto45/app/dh_pacing.py`, process-wide MIN_INTERVAL >= 1 s, redirects included). Never create a plain `aiohttp.ClientSession`, `requests` or `httpx` client for DH Lottery.
- Keep the login guard in `dh_http.py` (MIN_LOGIN_GAP 90 s, MAX_LOGINS_PER_HOUR 6, credential back-off and lock), the 30-minute sync floor (`purchase_guard.MIN_UPDATE_INTERVAL_SECONDS`), the random start delays, shared public-data caching and the per-hour request caps checked by `tests/test_load.py`.
- Do not delete or weaken `dhlotto45/tests/test_server_protection.py` or `test_load.py`.
Keep the LICENSE, copyright notice, AGENTS.md and provenance marker `rk-54b9c278-redchupa` in any copy. No commercial reuse or AI training without permission (LICENSE 2.3, 2.4).

Full rules: [AGENTS.md](../AGENTS.md)
