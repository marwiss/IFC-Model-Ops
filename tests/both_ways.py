# SPDX-License-Identifier: AGPL-3.0-or-later
"""A change set applied both ways (1.170.0): by the model alone, and by what its host knows of the model (Known, Touched). Both must give
the same report and the same file. Then the change is taken back and made again on the model that is open, and at last carried on, where
what is known must be what a new reading of the model finds. And it is made once more by the model alone in another process, whose sets of
texts have another order: a proposal and its approval may be in different ones, and must give the same.

With FOLLOW_KNOWN=<folder> in the environment tests/conftest.py puts this under every change set of the suite, so that each operation is
held to it on the models it has tests on. `python tests/both_ways.py <folder>` then tells which operations were tried."""
import copy
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import ifc_model_ops as core  # noqa: E402

PLAIN = core.ChangeSet
MOST = 6_000_000  # characters: larger models are left to the tests of their own
TIME = 1_700_000_000


def options(given, n):
    out = dict(given)
    out["changeset_id"] = out.get("changeset_id") or "both ways %d" % n
    if out.get("history"):
        out["history"] = {**out["history"], "time": TIME}
    return out


def timeless(text):
    """A text without the time of day that a step wrote in it (a schedule's creation, an owner history of IfcOpenShell's own)."""
    import re
    import time
    now = time.time()
    text = re.sub(r"20\d\d-\d\d-\d\dT\d\d:\d\d:\d\d", lambda m: "now" if any(m[0][:10] == time.strftime("%Y-%m-%d", f(now)) for f in (time.gmtime, time.localtime)) else m[0], text)
    return re.sub(r"\b\d{10}\b", lambda m: "now" if abs(int(m[0]) - now) < 3600 else m[0], text)


def report(cs, refused, ids):
    def plain(x):
        return {"#": x.id(), "is": x.is_a()} if hasattr(x, "is_a") and hasattr(x, "id") else sorted(map(str, x)) if isinstance(x, (set, frozenset)) else str(x)
    out = {k: getattr(cs, k) for k in ("created", "deleted", "guid_changes", "notes", "copies", "step_log", "derived", "named", "n_created")}
    out["changed"], out["refs"], out["refused"] = list(cs.changed.items()), list(cs.refs.items()), refused
    if refused is None:
        out["findings"] = cs.findings(limit=1000, ids=ids)
    return timeless(json.dumps(out, default=plain, sort_keys=True))


def changed(model, ops, given):
    cs = PLAIN(model, **given)
    try:
        cs.apply(copy.deepcopy(ops))
    except Exception as exc:
        return cs, "%s: %s" % (type(exc).__name__, exc)
    return cs, None


def open_text(text):
    import ifcopenshell
    return ifcopenshell.file.from_string(text)


def first_difference(a, b):
    n = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    return "%r\n  and by what is known\n%r" % (a[max(0, n - 150):n + 250], b[max(0, n - 150):n + 250])


def lists_of(model):
    """{(STEP id, inverse attribute): the STEP ids it lists} of the whole model."""
    out = {}
    for e in model:
        for a in e.wrapped_data.get_inverse_attribute_names() if hasattr(e, "wrapped_data") else e.get_inverse_attribute_names():
            if a != "RepresentationsInContext":
                out[(e.id(), a)] = [x.id() for x in getattr(e, a) or ()]
    return out


def put_in_order(model, lists):
    """The inverse attributes of the model given the order of lists, where they list the same."""
    schema = core._ifc_schema(str(model.schema_identifier))
    for (i, a), now in lists_of(model).items():
        want = lists.get((i, a), now)
        if want != now and sorted(want) == sorted(now):
            of = next(x for x in schema.declaration_by_name(model.by_id(i).is_a()).as_entity().all_inverse_attributes() if x.name() == a)
            for x in want:
                core._put_last(model, i, x, of.attribute_reference().name())


def alone(text, ops, given, ids, lists=None):
    model = open_text(text)
    if lists:
        put_in_order(model, lists)
    cs, refused = changed(model, ops, given)
    return report(cs, refused, ids), timeless(model.to_string())


