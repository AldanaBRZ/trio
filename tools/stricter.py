#!/usr/bin/env python3
"""Compare the saved work with the stricter rules. Never run study code or write a file."""
import sys
sys.dont_write_bytecode = True

import ast
import json
import os
import subprocess
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import paper
import precheck
import trio
import view


def idle_tests(text):
    """What can be seen without running a file that was previously marked passed."""
    tree = ast.parse(text)
    if not any(isinstance(x, ast.FunctionDef) and x.name.startswith("test") or
               isinstance(x, ast.ClassDef) and any(ast.unparse(b).endswith("TestCase") for b in x.bases)
               for x in ast.walk(tree)):
        return False
    todo = [tree]
    while todo:
        node = todo.pop()
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if isinstance(node, (ast.Assert, ast.Call)):
            return False  # a call could run the tests
        todo.extend(ast.iter_child_nodes(node))
    return True


def rounds(s, rows, out):
    mains = s.main_times(s.verified())
    for r in rows:
        if r.get("rules", 1) >= 2:
            continue
        name = f"round {r['round']}"
        for i, audit in enumerate(r["audits"], 1):
            for who, v in audit.items():
                if not paper.checked(v):
                    out[11].append(f"{name}, audit {i}, {who} named nothing checked.")
        if r["audits"] and any((v.get("verdict") != "pass" or v.get("blocking")) and not isinstance(v.get("harm"), bool)
                               for v in r["audits"][-1].values()):
            out[13].append(f"{name}, a blocker did not say whether harm was possible.")
        summary = r.get("summary") or {}
        if trio.kept(r) and view.told(summary)["answer"]:
            if not r["passed"]:
                out[13].append(f"{name}, an answer accepted without passing would be provisional.")
            if not view.answer_ready(r | {"rules": 2, "answer_test": summary.get("answer_test")}, mains):
                out[13].append(f"{name}, the answer names no verified main test finished before the round.")
        ref = r.get("commit")
        if ref and trio.kept(r):
            try:
                report = precheck.review(trio, s, ref + "^", ref, summary, rules={})
                for fault in report["block"]:
                    out[2].append(f"{name}, {fault}")
            except (subprocess.CalledProcessError, ValueError, KeyError):
                out[2].append(f"{name}, not known because the saved commit could not be checked.")
        for check in r.get("precheck", []):
            for test in check.get("tests", []):
                if test.get("result") != "passed":
                    continue
                f = test["file"]
                try:
                    if idle_tests(s.git("show", f"{check.get('ref', ref)}:{f}")):
                        out[41].append(f"{name}, {f} was marked passed but only defines tests. No call or assertion runs them.")
                except (subprocess.CalledProcessError, ValueError, SyntaxError):
                    out[41].append(f"{name}, {f} cannot be checked from the saved source.")


def claims(s, rules, out):
    x = paper.read(json.dumps(trio.read_json(s.dir / paper.PAPER)))
    verified = s.verified()
    for c in (x or {}).get("claims", []):
        if view.stricter(rules, c):
            continue
        name = c["id"]
        proof, says = [], []
        for e in c["evidence"]:
            id = e["test"]
            j = next((j for j in s.state["jobs"] if j["id"] == id), None)
            text = paper.result(s, id, legacy=True)
            if not text:
                if j and id not in verified:
                    out[4].append(f"{name}, {id} has a missing or changed file.")
                if c["state"] in ("shown", "out"):
                    proof.append("No saved result.")
                continue
            field = e.get("field")
            source = paper.field_value(s, id, field, verified) if field else text
            lost = paper.lost(e, source)
            if lost and not paper.old_lost(e, text):
                out[3].append(f"{name}, {id} does not support the stated value, sign, unit or sum of {', '.join(lost)}.")
            says.append(e["says"])
            saved = paper.result(s, id, verified)
            if not saved or not lost and paper.lost(e, saved):
                out[4].append(f"{name}, {id} has no verified result for this evidence.")
            if problem := paper.unsuitable(s, j, c["text"]):
                out[14].append(f"{name}, {id}. {problem}")
            if c["state"] in ("shown", "out"):
                try:
                    proof.append(paper.short_of(trio, s, id, False) if not paper.old_lost(e, text) else "Missing numbers.")
                except (KeyError, subprocess.CalledProcessError):
                    proof.append(f"{id} has no readable record of the plan.")
        if says and (lost := paper.lost({"says": c["text"]}, "\n".join(says))):
            out[3].append(f"{name}, the claim gives numbers absent from its evidence: {', '.join(lost)}.")
        if any(proof) and not all(proof):
            out[14].append(f"{name}, not every cited test qualifies. {next(filter(None, proof))}")


def report(s):
    out = {k: [] for k in (3, 4, 14, 6, 11, 41, 13, 2, 5)}
    rows = [r for f in sorted((s.meta / "rounds").glob("*.json")) if (r := trio.read_round(f))]
    rules = s.evidence_rules()
    rounds(s, rows, out)
    claims(s, rules, out)
    changed = s.changed_results()
    for id, f in changed:
        if paper.record(trio, s, {"id": id}).get("rules", 1) < 2:
            out[4].append(f"{id}, {f} changed or is missing.")
    before = s.stages(changed, rules)[0]
    after = s.stages(changed, {"rules": 2})[0]
    for n, (old, new) in enumerate(zip(before, after), 1):
        if old["status"] != new["status"]:
            out[6].append(f"step {n}, {old['name']}. {new['doubt']}")
    for job in s.state["jobs"]:
        if job["status"] == "finished" and s.handed_in(job).get("role") == "main" and s.job_record(job).get("rules", 1) < 2:
            try:
                was = paper.old_freshness(trio, s, job)
            except (KeyError, subprocess.CalledProcessError):
                was = ""
            why = paper.freshness(trio, s, job)
            if bool(why) != bool(was):
                out[5].append(f"{job['id']}. " + (why or "No earlier run used these data. Only a later test did."))
    return out


if __name__ == "__main__":
    if not sys.argv[1:]:
        sys.exit("Usage: python3 tools/stricter.py STUDY...")
    os.environ.update(GIT_OPTIONAL_LOCKS="0", GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="")
    for path in sys.argv[1:]:
        print(path)
        for point, messages in report(trio.Study(path)).items():
            for message in dict.fromkeys(messages or ["nothing"]):
                print(f"{point}.", " ".join(message.split()))
