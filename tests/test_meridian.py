import contextlib
import io
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import meridian  # noqa: E402

BROKEN = (ROOT / "examples" / "shop.mer").read_text()
FIXED = (ROOT / "examples" / "shop-fixed.mer").read_text()


def broken_promises(source):
    return [f.promise for f in meridian.check(meridian.parse(source))]


class Parsing(unittest.TestCase):
    def test_example_parses(self):
        system = meridian.parse(BROKEN)
        self.assertEqual(system.sites, {"Brussels": 4, "Ghent": 4})
        self.assertEqual(system.databases["OrdersDB"], ["Brussels"])
        self.assertTrue(system.services["Payments"].outside)
        self.assertEqual(system.services["Orders"].needs, ["OrdersDB", "Payments"])
        self.assertEqual(len(system.promises), 2)

    def test_unknown_name_is_an_error_with_a_line(self):
        with self.assertRaisesRegex(meridian.MeridianError, "line 1.*Nope"):
            meridian.parse("database DB in Nope")

    def test_unknown_statement_is_an_error(self):
        with self.assertRaisesRegex(meridian.MeridianError, "line 2"):
            meridian.parse("service P outside\nwibble")

    def test_unclosed_block_is_an_error(self):
        with self.assertRaises(meridian.MeridianError):
            meridian.parse("site A { rack x2 { server x1 }")

    def test_stray_character_is_an_error(self):
        with self.assertRaisesRegex(meridian.MeridianError, "line 1"):
            meridian.parse("service P outside;")

    def test_service_loop_is_an_error(self):
        with self.assertRaisesRegex(meridian.MeridianError, "loop"):
            meridian.parse("site S { rack x2 { server x1 } }\n"
                           "service A x1 across racks { needs B }\n"
                           "service B x1 across racks { needs A }")


class Checking(unittest.TestCase):
    def test_database_in_one_site_breaks_the_site_promise_only(self):
        failures = meridian.check(meridian.parse(BROKEN))
        self.assertEqual([f.promise for f in failures], ["Checkout works when Brussels down"])
        self.assertIn("OrdersDB only lives in Brussels", failures[0].reason)
        self.assertIn("Ghent", failures[0].fix)

    def test_fixed_example_keeps_every_promise(self):
        self.assertEqual(broken_promises(FIXED), [])

    def test_missing_fallback_for_outside_service(self):
        source = FIXED.replace("ok becomes queued when Payments down", "")
        source = source.replace("queued becomes ok when Payments back", "")
        source = source.replace('when Orders queued: "Order received, payment follows"', "")
        source += "\npromise Checkout works when Payments down"
        self.assertEqual(broken_promises(source), ["Checkout works when Payments down"])

    def test_fallback_keeps_the_promise(self):
        self.assertEqual(broken_promises(FIXED + "\npromise Checkout works when Payments down"), [])

    def test_single_instance_breaks_the_rack_promise(self):
        source = FIXED.replace("Orders x4", "Orders x1")
        self.assertIn("Checkout works when any rack down", broken_promises(source))

    def test_instances_are_spread_over_sites(self):
        source = FIXED.replace("Orders x4", "Orders x2")
        self.assertEqual(broken_promises(source), [])

    def test_one_rack_site_cannot_survive_a_rack(self):
        source = ("site S { rack x1 { server x1 } }\ndatabase D in S\n"
                  "service A x2 across racks { needs D }\n"
                  "screen P { button Go calls A }\n"
                  "promise P works when any rack down")
        self.assertEqual(broken_promises(source), ["P works when any rack down"])


class Wireframes(unittest.TestCase):
    def test_one_frame_per_state(self):
        frames = meridian.wireframes(meridian.parse(FIXED))
        self.assertIn("Checkout: everything up", frames)
        self.assertIn("Checkout: Payments down", frames)
        self.assertIn("Order received, payment follows", frames)
        self.assertIn("Checkout: OrdersDB down", frames)
        self.assertIn("NOT HANDLED", frames)


class CommandLine(unittest.TestCase):
    def run_cli(self, name):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = meridian.main([str(ROOT / "examples" / name)])
        return code, out.getvalue()

    def test_broken_promise_does_not_compile(self):
        code, out = self.run_cli("shop.mer")
        self.assertEqual(code, 1)
        self.assertIn("Broken promise: Checkout works when Brussels down", out)
        self.assertNotIn("everything up", out)

    def test_kept_promises_compile_and_admit_timing_is_unchecked(self):
        code, out = self.run_cli("shop-fixed.mer")
        self.assertEqual(code, 0)
        self.assertIn("everything up", out)
        self.assertIn("60s is not checked", out)


if __name__ == "__main__":
    unittest.main()
