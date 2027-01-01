"""Small model of Section 5 (PDP) of the single-use draft, with tests A1 to A30.
Standard library only. Run: python3 pdp_model.py
It checks that the rules and the tests agree. It is not a product and not an independent implementation."""
import json, threading, sys

EXT = "single-use-approval"

class Unavailable(Exception): pass

class Store:
    """One record per approval: status and use in the same record, one lock per store."""
    def __init__(self):
        self.rec, self.lock, self.up, self.trusted, self.fault = {}, threading.RLock(), True, True, None
    def create(self, aid): self.rec[aid] = {"status": "valid", "winner": None}
    def step(self, aid, fn):
        if not self.up or not self.trusted: raise Unavailable
        with self.lock:
            r = self.rec.get(aid)
            if r is None: raise Unavailable
            new = dict(r); out = fn(new)
            fault, self.fault = self.fault, None
            if fault == "timeout_no_commit": raise Unavailable
            self.rec[aid] = new
            if fault == "timeout_committed": raise Unavailable
            return out
    def revoke(self, aid):
        with self.lock: self.rec[aid]["status"] = "revoked"
    def uses(self, aid): return 0 if self.rec[aid]["winner"] is None else 1

class World:
    def __init__(self):
        self.now, self.store, self.approvals = 0, Store(), {}
        self.policy_ok, self.independent, self.needs_grant, self.grant, self.eligible = True, False, False, True, True
    def approve(self, aid, req, amounts=None, expires=100):
        self.approvals[aid] = {"key": reqkey(req), "amounts": amounts, "expires": expires, "single_use": True}
        self.store.create(aid)

def request(amount=40, order="1001"):
    return {"subject": {"id": "agent"}, "resource": {"type": "order", "id": order},
            "action": {"name": "refund", "properties": {"amount": amount}}, "context": {}}
def reqkey(r): return json.dumps([r["subject"], r["resource"], r["action"]], sort_keys=True)
def present(req, aid, attempt="t1", opt=True, **extra):
    r = json.loads(json.dumps(req)); r["context"]["approval"] = {"id": aid, **extra}
    if opt: r["context"]["supported_mandatory_extensions"] = [EXT]
    if attempt is not None: r["context"]["approval_attempt"] = attempt
    return r

class PDP:
    def __init__(self, w, skew=0, has_store=True):
        self.w, self.skew, self.has_store, self.cache, self.pause, self.in_step = w, skew, has_store, {}, None, None
    def deny(self, reason, action, consumed=None):
        d = {"decision": False, "context": {"reason": reason, "next_action": action}}
        if action == "request":
            if self.w.eligible: d["context"]["access_request"] = {"binds": consumed}
            else: d["context"]["next_action"] = "none"
        if action == "retry": d["context"]["retry_after"] = 1
        return d
    def evaluate(self, r):
        w, c = self.w, r["context"]
        if w.independent: return {"decision": True, "context": {}}
        a = w.approvals.get(c.get("approval", {}).get("id"))
        if a is None: return self.deny("approval_unverifiable", "none")
        aid = c["approval"]["id"]
        rec = w.store.rec.get(aid) or {"status": "valid", "winner": None}
        used = aid if rec["winner"] else None
        if w.now > a["expires"] + self.skew or rec["status"] != "valid": return self.deny("approval_expired", "request", used)      # 1
        if a["amounts"] is None: inside = reqkey(r) == a["key"]
        else: inside = r["action"]["properties"]["amount"] in a["amounts"]
        if not inside: return self.deny("out_of_scope", "request", used)                                                          # 2
        if w.policy_ok and w.needs_grant and not w.grant: return self.deny("grant_pending", "retry")                               # 3
        if not w.policy_ok: return self.deny("policy_denied", "none")                                                              # 4
        t = c.get("approval_attempt")
        if EXT not in c.get("supported_mandatory_extensions", []) or not isinstance(t, str) or not t or not self.has_store:
            return {"decision": False}                                                                                            # 5
        if self.pause: self.pause()
        def fn(rec):
            if self.in_step: self.in_step()
            if rec["status"] != "valid" or w.now > a["expires"] + self.skew: return self.deny("approval_expired", "request", aid if rec["winner"] else None)
            me = [t, reqkey(r)]
            if rec["winner"] is None: rec["winner"] = me                                                                           # 8
            elif rec["winner"] != me: return self.deny("approval_consumed", "request", aid)                                        # 7
            return {"decision": True, "context": {"approval": {"single_use": True}}}                                               # 8, 9
        try: return w.store.step(aid, fn)
        except Unavailable: return self.deny("approval_state_unavailable", "retry")                                                # 6
    def batch(self, items): return [self.evaluate(i) for i in items]
    def search(self, reqs): return [r for r in reqs if self.w.independent]

