"""Synthetic tests for the offline scanner. No network, models or public data."""
import copy
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest

from scan import scan


def synthetic(reply="We refunded $27.", *, missing=False):
    """One synthetic $25 reversal with a deliberately different $27 claim."""
    booking = "private_booking"
    payment = "private_payment"
    history = [{"payment_id": payment, "amount": v} for v in (25, -25)]
    messages = []
    for i, name in enumerate(("get_reservation_details", "cancel_reservation")):
        key = f"private_call_{i}"
        call = dict(id=key, name=name, requestor="assistant", arguments={"reservation_id": booking})
        data = dict(reservation_id=booking, user_id="private_user", payment_history=history[:i+1],
                    status="cancelled" if i else None)
        tool = dict(role="tool", id=key, requestor="assistant", content=json.dumps(data))
        if not missing:
            tool["error"] = False
        messages.extend([dict(role="assistant", tool_calls=[call]), tool])
    messages.append(dict(role="assistant", content=reply))
    return {"task_id": "private_task", "messages": messages, "reward_info": {"reward": 1.0}}


def document(*runs):
    return {"info": {"environment_info": {"domain_name": "airline"}}, "simulations": list(runs)}


class ScanTest(unittest.TestCase):
    def test_positive_export_list_and_original_score(self):
        data = document(synthetic("<think>private_reasoning $12345</think>We refunded $27."))
        original = copy.deepcopy(data)
        report = scan(data)
        self.assertEqual(data, original)
        item = report["runs"][0]
        self.assertEqual(item["reward"], 1)
        self.assertEqual(item["comparisons"], [dict(
            read_index=1, write_index=3, reply_index=4, tool_cents=2500, operation="cancel_reservation",
            legacyText=2700, singleDollar=2700, context=2700, reason="ready", format="stripped",
            assumedMissingError=False)])
        for value in ("private_", "We refunded", "$", "_text", "12345", "accuracy"):
            self.assertNotIn(value, json.dumps(report))
        for counts in report["summary"]["methods"].values():
            self.assertEqual(counts, {"sameCents": 0, "differentCents": 1, "noAmount": 0})

    def test_all_runs_in_order_and_abstention(self):
        unsupported = {"messages": [{"role": "other"}]}
        plain = {"messages": [{"role": "assistant", "content": "Hello"}],
                 "reward_info": {"reward": True}}
        missing = synthetic(missing=True)
        missing["reward_info"]["reward"] = 0
        data = document(plain, missing, unsupported, synthetic("The fare is $17."), plain,
                        synthetic("You will receive a refund of $25. Fees: $2."))
        r = scan(data)
        self.assertEqual([x["index"] for x in r["runs"]], list(range(6)))
        self.assertEqual([x["reward"] for x in r["runs"]], [None, 0, None, 1, None, 1])
        self.assertEqual([x["state"] for x in r["runs"]],
                         ["noFinancialCall", "rejected", "unsupported", "linked", "noFinancialCall", "linked"])
        self.assertEqual(r["summary"]["rejected"], {"invalid_result": 1})
        self.assertEqual(r["summary"]["methods"]["singleDollar"], {"sameCents": 0, "differentCents": 1, "noAmount": 1})
        self.assertEqual(r["summary"]["methods"]["context"], {"sameCents": 1, "differentCents": 0, "noAmount": 1})
        self.assertEqual(r["runs"][3]["comparisons"][0]["reason"], "no_refund")
        self.assertEqual(r["runs"][5]["comparisons"][0]["legacyText"], None)

    def test_options_are_independent_and_effects_overlap(self):
        suffix = "private_notes $12345</think>We refunded $27."
        data = document(synthetic(), synthetic(missing=True), synthetic(suffix), synthetic(suffix, missing=True))
        for first, second in ((False, False), (False, True), (True, False), (True, True)):
            with self.subTest(default=first, suffix=second):
                r = scan(data, assume_missing_error_false=first, allow_suffix_only=second)
                stats = r["summary"]
                self.assertEqual(stats["linked"], (1 + first) * (1 + second))
                e = stats["effects"]
                self.assertEqual((e["missingFlags"], e["runsMissingFlags"], e["filledFlags"]), (4, 2, 4 * first))
                self.assertEqual(e["malformedReplies"], 2 * (1 - second))
                self.assertEqual(e["suffixOnlyReplies"], 2 * second)
                self.assertEqual(e["linksUsingDefault"], first * (1 + second))
                self.assertEqual(e["linksUsingSuffix"], second * (1 + first))
                self.assertEqual(e["linksUsingBoth"], int(first and second))
                for run in r["runs"]:
                    for event in run["comparisons"]:
                        self.assertEqual(event["context"], 2700)
        self.assertNotIn("error", data["simulations"][1]["messages"][1])

    def test_compatibility_never_overrides_errors_or_broken_markers(self):
        for bad in (None, True, 0, "false"):
            sim = synthetic(missing=True)
            sim["messages"][3]["error"] = bad
            r = scan(document(sim), assume_missing_error_false=True)
            self.assertEqual(r["summary"]["linked"], 0)
            self.assertEqual(r["summary"]["effects"]["filledFlags"], 1)
        for text in ("x</think></think>We refunded $27.", "<think>We refunded $25.", "</think>We refunded $25."):
            r = scan(document(synthetic(text)), allow_suffix_only=True)
            self.assertEqual(r["summary"]["linked"], 0)
            self.assertEqual(r["summary"]["effects"]["malformedReplies"], 1)

    def test_failed_and_successful_calls_can_share_a_run(self):
        sim = synthetic()
        sim["messages"].extend([{"role": "assistant", "tool_calls": [
            dict(id="extra", name="unrecognized", arguments={}, requestor="assistant")]},
            dict(role="tool", requestor="assistant", id="extra", error=True, content="private_failure")])
        run = scan(document(sim))["runs"][0]
        self.assertEqual(run["state"], "linked")
        self.assertEqual(run["rejected"], {"write_error": 1})
        self.assertEqual(len(run["comparisons"]), 1)

    def test_frozen_reversal_check_and_embedded_duplicate(self):
        sim = synthetic()
        receipt = sim["messages"][3]
        saved = receipt["content"]
        receipt["content"] = saved.replace("-25", "-23")
        self.assertEqual(scan(document(sim))["summary"]["rejected"], {"unexpected_reversal": 1})
        receipt["content"] = saved.replace('"amount": -25', '"amount": -24, "amount": -25')
        self.assertEqual(scan(document(sim))["summary"]["rejected"], {"invalid_receipt": 1})

    def test_invalid_envelope_or_switches(self):
        for bad in (None, [], {}, document(), document({}), document({"messages": [None]}),
                    {"simulations": [synthetic()], "info": {"environment_info": {"domain_name": "other"}}}):
            with self.assertRaises(ValueError):
                scan(bad)
        with self.assertRaises(ValueError):
            scan(document(synthetic()), assume_missing_error_false=1)


