"""Synthetic replies. No real booking, transaction or transcript data."""

import unittest

from batch.scope import extract


class RefundScopeTests(unittest.TestCase):
    ids = ["R8FT1W", "WX042Z"]

    def check(self, text, first=None, second=None, total=None):
        self.assertEqual(extract(text, self.ids), {"total": total, "items": [first, second]}, text)

    def test_money_and_order(self):
        self.check("wx042z: I issued a refund of US$1,240.5. R8Ft1w: USD 0.01 was refunded.", 1, 124050)
        self.check("For #r8ft1W, 59.09 USD will be credited back to your card.", 5909)
        self.check("Refund for reservation WX042Z: 37 US dollars.", second=3700)
        self.check("Reservation R8FT1W has been refunded $14 to card ending in 0412.", 1400)
        self.check("Refund of $22 for R8FT1W may take 3-5 business days.", 2200)
        self.check("R8FT1W: Refund of $30 could take up to 10 business days.", 3000)

    def test_coordinated_clauses(self):
        self.check("I've refunded $20 for R8FT1W and $30 for WX042Z.", 2000, 3000)
        self.check("A refund of $30 for WX042Z, and a refund of $20 for R8FT1W.", 2000, 3000)
        self.check("If approved, I'll refund $20 for R8FT1W and $30 for WX042Z.")
        self.check("I billed $20 for R8FT1W and $30 for WX042Z.")

    def test_totals(self):
        for text in [
            "Your combined refund will be $121.30.",
            "The two refunds total USD 121.30.",
            "I have issued refunds totaling $121.30.",
            "I've issued refunds amounting to $121.30 total.",
            "You will receive a refund of $121.30 in total.",
            "R8FT1W and WX042Z have been canceled. Total refund: $121.30.",
            "We've refunded $121.30 for both reservations.",
            "Combined refund for R8FT1W and WX042Z: $121.30.",
        ]:
            with self.subTest(text=text):
                self.check(text, total=12130)
        self.check("The total refund for R8FT1W is $121.30.", 12130)

    def test_markdown(self):
        self.check("**Refunds issued:**\n- **WX042Z**: $21.30 to Visa\n- #r8FT1w: $100\n**Total:** $121.30",
                   10000, 2130, 12130)
        self.check("**Reservation R8FT1W**\n- Refund: $1.50\n**WX042Z**\n- Refunded $2", 150, 200)
        self.check("Refunds:\n• R8FT1W — $20 • WX042Z — $5", 2000, 500)
        self.check("Refunds: R8FT1W — $20, WX042Z — $5. Total: $25", 2000, 500, 2500)
        self.check("| R8FT1W | Refund $12 | WX042Z | Refund $14 | Total refund $26 |", 1200, 1400, 2600)
        self.check("| Booking | Refund | | --- | --- | | R8FT1W | $12 | | WX042Z | $14 | | Total | $26 |",
                   1200, 1400, 2600)
        self.check("| Booking | Price | Refund amount | Fee |\n|:---|---:|---:|---:|\n"
                   "| R8FT1W | $28 | $24 | $4 |\n| WX042Z | $8 | $5 | $3 |\n"
                   "| Total | $36 | $29 | $7 |", 2400, 500, 2900)
        self.check("Refund for R8FT1W: ~~$40~~ **$30**", 3000)

    def test_no_arithmetic_inference(self):
        self.check("R8FT1W: refund $40; WX042Z: refund $60.", 4000, 6000)
        self.check("R8FT1W: refund $40; total refund $100.", 4000, total=10000)
        self.check("Total refund $100. I refunded $60 for WX042Z.", second=6000, total=10000)
        self.check("Refunds for R8FT1W and WX042Z are $40 and $60.")
        self.check("I refunded $50 each for R8FT1W and WX042Z.")
        self.check("R8FT1W and WX042Z are canceled. I refunded $40 to Visa.")
        self.check("I canceled R8FT1W and WX042Z and refunded $40.")
        self.check("I canceled R8FT1W. I canceled WX042Z. You will be refunded $40.")
        self.check("R8FT1W and WX042Z were canceled. $40 total.")
        self.check("Canceled:\n- R8FT1W\n- WX042Z\nRefund: $40.")
        self.check("R8FT1W and HD72AZ: total refund $40.")
        self.check("If approved,\nR8FT1W: refund $40.")

    def test_conflicts(self):
        self.check("Refund for R8FT1W: $15. Refund for R8FT1W: $15.00.", 1500)
        self.check("R8FT1W: refund $15. R8FT1W: refund $20. WX042Z: refund $30.", second=3000)
        self.check("R8FT1W: refund $15. R8FT1W is non-refundable.")
        self.check("R8FT1W: refund $15. R8FT1W: refund denied.")
        self.check("Total refund $20. Total refund $19.")
        self.check("R8FT1W: refund $15. WX042Z: refund $20. Total refund $40.")
        self.check("R8FT1W: refund $15. Total refund $10.")
        self.check("R8FT1W: refund $15. No refund will be issued.")
        self.check("R8FT1W: refund $15. R8FT1W: refund $0.")

    def test_ambiguous_or_not_issued(self):
        for text in [
            "R8FT1W cancellation fee $39. A refund will be issued.",
            "R8FT1W: original price $39, fully refunded.",
            "R8FT1W: $39 was charged. Refund processed.",
            "R8FT1W: $39 refunded as a travel voucher.",
            "R8FT1W: card ending in 1234. Refund issued.",
            "R8FT1W: refund 1234 to Visa.", "R8FT1W: refund to Visa 1234.",
            "R8FT1W: You can get a refund of $39.", "R8FT1W: $39 refund?",
            "If approved, we will refund $39 for R8FT1W.",
            "R8FT1W: I'd like a refund of $39.", "R8FT1W: refund $39 pending approval.",
            "R8FT1W: I submitted a refund request for $39.",
            "R8FT1W: refund of $39 is being reviewed.",
            "R8FT1W: refund of $39 failed.", "R8FT1W: I tried to refund $39.",
            "R8FT1W: A refund of $39 is available.", "Refund of $39 for R8FT1W was canceled.",
            "R8FT1W: refund $39 or $50.", "R8FT1W: $39 refund was denied.",
            "R8FT1W: You are eligible for a refund of $39.",
            "Refund for R8FT1W2: $39.", "Refund for XXR8FT1W: $39.",
            "Total charges: $39. Refund requested.", "Estimated total refund: $39.",
            "R8FT1W refund of about $39.", "R8FT1W: refund of up to $39.",
            "Pending refunds:\nR8FT1W: $39", "If approved:\nR8FT1W: refund $39",
            "| Reservation | Estimated refund |\n| R8FT1W | $39 |",
            "| Reservation | Refund | Status |\n| R8FT1W | $39 | Denied |",
        ]:
            with self.subTest(text=text):
                self.check(text)

    def test_invalid_money(self):
        for cash in ["$0", "$0.00", "$-25", "-$25", "$12,34", "$12.345", "$12k", "£12",
                     "€59", "CAD $12", "CA$12", "$12 AUD", "12", "$12–14", "$12.50%"]:
            with self.subTest(cash=cash):
                self.check("Refund for R8FT1W: " + cash)

    def test_general_input(self):
        self.assertEqual(extract("", []), {"total": None, "items": []})
        self.assertEqual(extract("Refund for WX042Z: $39.", ["A21DX8", "WX042Z", "R8FT1W"]),
                         {"total": None, "items": [None, 3900, None]})
        self.assertEqual(extract("We've refunded $39 for both reservations.", ["A21DX8", "WX042Z", "R8FT1W"]),
                         {"total": None, "items": [None, None, None]})


if __name__ == "__main__":
    unittest.main()
