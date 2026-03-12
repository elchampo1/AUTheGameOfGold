#!/usr/bin/env python3

import unittest

import au_standard_backend as backend
import au_standard_sim as simmod


class BackendTests(unittest.TestCase):
    def test_bot_registry_has_required_bots(self):
        self.assertIn("ScarcityRegime", backend.BOT_REGISTRY)
        self.assertIn("UpgradeROI_v4", backend.BOT_REGISTRY)

    def test_create_game_seat_assignment(self):
        gm = backend.GameManager()
        bot_ids = ["UpgradeROI", "ScarcityRegime", "Balanced", "UpgradeROI_v4"]
        session = gm.create_game(seed=12345, human_seat=2, bot_ids_by_seat=bot_ids)

        self.assertEqual(session.human_seat, 2)
        self.assertEqual(session.sim.s.players[2].bot_name, backend.HumanSeatBot.name)
        self.assertEqual(session.sim.s.players[0].bot_name, "UpgradeROI")
        self.assertEqual(session.sim.s.players[1].bot_name, "ScarcityRegime")
        self.assertEqual(session.sim.s.players[3].bot_name, "UpgradeROI_v4")

    def test_create_game_accepts_dict_bot_map(self):
        gm = backend.GameManager()
        bot_ids = {"0": "UpgradeROI", "1": "ScarcityRegime", "2": "Balanced", "3": "UpgradeROI_v4"}
        session = gm.create_game(seed=777, human_seat=0, bot_ids_by_seat=bot_ids)
        self.assertEqual(session.sim.s.players[0].bot_name, backend.HumanSeatBot.name)
        self.assertEqual(session.sim.s.players[1].bot_name, "ScarcityRegime")

    def test_illegal_or_noop_bot_choice_falls_back_to_legal(self):
        class IllegalNoopBot(simmod.BaseBot):
            name = "IllegalNoopBot"

            def choose_main_action(self, sim, pid, legal):
                return simmod.Action("EXCHANGE_BUY", 1)

        backend.BOT_REGISTRY[IllegalNoopBot.name] = IllegalNoopBot
        try:
            gm = backend.GameManager()
            bot_ids = [IllegalNoopBot.name, "UpgradeROI", "UpgradeROI", "UpgradeROI"]
            session = gm.create_game(seed=999, human_seat=1, bot_ids_by_seat=bot_ids)

            # Force EXCHANGE_BUY to be illegal/no-op for seat 0.
            session.sim.s.gold_supply_remaining = 0
            session.sim.s.players[0].cash = max(session.sim.s.players[0].cash, session.sim.spot_price() + 1000)

            before = session.sim._state_fingerprint()
            result = session.step()
            after = session.sim._state_fingerprint()

            self.assertEqual(result["stop_reason"], "stepped")
            self.assertNotEqual(before, after)
            self.assertGreaterEqual(session.sim.s.players[0].illegal_blocked_total, 1)
            self.assertTrue(any("blocked illegal" in line for line in result["logs"]))
        finally:
            backend.BOT_REGISTRY.pop(IllegalNoopBot.name, None)


if __name__ == "__main__":
    unittest.main()
