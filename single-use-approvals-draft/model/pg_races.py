"""Real races against PostgreSQL. Black-box checks from the clients' side.
Env PG = connection string. Run: python3 pg_races.py"""
import os, random, threading, time, sys, psycopg
PG = os.environ["PG"]; ROUNDS, WORKERS = 400, 8

def setup():
    with psycopg.connect(PG, autocommit=True) as c:
        c.execute("drop table if exists approval, revocation, used")
        c.execute("create table approval(id int primary key, status text not null, winner text)")
        c.execute("create table revocation(id int primary key)"); c.execute("create table used(id int primary key, winner text)")

def step(c, aid, me):
    """the rule: status and use in one record, one locked step"""
    with c.transaction():
        st, win = c.execute("select status, winner from approval where id=%s for update", (aid,)).fetchone()
        if st != "valid": return "approval_expired"
        if win is None: c.execute("update approval set winner=%s where id=%s", (me, aid)); return "permit"
        return "permit" if win == me else "approval_consumed"

def broken_step(c, aid, me):
    """planted mistake: reads first, writes later, no lock"""
    st, win = c.execute("select status, winner from approval where id=%s", (aid,)).fetchone()
    if st != "valid": return "approval_expired"
    if win is None: c.execute("update approval set winner=%s where id=%s", (me, aid)); return "permit"
    return "permit" if win == me else "approval_consumed"

def races(step, name, base=0):
    conns = [psycopg.connect(PG, autocommit=True) for _ in range(WORKERS + 1)]
    two = late = none = permits = 0; rnd = random.Random(7)
    for i in range(ROUNDS):
        i += base; conns[0].execute("insert into approval values(%s,'valid',null)", (i,))
        out, t_rev, b = [], [None], threading.Barrier(WORKERS + 1); revoke = rnd.random() < .7
        def ev(k):
            me = f"t{k % 3}"; b.wait(); time.sleep(rnd.random() * .004)
            for _ in range(2):
                t = time.monotonic(); out.append((t, me, step(conns[k], i, me)))
        def rv():
            b.wait(); time.sleep(rnd.random() * .004)
            if revoke: conns[-1].execute("update approval set status='revoked' where id=%s", (i,)); t_rev[0] = time.monotonic()
        th = [threading.Thread(target=ev, args=(k,)) for k in range(WORKERS)] + [threading.Thread(target=rv)]
        [x.start() for x in th]; [x.join() for x in th]
        won = {m for _, m, r in out if r == "permit"}; permits += sum(r == "permit" for *_, r in out)
        two += len(won) > 1; none += not won
        late += sum(1 for t, _, r in out if r == "permit" and t_rev[0] and t > t_rev[0])
    print(f"{name}: rounds={ROUNDS} evaluations={ROUNDS*WORKERS*2} permits={permits} rounds_without_permit={none} two_attempts_permitted={two} permits_started_after_revocation={late}")
    return permits > 0, two, late

def serializable_is_not_enough():
    """@jw-ond's case: revocation in another table, SERIALIZABLE, no lock"""
    a, b = psycopg.connect(PG), psycopg.connect(PG)
    for c in (a, b): c.isolation_level = psycopg.IsolationLevel.SERIALIZABLE
    a.execute("select 1 from revocation where id=1").fetchone(); b.execute("insert into revocation values(1)"); b.commit()
    try: a.execute("insert into used values(1,'t1')"); a.commit(); r = "permit after a committed revocation"
    except psycopg.errors.SerializationFailure: r = "refused by the database"
    print("serializable, revocation stored elsewhere:", r); return r.startswith("permit")

def waiting_revocation():
    a, b = psycopg.connect(PG), psycopg.connect(PG, autocommit=True)
    b.execute("insert into approval values(-1,'valid',null)")
    a.execute("select * from approval where id=-1 for update"); done = []
    th = threading.Thread(target=lambda: (b.execute("update approval set status='revoked' where id=-1"), done.append(1))); th.start(); time.sleep(.2)
    waited = not done; a.execute("update approval set winner='t1' where id=-1"); a.commit(); th.join()
    a.autocommit = True; r = step(a, -1, "t1"); print("A8 on Postgres: revocation waited =", waited, "| next repeat =", r); return waited and r == "approval_expired"

def killed_before_commit():
    a, b = psycopg.connect(PG), psycopg.connect(PG, autocommit=True)
    b.execute("insert into approval values(-2,'valid',null)"); pid = a.info.backend_pid
    a.execute("select * from approval where id=-2 for update"); a.execute("update approval set winner='t1' where id=-2")
    b.execute("select pg_terminate_backend(%s)", (pid,)); time.sleep(.2)
    r = step(b, -2, "t2"); print("killed before commit, other attempt:", r); return r == "permit"

setup(); good = races(step, "the rule"); bad = races(broken_step, "planted mistake, no lock", 10000)
ok = [good == (True, 0, 0), bad[1] > 0, serializable_is_not_enough(), waiting_revocation(), killed_before_commit()]
print("result:", "all as expected" if all(ok) else f"PROBLEM {ok}"); sys.exit(not all(ok))
