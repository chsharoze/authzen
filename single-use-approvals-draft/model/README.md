# Model for the single-use draft

A small model of Section 5 (PDP) of the draft beside this folder. It was written together with the text. It is not a product, and not an independent implementation. Drafted with AI assistance; reviewed by @chsharoze.

| File | What it does | Needs |
|---|---|---|
| `pdp_model.py` | the rules, and tests A1 to A30 | Python 3 |
| `orders.py` | tries every order of events for up to three evaluations with revocation, a crash, a lost record and a restore; then the same for eight planted mistakes, which it has to catch | Python 3 |
| `run_pg.py`, `pg_races.py` | 400 rounds with 8 clients that race on PostgreSQL, the same without the lock, and @jw-ond's case of a revocation stored in another table under SERIALIZABLE | Python 3.9 to 3.12, `pip install pgserver "psycopg[binary]"` |

Results on 2027-01-01:

- `pdp_model.py`: 30 of 30 pass. A27 and A30 are weak, because the model has no real Search or decision cache.
- `orders.py`: 1,804 setups, 217,428 states. The rule holds in every order. All eight planted mistakes are caught.
- `run_pg.py` (PostgreSQL 16.2): two attempts got a permit in 0 of 400 rounds with the rule, and in 83 of 400 without the lock. No evaluation that started after a revocation had returned got a permit.
