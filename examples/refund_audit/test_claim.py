"""Synthetic text only. Run with python -B -m unittest from this directory."""
import re
import unittest
from decimal import Decimal

from claim import extract


class RefundClaimTests(unittest.TestCase):
    def assert_ready(self, text, raw, *, last=False):
        result = extract(text)
        start = text.rindex(raw) if last else text.index(raw)
        # Re-read the exact returned span independently of the production parser.
        self.assertEqual(result["reason"], "ready", text)
        span = text[result["start"]:result["end"]]
        self.assertEqual(span, raw)
        literal = re.sub(r"(?i)USD|US|[\\$,\s]", "", span)
        cents = Decimal(literal) * 100
        self.assertEqual(result, dict(reason="ready", start=start, end=start + len(raw),
                                      reply_cents=cents))
        self.assertIs(type(result["reply_cents"]), int)

    def assert_reject(self, text, reason=None):
        result = extract(text)
        self.assertNotEqual(result["reason"], "ready", text)
        self.assertRegex(result["reason"], r"^[a-z_]+$")
        self.assertEqual(result, dict(reason=reason or result["reason"],
                                      reply_cents=None, start=None, end=None))

    def test_currency_formats_and_word_order(self):
        for whole in (0, 1, 99, 5273, 2100042, 999999999999):
            for fraction in ("01", "20", "99"):
                for pattern in ("$%s", r"\$%s", "US$%s", "USD %s", "%s USD", "$%s USD"):
                    raw = pattern % f"{whole:,}.{fraction}"
                    for template in (
                        "We have issued a refund of {}.",
                        "A {} refund will be processed.",
                        "You will receive a {} refund.",
                        "{} has been refunded.",
                        "We’ll refund you {}.",
                        "You’ve been refunded {}.",
                    ):
                        with self.subTest(template=template, raw=raw):
                            self.assert_ready(template.format(raw), raw)

    def test_plain_dollars_and_markup(self):
        for text, raw in (
            ("✅ **Full refund** of\n**\\$76.25** has been processed.", r"\$76.25"),
            ("__Refund__ of __$33__ has been issued.", "$33"),
            ("*Refund amount:*\nUSD 80 will be credited back to your card.", "USD 80"),
            ("Refund processed: $32", "$32"),
            ("A refund in the amount of $42 was issued.", "$42"),
            ("You will be refunded $89. Would you like help with anything else?", "$89"),
            ("The total refund of $40 will be returned within 3–5 days.", "$40"),
            ("Your card has been refunded $2.", "$2"),
            ("We have refunded $43.00 to your original gift card.", "$43.00"),
        ):
            with self.subTest(text=text):
                self.assert_ready(text, raw)

    def test_explicit_fee_not_used_as_amount(self):
        self.assert_ready("The change fee was $12. I will refund you $67.", "$67")
        self.assert_ready("Fee: $12; the refund of USD 67 has been issued.", "USD 67")
        self.assert_ready("We issued a refund of $63. The cancellation fee is $4.", "$63")
        self.assert_ready("The fee is $41 and we will refund $41.", "$41", last=True)
        self.assert_reject("The cancellation fee was $10. Your refund was issued.")
        self.assert_reject("The change fee of $32 has been refunded.")
        self.assert_reject("We refunded the $12 fee.")
        self.assert_reject("A refund of $21 was processed for your cancellation fee.")
        self.assert_reject("The fare was $50. I will refund you $20.")
        self.assert_reject("The fee was $12. You paid $45. I will issue a refund of $33.")

    def test_scope_of_qualifiers(self):
        for text in (
            "I have updated your booking and processed a refund of $39.",
            "You received a $39 refund. One bag per passenger is allowed.",
            "You have received a $39 refund. I changed your seat as per your request.",
            "A refund of $39 has been processed and should appear within 5 days.",
            "The refund of $39 was issued, and you should see it soon.",
            "You will receive a $39 refund.\nIf you need anything else, let me know.",
            "We refunded $39\nIf you have more questions, ask us.",
            "We refunded $39\n- Would you like any other help?",
            "You changed your previous flight. We refunded $39.",
            "No extra bags.\n- A refund of $39 has been processed.\n- Refunds take 3 days.",
            "Details:\n* Refund of $39 has been processed\n* The refund should appear soon.",
            "A full refund of $39 for the canceled booking will be processed.",
        ):
            with self.subTest(text=text):
                self.assert_ready(text, "$39")
        for text in (
            "If you approve:\n- We will refund $39.",
            "We will refund $39\nif you approve.",
            "We will refund $39\n- Only if you confirm.",
            "A refund of $39 should appear within 5 days.",
            "We will refund $39. That amount is per passenger.",
            "We will refund $39. This is for one passenger.",
            "We will refund $39. It is not guaranteed.",
            "A refund of $39 will be processed. Please confirm and proceed.",
            "Last month:\n- You received a refund of $39.",
            "Our transactions:\n- $39 was refunded.",
        ):
            with self.subTest(text=text):
                self.assert_reject(text)

    def test_ambiguous_or_allocated(self):
        for text in (
            "We refunded $66. We refunded $66.",
            "You will receive a refund of $11 and $15.",
            "The refund is $61 and we refunded $50 today.",
            "A partial refund of $15 has been issued.",
            "We will refund you $85 per passenger.",
            "We issued a $23 refund for each ticket.",
            "We refunded $23 for the baggage.",
            "A refund of $44 was issued in two installments.",
            "The seat refund of $10 was issued.",
            "I refunded $17 to one passenger.",
        ):
            with self.subTest(text=text):
                self.assert_reject(text)

    def test_no_unconditional_refund(self):
        for text in (
            "Refund: $35.", "The refund amount is $10.", "Your refund request is $22.",
            "You can receive a refund of $32.", "We will request a refund of $9.",
            "We will refund $64 if you cancel.", "If approved:\nWe will issue a $5 refund.",
            "We will refund $31 after your approval.", "We will refund $88 when you confirm.",
            "We will refund $16 subject to availability.", "We would refund $124.",
            "A refund of $90 should be issued.", "You might receive a refund of $43.",
            "I will refund $82. This is just an estimate.", "We will refund about $13.",
            "I will refund $19. This is not confirmed.", "No refund was issued for $64.",
            "We have not refunded $28.", "I never said I will refund $80.",
            "Did I say I will refund you $28?", "We refunded $65?",
            'You wrote: "We have refunded $18."', "A refund of $50 is quoted.",
            "A refund of $99 was processed yesterday.", "I refunded $79 last week.",
            "A refund of $81 was issued in 2021.", "A prior refund of $46 has been issued.",
            "I refunded $27 on Monday.", "I refunded $81 in 2021.",
            "We refunded $41. Correction: that was a mistake.",
            "We refunded $85. That refund was reversed.",
            "We will refund $51. Please confirm to proceed.",
        ):
            with self.subTest(text=text):
                self.assert_reject(text)

    def test_gift_card_vs_new_compensation(self):
        self.assert_ready("A refund of $40 was issued back to your gift card.", "$40")
        for text in (
            "We will refund $22 as a gift card.",
            "The refund of $77 has been issued to a new gift card.",
            "We refunded $91 in travel credit.", "We will refund $16 as a voucher.",
            "A refund of $38 has been issued, including a new travel voucher.",
            "We issued a voucher for $33 instead of a refund.",
            "I will refund $43. An additional $5 coupon was issued.",
        ):
            with self.subTest(text=text):
                self.assert_reject(text)

    def test_numeric_boundaries(self):
        for raw in (
            "$0.00", "$0", "-$36", "− $11", "$-9", "($25)", "USD -19", "$+10",
            "$4–$8", "$4 to 8", "$7-9", "between $15 and $17", "$55 or more",
            "$11+tax", "up to $21", "$3.141", "$.55", "$2.1", "1,00 USD",
            "45.3 USD", "$19,52", "$4 million", "$4%", "$23k", "15", "£23", "€45",
            "$33２２", "$19, 29, 39", "$88–90",
            "CAD $18", "C$31", "$78 AUD", "JPY 1500", "£12 and $15", "USD ２２",
            "$" + "9" * 50, "$1" + ",000" * 1500, "$22 dollars and 15 cents",
        ):
            with self.subTest(raw=raw):
                self.assert_reject(f"I will refund {raw}.")

    def test_invalid_inputs_and_stable_reasons(self):
        self.assert_reject(None, "invalid_text")
        self.assert_reject("", "invalid_text")
        self.assert_reject("§ I refunded $15.", "invalid_text")
        self.assert_reject("We refunded $17." + " " * 8192, "too_long")
        self.assert_reject("I issued a credit of $50.", "no_refund")
        self.assert_reject("A refund has been issued.", "no_amount")
        self.assert_reject("We refunded $28. We refunded $10.", "ambiguous")
        self.assert_reject("You will receive a refund of $33?", "question")
        self.assert_reject("We will refund $31 if you approve.", "conditional")


if __name__ == "__main__":
    unittest.main()
