import unittest
from decimal import Decimal
from pricing import discounted


class PricingTests(unittest.TestCase):
    def test_regular(self):
        self.assertEqual(discounted(Decimal("19.90"), 10), Decimal("17.91"))

    def test_precision(self):
        price = Decimal("19.900")
        self.assertEqual(discounted(price, 0).as_tuple(), price.as_tuple())