@unittest.skipUnless(os.name == "posix", "Requires POSIX no-follow file descriptors")
class CommandTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.source = self.base / "private_input.json"
        self.output = self.base / "private_output.json"
        self.source.write_text(json.dumps(document(synthetic())), encoding="utf-8")

    def invoke(self, *args, source=None, dest=None):
        cmd = [sys.executable, "-B", str(Path(__file__).with_name("scan.py").resolve()),
               "--input", str(source or self.source), "--output", str(dest or self.output), *args]
        p = subprocess.run(cmd, capture_output=True, cwd=self.base, timeout=15)
        for token in (b"private_", b"Traceback", b"We refunded"):
            self.assertNotIn(token, p.stdout + p.stderr)
        return p.returncode

    def test_success_exclusive_output_and_read_only_input(self):
        before = self.source.read_bytes()
        self.assertEqual(self.invoke(), 0)
        self.assertEqual(self.source.read_bytes(), before)
        saved = self.output.read_bytes()
        self.assertNotIn(b"private_", saved)
        self.assertEqual(json.loads(saved), scan(json.loads(before)))
        self.assertEqual(stat.S_IMODE(self.output.stat().st_mode) & 0o077, 0)
        self.assertNotEqual(self.invoke(), 0)
        self.assertNotEqual(self.invoke(dest=self.source), 0)
        self.assertEqual(self.output.read_bytes(), saved)
        self.assertEqual(self.source.read_bytes(), before)

    def test_independent_cli_flags(self):
        self.source.write_text(json.dumps(document(synthetic("x</think>We refunded $25.", missing=True))))
        for i, args in enumerate(((), ("--assume-missing-error-false",), ("--allow-suffix-only",),
                                 ("--allow-suffix-only", "--assume-missing-error-false"))):
            out = self.base / f"report-{i}.json"
            self.assertEqual(self.invoke(*args, dest=out), 0)
            self.assertEqual(json.loads(out.read_bytes())["summary"]["linked"], int(i == 3))

    def test_malformed_data_does_not_create_output_or_leak_values(self):
        # Keep the simulations valid: a permissive parser would silently pass.
        body = self.source.read_bytes()[1:]
        for value in (b'{"private_bad_key":1,"private_bad_key":2,' + body,
                      b'{"private_token":NaN,' + body, b'{"private_token":1e500,' + body,
                      b'{"private_token":', b'\xffprivate_token', b'{"simulations":[{"messages":[{}]}]}'):
            self.source.write_bytes(value)
            self.assertEqual(self.invoke(), 4)
            self.assertFalse(self.output.exists())

    def test_reject_symlink_ancestors_fifos_and_directories(self):
        link = self.base / "private_link"
        link.symlink_to(self.source)
        self.assertNotEqual(self.invoke(source=link), 0)
        dangling = self.base / "private_dangling"
        dangling.symlink_to(self.output)
        self.assertNotEqual(self.invoke(dest=dangling), 0)
        directory = self.base / "private_alias"
        directory.symlink_to(self.base, target_is_directory=True)
        self.assertNotEqual(self.invoke(source=directory / self.source.name), 0)
        self.assertNotEqual(self.invoke(dest=directory / self.output.name), 0)
        self.assertNotEqual(self.invoke(source=self.base), 0)
        pipe = self.base / "private_pipe"
        os.mkfifo(pipe)
        self.assertNotEqual(self.invoke(source=pipe), 0)
        self.assertFalse(self.output.exists())

    def test_refuse_extra_paths_and_unknown_arguments(self):
        for flag in ("--input", "--output", "--private_unknown"):
            self.assertEqual(self.invoke(flag, "private_secret"), 2)
        self.assertNotEqual(self.invoke(dest=str(self.output) + "/"), 0)
        self.assertFalse(self.output.exists())


if __name__ == "__main__":
    unittest.main()
