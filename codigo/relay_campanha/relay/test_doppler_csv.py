import json
import pathlib
import types
import unittest
from unittest import mock

import doppler_csv
import relay_panel

ROOT = pathlib.Path(__file__).resolve().parent
TEXT = "elapsed_s,doppler_hz,range_rate_m_s\n0,100,-1\n1,0,0\n2,-100,1\n"
TEXT_POWER = ("elapsed_s,doppler_hz,relative_path_loss_db,fspl_db,range_km,elevation_deg\n"
              "0,100,0,120,500,10\n1,0,6,126,700,20\n2,-100,12,132,900,30\n")


class CSVTests(unittest.TestCase):
    def test_real_pass_and_relative_time(self):
        passage = doppler_csv.Pass((ROOT.parent / "pass_005.csv").read_text())
        info = passage.summary()
        self.assertEqual(info["points"], 518)
        self.assertEqual(info["duration_s"], 517)
        self.assertAlmostEqual(info["inferred_carrier_hz"], 868100000)
        self.assertAlmostEqual(passage.sample(0), 20704.496119309326)
        message = doppler_csv.profile_message(passage.points())
        self.assertLess(len(message.encode()), 60000)
        self.assertEqual(message.splitlines()[0], "profile_hold zero")

    def test_crop_interpolates_boundaries_and_accelerates(self):
        points = doppler_csv.Pass(TEXT).points(.25, 1.75, 10, "uplink")
        self.assertEqual(points, [(0, 75, 0), (.075, 0, 0), (.15, -75, 0)])

    def test_carrier_recalculation_and_direction(self):
        passage = doppler_csv.Pass(TEXT, carrier_hz=299792458)
        self.assertEqual(passage.sample(0), 1)
        self.assertEqual(passage.points(direction="invert")[0], (0, 1, -1))
        self.assertEqual(doppler_csv.directions(100, "downlink"), (0, 100))

    def test_validation(self):
        for text in ("elapsed_s,doppler_hz\n0,1\n0,2\n",
                     "elapsed_s,doppler_hz\n0,nan\n1,2\n",
                     "elapsed_s,wrong\n0,1\n1,2\n"):
            with self.assertRaises(ValueError):
                doppler_csv.Pass(text)
        passage = doppler_csv.Pass(TEXT)
        for kwargs in ({"speedup": 0}, {"start": 1, "stop": 1}, {"stop": 3}):
            with self.assertRaises(ValueError):
                passage.points(**kwargs)
        with self.assertRaises(ValueError):
            passage.sample(-1)

    def test_oversized_profile_rejected_before_send(self):
        passage = doppler_csv.Pass((ROOT.parent / "pass_005.csv").read_text())
        msg, points = doppler_csv.build_profile(passage.points(direction="both"))
        self.assertLess(len(msg.encode()), doppler_csv.MAX_DATAGRAM)
        self.assertLess(len(points), 518)
        with self.assertRaisesRegex(ValueError, "datagrama UDP"):
            doppler_csv.build_profile([(i, 100000.123456, -100000.123456) for i in range(50000)])

    def test_power_profile_serializes_optional_columns(self):
        passage = doppler_csv.Pass(TEXT_POWER)
        info = passage.summary()
        self.assertTrue(info["has_power_profile"])
        self.assertAlmostEqual(info["min_amplitude_scale"], 10 ** (-12 / 20))
        points = passage.points(direction="uplink", power_mode="relative")
        self.assertEqual(len(points[0]), 6)
        msg, sent = doppler_csv.build_profile(points)
        self.assertIn("0 100 0 1 0 120", msg)
        self.assertEqual(sent[1][3], 10 ** (-6 / 20))


class PanelTests(unittest.TestCase):
    def setUp(self):
        args = types.SimpleNamespace(conf=str(ROOT / "relay.conf"), cmd=None,
                                     udp_host="127.0.0.1", csv=None)
        with mock.patch.object(relay_panel.Manager, "poll"):
            self.manager = relay_panel.Manager(args)

    def test_preview_never_sends_commands(self):
        with mock.patch.object(self.manager, "udp") as udp:
            result = self.manager.csv_pass({"text": TEXT, "name": "pass.csv"})
            self.assertEqual(result["csv"]["duration_s"], 2)
            udp.assert_not_called()
            json.dumps(self.manager.state())

    def test_power_preview_uses_extended_profile(self):
        with mock.patch.object(self.manager, "udp") as udp:
            result = self.manager.csv_pass({"text": TEXT_POWER, "name": "power.csv",
                                            "power_mode": "absolute"})
            self.assertTrue(result["csv"]["power_applied"])
            self.assertIn("min_predicted_prx_dbm", result["csv"])
            udp.assert_not_called()

    def test_dynamic_load_then_start_and_failure_keeps_stopped(self):
        with mock.patch.object(self.manager, "udp", side_effect=["OK 3 pontos", "OK"]) as udp:
            result = self.manager.csv_pass({"text": TEXT, "action": "dynamic"})
            self.assertEqual(result["msg"], "OK")
            self.assertTrue(udp.call_args_list[0].args[0].startswith("profile_hold zero\n"))
            self.assertEqual(udp.call_args_list[1].args[0], "start")
        with mock.patch.object(self.manager, "udp", return_value="ERR comandos") as udp:
            result = self.manager.csv_pass({"action": "dynamic"})
            self.assertEqual(result["msg"], "ERR comandos")
            self.assertEqual(udp.call_count, 1)

    def test_static_interpolated_and_pause(self):
        with mock.patch.object(self.manager, "udp", return_value="OK") as udp:
            self.manager.csv_pass({"text": TEXT, "action": "static", "at": .5, "direction": "uplink"})
            self.assertEqual(udp.call_args.args[0], "static 50 0")
            self.manager.profile_control("pause")
            self.assertEqual(udp.call_args.args[0], "pause")


if __name__ == "__main__":
    unittest.main()