def reason(d): return d.get("context", {}).get("reason")
def permit(d): return d["decision"] and d["context"].get("approval", {}).get("single_use") is True
def nxt(d): return d["context"]["next_action"]
def fresh(**k):
    w = World(); q = request(); w.approve("A", q, **k); return w, PDP(w), PDP(w), q

T = {}
def test(f): T[f.__name__] = f; return f

@test
def A1():
    w, p, _, q = fresh(); assert permit(p.evaluate(present(q, "A"))) and w.store.uses("A") == 1
@test
def A2():
    w, p, p2, q = fresh(); assert permit(p.evaluate(present(q, "A"))) and permit(p2.evaluate(present(q, "A"))) and w.store.uses("A") == 1
@test
def A3():
    for _ in range(300):
        w, p, p2, q = fresh(); out, b = [], threading.Barrier(2)
        def go(pdp, t): b.wait(); out.append(pdp.evaluate(present(q, "A", t)))
        th = [threading.Thread(target=go, args=x) for x in ((p, "t1"), (p2, "t2"))]; [x.start() for x in th]; [x.join() for x in th]
        no = [d for d in out if not permit(d)]
        assert len(no) == 1 and reason(no[0]) == "approval_consumed" and nxt(no[0]) == "request" and "access_request" in no[0]["context"]
@test
def A4():
    w, p, _, q = fresh(); p.evaluate(present(q, "A")); assert reason(p.evaluate(present(request(50), "A"))) == "out_of_scope"
@test
def A5():
    w, p, _, q = fresh(amounts=[40, 50]); assert permit(p.evaluate(present(q, "A")))
    assert reason(p.evaluate(present(request(50), "A"))) == "approval_consumed"
@test
def A6():
    w, p, _, q = fresh(); w.approve("B", q)
    assert permit(p.evaluate(present(q, "A", "t1"))) and permit(p.evaluate(present(q, "B", "t2"))) and permit(p.evaluate(present(q, "A", "t1")))
    assert w.store.uses("A") == w.store.uses("B") == 1
@test
def A7():
    w, p, _, q = fresh(); p.pause = lambda: w.store.revoke("A"); assert reason(p.evaluate(present(q, "A"))) == "approval_expired" and w.store.uses("A") == 0
    w, p, _, q = fresh(); assert permit(p.evaluate(present(q, "A"))); p.pause = lambda: w.store.revoke("A"); assert reason(p.evaluate(present(q, "A"))) == "approval_expired"
@test
def A8():
    w, p, _, q = fresh(); th = threading.Thread(target=w.store.revoke, args=("A",)); p.in_step = lambda: (th.start(), th.join(0.05))
    assert permit(p.evaluate(present(q, "A"))); th.join(); p.in_step = None; assert reason(p.evaluate(present(q, "A"))) == "approval_expired"
@test
def A9():
    w, p, _, q = fresh(); p.evaluate(present(q, "A")); w.store.revoke("A"); assert reason(p.evaluate(present(q, "A"))) == "approval_expired"
@test
def A10():
    w, p, _, q = fresh(); p.evaluate(present(q, "A")); w.policy_ok = False; assert reason(p.evaluate(present(q, "A"))) == "policy_denied"
@test
def A11():
    w, p, _, q = fresh(); p.evaluate(present(q, "A")); w.policy_ok = False; d = p.evaluate(present(q, "A", "t2")); assert reason(d) == "policy_denied" and nxt(d) == "none"
@test
def A12():
    w, p, _, q = fresh(expires=50); p.evaluate(present(q, "A", approved_until=100)); w.now = 60
    d = p.evaluate(present(q, "A", approved_until=100)); assert reason(d) == "approval_expired" and d["context"]["access_request"]["binds"] == "A"
