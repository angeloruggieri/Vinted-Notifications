import os
import shutil
import sqlite3
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# test_user_agents points db at a throwaway database, so it has to be imported first
from test_user_agents import db

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOW = int(time.time())


def setUpModule():
    # its own directory: the one of test_user_agents is removed when that module finishes
    db.DB_PATH = os.path.join(tempfile.mkdtemp(), "vetrina.db")


def tearDownModule():
    shutil.rmtree(os.path.dirname(db.DB_PATH), ignore_errors=True)


def seed():
    """A fresh database: query 1 has ten items averaging about 93, query 2 none."""
    if os.path.exists(db.DB_PATH):
        os.remove(db.DB_PATH)
    cwd = os.getcwd()
    os.chdir(ROOT)
    try:
        db.create_or_update_sqlite_db("initial_db.sql")
        db.ensure_schema()
    finally:
        os.chdir(cwd)
    con = sqlite3.connect(db.DB_PATH)
    for name in ("Jackets", "Empty"):
        con.execute("INSERT INTO queries(query,query_name,user_id,push) VALUES(?,?,0,1)",
                    ("https://www.vinted.it/catalog?search_text=" + name, name))
    prices = [50, 70, 100, 100, 100, 100, 100, 100, 100, 110]
    for n, price in enumerate(prices, 1):
        photo = "" if n == 1 else f"https://img.example/{n}.jpg"
        con.execute("INSERT INTO items(item,title,price,currency,timestamp,photo_url,query_id,user_id) "
                    "VALUES(?,?,?,?,?,?,1,0)", (n, f"item {n}", price, "EUR", NOW - 1000 + n, photo))
    con.commit()
    con.close()


class DataTest(unittest.TestCase):
    def setUp(self):
        seed()

    def test_deal_sort_puts_the_deepest_discount_first(self):
        rows, total = db.search_items(0, limit=5, deals_only=True, sort="deal")
        self.assertEqual((total, [r[0] for r in rows]), (2, [1, 2]))

    def test_thumbnails_are_the_newest_photos_per_query(self):
        self.assertEqual(db.get_query_thumbnails(0),
                         {1: [f"https://img.example/{n}.jpg" for n in (10, 9, 8, 7)]})
        self.assertEqual(db.get_query_thumbnails(99), {})


class MoneyTest(unittest.TestCase):
    def test_format(self):
        from web_ui_plugin.money import format_money
        self.assertEqual(format_money(31.9, "EUR", "it"), "31,90 €")
        self.assertEqual(format_money(31.9, "EUR", "en"), "€31.90")
        self.assertEqual(format_money("1234.5", "GBP", "it"), "1.234,50 £")
        self.assertEqual(format_money(31.9, "XXX", "it"), "31,90 XXX")
        self.assertEqual(format_money(None, "EUR", "it"), "")
        self.assertEqual(format_money("abc", "EUR", "it"), "abc €")


class PagesTest(unittest.TestCase):
    """Every restyled page renders, with data and with an empty account."""

    PAGES = ("/", "/items", "/items/fragment", "/queries")

    @classmethod
    def setUpClass(cls):
        seed()
        import core
        core.check_version = lambda *a, **k: (True, "1", "1", "")
        from web_ui_plugin import web_ui
        cls.client = web_ui.app.test_client()

    def get(self, path):
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200, path)
        return response.get_data(as_text=True)

    def test_pages_with_data(self):
        seed()
        pages = {p: self.get(p) for p in self.PAGES}
        self.assertIn('class="hero"', pages["/"])
        self.assertIn("is-deal", pages["/items/fragment"])
        self.assertIn('class="q-strip"', pages["/queries"])

    def test_notification_page_initialises_its_card(self):
        self.assertIn("vnSheetInit(document.querySelector('.lc-card'))", self.get("/open?u=https://www.vinted.it/items/1"))

    def test_items_offer_a_square_view(self):
        seed()
        self.assertIn('id="squareViewBtn"', self.get("/items/fragment"))

    def test_add_button_stays_under_the_save_bar(self):
        # Bootstrap gives input-group buttons z-index 2: the sticky save bar must be above that
        with open(os.path.join(ROOT, "web_ui_plugin/static/css/vetrina.css"), encoding="utf-8") as css:
            self.assertIn(".savebar { z-index: 10; }", css.read())

    def test_pages_when_empty(self):
        seed()
        con = sqlite3.connect(db.DB_PATH)
        con.execute("DELETE FROM items")
        con.execute("DELETE FROM queries")
        con.commit()
        con.close()
        pages = {p: self.get(p) for p in self.PAGES}
        self.assertNotIn('class="hero"', pages["/"])


if __name__ == "__main__":
    unittest.main()
