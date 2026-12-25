import unittest
from scripts.build_site_catalog import updated_route_archive


class CatalogRouteArchiveTest(unittest.TestCase):
    def test_removed_and_returned(self):
        def product(id):
            return {"id": id, "name": "Товар"}
        self.assertEqual(updated_route_archive(
            [product("active"), product("removed")],
            [product("active"), product("returned"), product("new")],
            ["old", "returned", "old"]
        ), ["old", "removed"])

    def test_invalid_manifest_is_not_silently_lost(self):
        with self.assertRaises(ValueError):
            updated_route_archive([], [], [None])


if __name__ == "__main__":
    unittest.main()
