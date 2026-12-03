from django.test import SimpleTestCase

from apps.trips.annapurna_offer import annapurna_quote


class AnnapurnaOfferTests(SimpleTestCase):
    def test_quotes_for_each_joining_point(self):
        for city, total, advance in [("Pokhara", 22000, 6600),
                                     ("Gorakhpur", 26000, 7800),
                                     ("Delhi", 30000, 9000)]:
            with self.subTest(city=city):
                quote = annapurna_quote(city, 2)
                self.assertEqual(quote["total"], total * 2)
                self.assertEqual(quote["advance"], advance * 2)
                self.assertEqual(quote["balance"], (total - advance) * 2)

    def test_invalid_traveller_count_is_rejected(self):
        for value in (0, -1, 1.5, True):
            with self.subTest(value=value), self.assertRaises(ValueError):
                annapurna_quote("Pokhara", value)