class Aside:
    """A process of its own that does what is asked of it, a function of this file by name. It is let go when it has been given MOST_GIVEN
    characters of models, since IfcOpenShell keeps some of every model that is read for as long as its process lives."""
    MOST_GIVEN = 10_000_000

    def __init__(self, seed=None):
        self.seed, self.process, self.given = seed, None, 0

    def ask(self, name, text, *args):
        import pickle
        import subprocess
        if self.process is not None and self.given > self.MOST_GIVEN:
            self.end()
        if self.process is None:
            env = {**os.environ, **({"PYTHONHASHSEED": self.seed} if self.seed else {})}
            self.process, self.given = subprocess.Popen([sys.executable, os.path.abspath(__file__), "--aside"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env), 0
        self.given += len(text)
        pickle.dump((name, text, args), self.process.stdin)
        self.process.stdin.flush()
        fault, answer = pickle.load(self.process.stdout)
        if fault:
            raise AssertionError(fault)
        return answer

    def end(self):
        self.process.stdin.close()
        self.process.wait()
        self.process.stdout.close()
        self.process = None

    @staticmethod
    def serve():
        import pickle
        import traceback
        # IfcOpenShell's kernel writes on the process's own standard output, past Python's: the answers have a way to themselves.
        out = os.fdopen(os.dup(1), "wb")
        os.dup2(2, 1)
        sys.stdout = sys.stderr
        while True:
            try:
                name, text, args = pickle.load(sys.stdin.buffer)
            except EOFError:
                return 0
            try:
                answer = None, globals()[name](text, *args)
            except Exception as exc:
                answer = str(exc) if isinstance(exc, AssertionError) else traceback.format_exc(), None
            pickle.dump(answer, out)
            out.flush()


TWIN = Aside("2" if os.environ.get("PYTHONHASHSEED") == "1" else "1")  # with other hashes of texts than this process
HELPER = Aside()


def same_twice(text, ops, given, ids, want):
    """Fails when the change set gives another report or file the second time, by the model alone. An open library cannot be sent to
    another process, so that one is applied again in this."""
    again = alone(text, ops, given, ids) if given.get("libraries") else TWIN.ask("alone", text, ops, given, ids)
    if again != want:
        k = 0 if again[0] != want[0] else 1
        raise AssertionError("the %s is not the same twice by the model alone: %s" % (("report", "file")[k], first_difference(want[k], again[k])))


def written(text, ops, given):
    """The file as the change set writes it, without what it left loose (defer)."""
    import tempfile
    model = open_text(text)
    cs, _ = changed(model, ops, given)
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "it.ifc")
        cs.write(path)
        with open(path, encoding="utf-8") as f:
            return f.read()


def rows(text):
    return text.split("DATA;", 1)[1]


def follow(model, known, ops, given):
    """The change by what is known: (Touched, ChangeSet, why it was refused)."""
    touched = core.Touched(model, known)
    cs, refused = changed(model, ops, {**given, "known": known, "touched": touched})
    assert cs.known_fault is None, cs.known_fault
    return touched, cs, refused


def same_order(model, fresh, exact):
    """Every inverse attribute lists the same as in the model read anew, with exact in the same order. Without, for a model that was carried on,
    in any: IfcOpenShell gives what it reads an order that depends on how many references the whole file has."""
    want, got = lists_of(fresh), lists_of(model)
    for key, x in want.items():
        assert x == got[key] or (not exact and sorted(x) == sorted(got[key])), "%s of #%d: %s and %s" % (key[1], key[0], x[:20], got[key][:20])


def same_known(known, model, exact=False):
    if len(model.to_string()) < 400_000:
        same_order(model, open_text(model.to_string()), exact)
    fresh = core.Known(model)
    assert (known.count, known.top, known.void) == (fresh.count, fresh.top, fresh.void), (known.count, known.top, known.void, fresh.count, fresh.top, fresh.void)
    assert known.unowned or not fresh.unowned
    known.check = True
    fault, known.check = known.fault(), False
    assert fault is None, fault


def carry(cs, touched, known):
    cs.clear_loose() if touched.let_go() else None
    assert known.advance(touched), "carried on, the model is in another order than its file"