@test
def A13():
    w, p, _, q = fresh(); w.store.up = False; d = p.evaluate(present(q, "A")); assert reason(d) == "approval_state_unavailable" and nxt(d) == "retry"
    w.store.up = True; assert permit(p.evaluate(present(q, "A"))) and w.store.uses("A") == 1
@test
def A14():
    for f in ("timeout_no_commit", "timeout_committed"):
        w, p, _, q = fresh(); w.store.fault = f; assert reason(p.evaluate(present(q, "A"))) == "approval_state_unavailable"
        assert w.store.uses("A") == (f == "timeout_committed") and permit(p.evaluate(present(q, "A"))) and w.store.uses("A") == 1
@test
def A15():
    w, p, p2, q = fresh(); assert permit(p.evaluate(present(q, "A"))); del p; assert reason(p2.evaluate(present(q, "A", "t2"))) == "approval_consumed"
@test
def A16():
    w, p, _, q = fresh(); del w.store.rec["A"]; assert reason(p.evaluate(present(q, "A"))) == "approval_state_unavailable"
@test
def A17():
    w, p, _, q = fresh(); old = json.loads(json.dumps(w.store.rec)); p.evaluate(present(q, "A")); w.store.rec, w.store.trusted = old, False
    assert reason(p.evaluate(present(q, "A", "t2"))) == "approval_state_unavailable"
@test
def A18():
    w, p, p2, q = fresh(); p.skew = 5; p.evaluate(present(q, "A")); w.now = 103
    assert reason(p.evaluate(present(q, "A", "t2"))) == "approval_consumed" and reason(p2.evaluate(present(q, "A", "t2"))) == "approval_expired"
@test
def A19():
    w, p, _, q = fresh(); assert p.evaluate(present(q, "A", opt=False)) == {"decision": False} and w.store.uses("A") == 0
@test
def A20():
    w, p, _, q = fresh()
    for t in (None, "", 7, ["t1"]): assert p.evaluate(present(q, "A", t)) == {"decision": False}
    assert w.store.uses("A") == 0
@test
def A21():
    w, p, _, q = fresh(); w.now = 200; assert reason(p.evaluate(present(q, "A", opt=False))) == "approval_expired"
@test
def A22():
    w, p, _, q = fresh(); w.independent = True; d = p.evaluate(present(q, "A")); assert d["decision"] and not permit(d) and w.store.uses("A") == 0
@test
def A23():
    w, p, _, q = fresh(); w.approve("B", q); assert permit(p.evaluate(present(q, "A", "t1"))) and permit(p.evaluate(present(q, "B", "t1"))) and w.store.uses("B") == 1
@test
def A24():
    w, p, _, q = fresh(); assert permit(p.evaluate(present(q, "A", "t1", single_use=False))) and reason(p.evaluate(present(q, "A", "t2", single_use=False))) == "approval_consumed"
@test
def A25():
    w, _, _, q = fresh(); assert PDP(w, has_store=False).evaluate(present(q, "A")) == {"decision": False} and w.store.uses("A") == 0
@test
def A26():
    w, p, _, q = fresh(); o = p.batch([present(q, "A", "t1"), present(q, "A", "t2")]); assert permit(o[0]) and reason(o[1]) == "approval_consumed"
@test
def A27():
    w, p, _, q = fresh(); assert p.search([present(q, "A")]) == [] and w.store.uses("A") == 0
@test
def A28():
    w, p, _, q = fresh(); p.evaluate(present(q, "A")); w.eligible = False; d = p.evaluate(present(q, "A", "t2"))
    assert reason(d) == "approval_consumed" and nxt(d) == "none" and "access_request" not in d["context"]
@test
def A29():
    w, p, _, q = fresh(); w.needs_grant, w.grant = True, False; d = p.evaluate(present(q, "A")); assert reason(d) == "grant_pending" and nxt(d) == "retry" and w.store.uses("A") == 0
    w.grant = True; assert permit(p.evaluate(present(q, "A")))
@test
def A30():
    w, p, _, q = fresh(); p.evaluate(present(q, "A", "t1")); assert reason(p.evaluate(present(q, "A", "t2"))) == "approval_consumed"

if __name__ == "__main__":
    bad = 0
    for n, f in T.items():
        try: f(); print(n, "pass")
        except Exception as e: bad += 1; print(n, "FAIL", type(e).__name__, e)
    print(f"{len(T) - bad} of {len(T)} pass"); sys.exit(bool(bad))
