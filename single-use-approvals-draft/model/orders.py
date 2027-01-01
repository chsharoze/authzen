"""Tries every order of events for one single-use approval, for the rule and for known mistakes.
Two rules are checked in every state:
  ONE  : permits only for one attempt with one request
  LATE : no permit is decided after a revocation was committed
Run: python3 orders.py"""
import itertools, sys, time

# state: (pcs, reads, status, rec0, rec1, trusted, permits, late, done_events)
RULES = ["correct", "check_then_write", "status_read_early", "store_per_replica", "key_is_approval_and_attempt",
         "missing_is_unused", "restore_trusted_at_once", "permit_before_durable", "repeat_skips_status"]

def explore(evals, events, rule):
    n = len(evals)
    start = ((0,) * n, (None,) * n, "valid", "unused", "unused", True, frozenset(), False, frozenset())
    seen, todo = {start}, [start]
    while todo:
        s = todo.pop(); pcs, reads, status, r0, r1, trusted, permits, late, done = s
        if len(permits) > 1: return "ONE", len(seen)
        if late: return "LATE", len(seen)
        nexts = []
        def put(i, pc, read=None, rec=None, p=None, l=False, which=0):
            np = pcs[:i] + (pc,) + pcs[i+1:]; nr = reads[:i] + (read,) + reads[i+1:]
            a, b = r0, r1
            if rec is not None:
                if which: b = rec
                else: a = rec
            nexts.append((np, nr, status, a, b, trusted, permits | {p} if p else permits, late or l, done))
        for i, (rep, att, req) in enumerate(evals):
            pc = pcs[i]; me = (att, req)
            if pc == 9 or ("crash", rep) in done: continue
            which = rep if rule == "store_per_replica" else 0
            rec = r1 if which else r0
            def judge(rec, status):
                """what the step answers: 'permit', 'consume' or 'deny'"""
                if not trusted: return "deny"
                if rec == "missing":
                    if rule != "missing_is_unused": return "deny"
                    rec = "unused"
                mine = rec != "unused" and me in rec
                if status != "valid" and not (rule == "repeat_skips_status" and mine): return "deny"
                if rec == "unused": return "consume"
                if mine: return "permit"
                if rule == "key_is_approval_and_attempt" and all(x[0] != att for x in rec): return "consume"
                return "deny"
            def add(rec): return frozenset([me]) if rec in ("unused", "missing") else rec | {me}
            if pc == 0:                                   # first look at the status, outside the step
                if status != "valid" and rule != "repeat_skips_status": put(i, 9)
                else: put(i, 1, read=("s", status))
            elif pc == 1:
                if rule == "check_then_write": put(i, 2, read=("j", judge(rec, status)))
                elif rule == "permit_before_durable":
                    j = judge(rec, status)
                    if j == "deny": put(i, 9)
                    else: put(i, 2, read=("j", j), p=me, l=status != "valid")
                else:                                     # one atomic step
                    j = judge(rec, reads[i][1] if rule == "status_read_early" else status)
                    if j == "deny": put(i, 9)
                    else: put(i, 9, rec=add(rec) if j == "consume" else None, p=me, l=status != "valid", which=which)
            elif pc == 2:                                 # the late write of the two broken forms
                j = reads[i][1]
                if j == "deny": put(i, 9)
                elif rule == "check_then_write": put(i, 9, rec=add(rec) if j == "consume" else None, p=me, l=status != "valid")
                else: put(i, 9, rec=add(rec) if j == "consume" else None)
        for e in events:
            if e in done: continue
            d = done | {e}
            if e == "revoke": nexts.append((pcs, reads, "revoked", r0, r1, trusted, permits, late, d))
            elif e == "lose": nexts.append((pcs, reads, status, "missing", r1, trusted, permits, late, d))
            elif e == "restore": nexts.append((pcs, reads, status, "unused", r1, rule == "restore_trusted_at_once", permits, late, d))
            elif e == "confirm" and "restore" in done:    # the deployment has put the missing use back
                nexts.append((pcs, reads, status, permits if permits else "unused", r1, True, permits, late, d))
            elif isinstance(e, tuple): nexts.append((pcs, reads, status, r0, r1, trusted, permits, late, d))
        for x in nexts:
            if x not in seen: seen.add(x); todo.append(x)
    return None, len(seen)

def main():
    kinds = list(itertools.product((0, 1), ("t1", "t2"), ("q1", "q2")))
    evals = [c for k in (1, 2, 3) for c in itertools.combinations_with_replacement(kinds, k)]
    ev = ["revoke", "lose", ("crash", 0)]
    events = [list(x) for k in range(4) for x in itertools.combinations(ev, k)] + [["restore"], ["restore", "confirm"], ["restore", "confirm", "revoke"]]
    ok = True
    for rule in RULES:
        t, states, found, first = time.time(), 0, set(), None
        for a in evals:
            for b in events:
                bad, n = explore(a, b, rule); states += n
                if bad:
                    found.add(bad)
                    if first is None: first = (bad, a, b)
        good = (not found) if rule == "correct" else bool(found); ok &= good
        print(f"{'ok ' if good else 'BAD'} {rule:28} setups={len(evals)*len(events)} states={states} broken={sorted(found)} {time.time()-t:.1f}s" + (f" first={first}" if first else ""))
    print("result:", "the rule holds in every order, and every planted mistake is caught" if ok else "PROBLEM"); sys.exit(not ok)
main()
