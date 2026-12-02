from decimal import Decimal, localcontext

from django.template import Context, Template
from django.test import SimpleTestCase

from core.display_numbers import grouped_number


class NumberDisplayTests(SimpleTestCase):
    def test_exact_display(self):
        cases = [(10000, "10\u00a0000"), (1234567, "1\u00a0234\u00a0567"),
                 (Decimal("1234567.5000"), "1\u00a0234\u00a0567,5"),
                 (Decimal("-10000.0001"), "-10\u00a0000,0001"),
                 (0, "0"), (None, "—"), ("", "—"), ("неизвестно", "неизвестно")]
        for value, expected in cases:
            with self.subTest(value=value):
                self.assertEqual(grouped_number(value), expected)

    def test_decimal_context_does_not_round(self):
        with localcontext() as context:
            context.prec = 3
            self.assertEqual(grouped_number(Decimal("123456789.123456")), "123\u00a0456\u00a0789,123456")

    def test_template_output_only(self):
        rendered = Template('{% load number_display %}{{ quantity|ru_number }}|{{ year|stringformat:"d" }}|{{ pk|stringformat:"d" }}|<input value="{{ raw }}">').render(
            Context(dict(quantity=Decimal("10000.25"), year=2026, pk=12345, raw="10000.25")))
        self.assertEqual(rendered, '10\u00a0000,25|2026|12345|<input value="10000.25">')