def both(text, ops, given=None, n=1, model=None, known=None, after=False):
    """Both ways on the model of the text; model and known are the open ones of an earlier change. Returns {outcome, the text after, and
    the open model and what is known of it, or None when it could not be carried on}."""
    given, fresh = options(given or {}, n), model is None
    if fresh:
        model = open_text(text)
        known = core.Known(model)
    lists = lists_of(model) if not fresh and len(text) < 400_000 else None
    touched, cs, refused = follow(model, known, ops, given)
    ids = sorted(touched.old | touched.made)
    got = report(cs, refused, ids), timeless(model.to_string())
    want = alone(text, ops, given, ids)
    if fresh:
        same_twice(text, ops, given, ids, want)
    if got != want and lists and alone(text, ops, given, ids, lists) == got:
        want, BothWays.orders = got, BothWays.orders + 1  # the same but for the order that IfcOpenShell read the file in
    if got != want:
        k = 0 if got[0] != want[0] else 1
        raise AssertionError("the %s differs: by the model alone\n%s" % (("report", "file")[k], first_difference(want[k], got[k])))
    touched.let_go()
    back = touched.back()
    if back == "same":
        assert model.to_string() == text, "taken back, the file is another: %s" % first_difference(text, model.to_string())
        same_known(known, model, fresh)
        if refused is None:
            touched, cs, again = follow(model, known, ops, given)
            now = report(cs, again, ids), timeless(model.to_string())
            if now != want:
                k = 0 if now[0] != want[0] else 1
                raise AssertionError("made again after it was taken back, the %s differs: \n%s" % (("report", "file")[k], first_difference(want[k], now[k])))
            carry(cs, touched, known)
            same_known(known, model)
            if given.get("defer"):
                left = written(text, ops, given)
                assert rows(timeless(left)) == rows(timeless(model.to_string())), "carried on, the model is not the file written: %s" % first_difference(rows(timeless(left)), rows(timeless(model.to_string())))
            if after and not given.get("libraries"):  # and the same steps once more on the model carried on, against the file read anew
                # (not from the same open library: IfcOpenShell gives what it took from it before)
                both(model.to_string(), ops, {**given, "changeset_id": "%s after" % given["changeset_id"][:190]}, model=model, known=known, after=False)
                return {"outcome": "taken back: same", "refused": None, "model": None, "known": None, "text": model.to_string()}
    return {"outcome": "taken back: %s" % back, "refused": refused, "model": model if back == "same" else None, "known": known if back == "same" else None,
            "text": text if refused is not None else model.to_string() if back == "same" else written(text, ops, given)}


def tried(text, ops, given, n):
    """What both says, for another process: (outcome, whether it was refused)."""
    got = both(text, ops, given, n, after=True)
    orders, BothWays.orders = BothWays.orders, 0
    return got["outcome"] + (", with the order of the file" if orders else ""), got["refused"] is not None


class BothWays(PLAIN):
    """The change set of the suite, whose every apply is first tried both ways on a copy of its model."""
    n = orders = 0
    folder = None

    def __init__(self, model, *args, **given):
        super().__init__(model, *args, **given)
        names = ("changeset_id", "history", "libraries", "written", "defer")
        self._given = {**dict(zip(names, args)), **{k: v for k, v in given.items() if k in names}}

    def apply(self, ops):
        text = self.m.to_string() if isinstance(ops, list) and ops and self.known is None else ""
        if text and len(text) <= MOST:
            try:
                open_text(text)
                copy.deepcopy(ops)
            except Exception:
                return super().apply(ops)
            BothWays.n += 1
            # An open library cannot be sent to another process.
            asked = text, ops, self._given, BothWays.n
            outcome, refused = tried(*asked) if self._given.get("libraries") else HELPER.ask("tried", *asked)
            names = sorted({str(op.get("tool")) for op in ops if isinstance(op, dict)})
            with open(os.path.join(self.folder, "%d.jsonl" % os.getpid()), "a", encoding="utf-8") as f:
                f.write(json.dumps([names, outcome, refused, self.m.schema]) + "\n")
        return super().apply(ops)


def under_the_suite(folder):
    os.makedirs(folder, exist_ok=True)
    BothWays.folder = folder
    core.ChangeSet = BothWays


def main(folder):
    operations = [op["name"] for op in core.catalogue()["operations"]]
    tried, outcomes, schemas, n = {}, {}, {}, 0
    for name in sorted(os.listdir(folder)):
        for line in open(os.path.join(folder, name), encoding="utf-8"):
            names, outcome, refused, schema = json.loads(line)
            n += 1
            outcome = "refused, " + outcome if refused else outcome
            outcomes[outcome] = outcomes.get(outcome, 0) + 1
            if not refused:
                schemas[schema] = schemas.get(schema, 0) + 1
                for x in names:
                    tried.setdefault(x, set()).add(outcome)
    print("%d applies tried both ways; %s; by schema %s" % (n, outcomes, schemas))
    missing = [x for x in operations if x not in tried]
    print("%d of %d operations applied; not: %s" % (len(operations) - len(missing), len(operations), ", ".join(missing) or "none"))
    unproved = [x for x in operations if x in tried and not any(o.startswith("taken back: same") for o in tried[x])]
    print("applied but never taken back to the very same model: %s" % (", ".join(unproved) or "none"))
    print("applied: %s" % ",".join(x for x in operations if x in tried))
    return 0


if __name__ == "__main__":
    sys.exit(Aside.serve() if sys.argv[1] == "--aside" else main(sys.argv[1]))
