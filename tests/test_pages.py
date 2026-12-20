"""Tests for frontend HTML page routes, templates, and static assets."""
from tests.base import ApiTestCase


class FrontendPagesTests(ApiTestCase):
    def test_public_pages_render_for_guests(self):
        for path, expected_text in (
            ("/", "Illuminate the hidden language of your dreams"),
            ("/login", "Welcome back"),
            ("/register", "Create your sanctuary"),
        ):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200, path)
            self.assertIn("text/html", response.content_type)
            self.assertIn(expected_text, response.get_data(as_text=True))

    def test_protected_pages_redirect_guests_to_login(self):
        protected_paths = (
            "/profile",
            "/dreams",
            "/dreams/favorites",
            "/dreams/new",
            "/dreams/1",
            "/dreams/1/edit",
            "/dreams/1/interpretation",
            "/analytics",
        )
        for path in protected_paths:
            response = self.client.get(path)
            self.assertEqual(response.status_code, 302, path)
            self.assertTrue(response.headers["Location"].startswith("/login?next="), path)

    def test_auth_pages_reject_external_next_urls(self):
        for bad_next in ("https://evil.example/phish", "//evil.example/phish"):
            response = self.client.get(f"/login?next={bad_next}")
            self.assertEqual(response.status_code, 200)
            html = response.get_data(as_text=True)
            self.assertIn('data-next-url="/dreams"', html)
            self.assertNotIn("evil.example", html)

    def test_authenticated_user_can_render_all_app_pages(self):
        alice = self.make_user("alice")
        self.log_in(alice.id)

        # Auth pages redirect logged-in users to the journal
        for auth_path in ("/login", "/register"):
            resp = self.client.get(auth_path)
            self.assertEqual(resp.status_code, 302, auth_path)
            self.assertEqual(resp.headers["Location"], "/dreams")

        authenticated_pages = (
            ("/", "Open My Journal"),
            ("/profile", "Your Dreamer Profile"),
            ("/dreams", "Your Dream Journal"),
            ("/dreams/favorites", "Favorite Dreams"),
            ("/dreams/new", "Record a New Dream"),
            ("/dreams/42", "Dream Entry"),
            ("/dreams/42/edit", "Edit Your Dream"),
            ("/dreams/42/interpretation", "AI Dream Interpretation Studio"),
            ("/analytics", "Dream Analytics Dashboard"),
        )
        for path, expected_text in authenticated_pages:
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200, path)
            html = response.get_data(as_text=True)
            self.assertIn(expected_text, html)
            self.assertIn("alice", html)

    def test_static_css_and_js_assets_are_served(self):
        assets = (
            "/static/css/theme.css",
            "/static/css/main.css",
            "/static/css/pages.css",
            "/static/js/api.js",
            "/static/js/ui.js",
            "/static/js/app.js",
            "/static/js/pages/auth.js",
            "/static/js/pages/profile.js",
            "/static/js/pages/journal.js",
            "/static/js/pages/dream_form.js",
            "/static/js/pages/dream_detail.js",
            "/static/js/pages/interpretation.js",
            "/static/js/pages/analytics.js",
        )
        for asset_path in assets:
            response = self.client.get(asset_path)
            self.assertEqual(response.status_code, 200, asset_path)
            response.close()
