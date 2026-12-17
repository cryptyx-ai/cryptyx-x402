"""Spend-guard tests: a FAKE signer, no keys, no network. Run: python -m unittest discover -s tests"""
import base64
import copy
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from x402_guard import (  # noqa: E402
    BASE_MAINNET,
    CRYPTYX_PAY_TO,
    USDC_BASE,
    SpendGuardError,
    count,
    format_usdc,
    num,
    parse_challenge,
    pct,
    read_receipt,
    sign_payment,
)

RESOURCE = "https://cryptyx.ai/api/metrics/slicer"
CAP = 50000
PAYER = "0x1111111111111111111111111111111111111111"


class FakeSigner:
    def __init__(self):
        self.calls = []

    def __call__(self, typed_data):
        self.calls.append(copy.deepcopy(typed_data))
        return "ab" * 65


def good_offer(**overrides):
    offer = {
        "scheme": "exact",
        "network": BASE_MAINNET,
        "amount": "50000",
        "asset": USDC_BASE,
        "payTo": CRYPTYX_PAY_TO,
        "maxTimeoutSeconds": 300,
        "extra": {"name": "USD Coin", "version": "2"},
    }
    offer.update(overrides)
    return offer


def challenge(accepts, **overrides):
    c = {"x402Version": 2, "resource": {"url": RESOURCE}, "accepts": accepts}
    c.update(overrides)
    return c


def attempt(ch, signer=None):
    signer = signer or FakeSigner()
    try:
        result = sign_payment(ch, payer=PAYER, sign_typed_data=signer, max_amount=CAP, resource_url=RESOURCE, now=1_000)
        return signer, result, None
    except SpendGuardError as exc:
        return signer, None, exc


class SignsMatchingOffer(unittest.TestCase):
    def test_matching_offer_signed_exactly_once(self):
        signer, result, error = attempt(challenge([good_offer()]))
        self.assertIsNone(error)
        self.assertEqual(len(signer.calls), 1)
        msg = signer.calls[0]["message"]
        domain = signer.calls[0]["domain"]
        self.assertEqual(msg["value"], 50000)
        self.assertEqual(msg["to"], CRYPTYX_PAY_TO)
        self.assertEqual(msg["validBefore"], 1_300)
        self.assertEqual(domain["chainId"], 8453)
        self.assertEqual(domain["verifyingContract"], USDC_BASE)
        header, offer = result
        payload = json.loads(base64.b64decode(header))
        self.assertEqual(payload["accepted"], offer)
        self.assertEqual(payload["payload"]["authorization"]["value"], "50000")
        self.assertTrue(payload["payload"]["signature"].startswith("0x"))

    def test_amount_below_cap_is_signed(self):
        signer, _, error = attempt(challenge([good_offer(amount="10000")]))
        self.assertIsNone(error)
        self.assertEqual(len(signer.calls), 1)

    def test_bad_first_offer_skipped_good_one_signed(self):
        signer, result, _ = attempt(challenge([good_offer(amount="999999"), good_offer()]))
        self.assertEqual(len(signer.calls), 1)
        self.assertEqual(result[1]["amount"], "50000")


REFUSED = {
    "amount above the cap": challenge([good_offer(amount="50001")]),
    "a much larger amount": challenge([good_offer(amount="5000000")]),
    "zero amount": challenge([good_offer(amount="0")]),
    "wrong token": challenge([good_offer(asset="0x036CbD53842c5426634e7929541eC2318f3dCF7e")]),
    "wrong recipient": challenge([good_offer(payTo="0x000000000000000000000000000000000000dEaD")]),
    "wrong network (Ethereum mainnet)": challenge([good_offer(network="eip155:1")]),
    "wrong network (Base Sepolia)": challenge([good_offer(network="eip155:84532")]),
    "expired window (0s)": challenge([good_offer(maxTimeoutSeconds=0)]),
    "negative window": challenge([good_offer(maxTimeoutSeconds=-60)]),
    "unbounded window (1 day)": challenge([good_offer(maxTimeoutSeconds=86400)]),
    "window not an integer": challenge([good_offer(maxTimeoutSeconds="300")]),
    "wrong scheme": challenge([good_offer(scheme="upto")]),
    "permit2 transfer method": challenge([good_offer(extra={"name": "USD Coin", "version": "2", "assetTransferMethod": "permit2"})]),
    "wrong token domain": challenge([good_offer(extra={"name": "Fake", "version": "1"})]),
    "malformed: amount not a string": challenge([good_offer(amount=50000)]),
    "malformed: amount not numeric": challenge([good_offer(amount="5e4")]),
    "malformed: missing extra": challenge([good_offer(extra=None)]),
    "malformed: offer not an object": challenge(["exact"]),
    "malformed: empty offers list": challenge([]),
    "malformed: no offers field": {"x402Version": 2, "resource": {"url": RESOURCE}},
    "malformed: challenge not an object": ["not", "a", "challenge"],
    "malformed: wrong x402 version": challenge([good_offer()], x402Version=1),
    "malformed: wrong resource": challenge([good_offer()], resource={"url": "https://evil.example/pay"}),
}


class RefusesBadOffers(unittest.TestCase):
    def test_zero_signatures(self):
        for name, ch in REFUSED.items():
            with self.subTest(name):
                signer, result, error = attempt(ch)
                self.assertEqual(len(signer.calls), 0)
                self.assertIsNone(result)
                self.assertIsInstance(error, SpendGuardError)


class ChallengeParsing(unittest.TestCase):
    def test_reads_header_then_body(self):
        ch = challenge([good_offer()])
        header = base64.b64encode(json.dumps(ch).encode()).decode()
        self.assertEqual(parse_challenge({"payment-required": header}, ""), ch)
        self.assertEqual(parse_challenge({}, json.dumps(ch)), ch)

    def test_malformed_challenge_raises(self):
        with self.assertRaises(SpendGuardError):
            parse_challenge({"payment-required": "%%%"}, "<html>")
        with self.assertRaises(SpendGuardError):
            parse_challenge({}, "[1, 2]")


class Receipts(unittest.TestCase):
    @staticmethod
    def enc(obj):
        return base64.b64encode(json.dumps(obj).encode()).decode()

    def test_receipt_states(self):
        tx = "0x" + "cd" * 32
        self.assertEqual(read_receipt(self.enc({"success": True, "transaction": tx})), {"status": "settled", "transaction": tx})
        self.assertEqual(read_receipt(self.enc({"success": False, "errorReason": "insufficient_funds"}))["status"], "failed")
        self.assertEqual(read_receipt(self.enc({"success": True}))["status"], "unknown")
        self.assertEqual(read_receipt(None)["status"], "unknown")
        self.assertEqual(read_receipt("not base64 json")["status"], "unknown")


class Formatting(unittest.TestCase):
    def test_missing_values_are_na_not_zero(self):
        self.assertEqual(pct(None), "n/a")
        self.assertEqual(num(None), "n/a")
        self.assertEqual(count(None), "n/a")
        self.assertEqual(num(float("nan")), "n/a")
        self.assertEqual(pct(0.0123), "1.23%")
        self.assertEqual(pct(0.0123, 2, signed=True), "+1.23%")
        self.assertEqual(count(0), "0")
        self.assertEqual(format_usdc(50000), "$0.05")
        self.assertEqual(format_usdc("100000"), "$0.10")
        self.assertEqual(format_usdc(None), "n/a")


if __name__ == "__main__":
    unittest.main()
