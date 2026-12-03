import unittest
from services.coingecko_service import CoinGecko
from services.live_market_service import LiveMarketService

class TestLivePlatform(unittest.TestCase):
    def setUp(self):
        self.cg = CoinGecko()
        self.service = LiveMarketService.get_instance()

    def test_coingecko_auth_headers(self):
        # Verify base URL and demo key header format
        self.assertEqual(self.cg.root, "https://api.coingecko.com/api/v3")
        self.assertIn("x-cg-demo-api-key", self.cg.headers)
        self.assertTrue(self.cg.headers["x-cg-demo-api-key"].startswith("CG-"))

    def test_coin_id_resolution(self):
        self.assertEqual(CoinGecko.resolve_coin_id("BTC"), "bitcoin")
        self.assertEqual(CoinGecko.resolve_coin_id("BTC-USD"), "bitcoin")
        self.assertEqual(CoinGecko.resolve_coin_id("ETH"), "ethereum")
        self.assertEqual(CoinGecko.resolve_coin_id("SOL-USD"), "solana")

    def test_order_book_generation(self):
        self.service._generate_order_book(74750.0, levels=6)
        ob = self.service.order_book
        self.assertEqual(len(ob["asks"]), 6)
        self.assertEqual(len(ob["bids"]), 6)
        self.assertGreater(ob["spread"], 0)
        # Lowest ask should be greater than highest bid
        self.assertGreater(ob["asks"][-1][0], ob["bids"][0][0])

    def test_live_market_tick_emission(self):
        events_received = []
        def listener(evt, data):
            events_received.append((evt, data))

        self.service.register_listener(listener)
        self.service._execute_micro_tick()
        self.service.unregister_listener(listener)

        event_types = [e[0] for e in events_received]
        self.assertIn("TRADE", event_types)
        self.assertIn("ORDERBOOK", event_types)
        self.assertIn("TICK", event_types)

if __name__ == "__main__":
    unittest.main()
