import unittest
from unittest.mock import Mock, call, patch

from google_maps import google_maps_shared_coordinates


class GoogleMapsShareTests(unittest.TestCase):
    def test_coordinate_links_are_parsed_without_network(self):
        examples = [
            "https://www.google.com/maps/search/?api=1&query=30.0444%2C31.2357",
            "https://maps.google.com/?q=loc%3A30.0444%2C31.2357",
            "https://www.google.com.eg/maps/place/30.0444,31.2357",
            "https://www.google.com/maps/@30.0444,31.2357,15z",
            "https://www.google.com/maps/place/Dropped+Pin/@30.0444,31.2357,15z",
            "https://maps.google.com/?ll=30.0444,31.2357",
        ]
        with patch("google_maps.HTTPSConnection") as connection:
            for url in examples:
                with self.subTest(url=url):
                    self.assertEqual(google_maps_shared_coordinates(url), (30.0444, 31.2357))
            connection.assert_not_called()

    def test_named_selected_place_uses_pin_instead_of_viewport(self):
        url = "https://www.google.com/maps/place/Tahrir+Square/@30.05,31.23,15z/data=!4m5!8m2!3d30.0444!4d31.2357!16sEX"
        self.assertEqual(google_maps_shared_coordinates(url), (30.0444, 31.2357))

    def test_rejects_non_pin_and_untrusted_links_without_requests(self):
        examples = [
            "https://www.google.com/maps/place/Tahrir+Square/@30.05,31.23,15z",
            "https://www.google.com/maps/dir/30,31/31,32/@30,31,15z",
            "https://www.google.com/maps/search/?q=91,31",
            "https://www.google.com/maps/search/?query=30,31&q=31,32",
            "https://www.google.com/maps/place/Tahrir/data=!3d30!4d31!3d31!4d32",
            "https://www.google.com/maps/preview/?q=Tahrir&ll=30,31",
            "https://www.google.com/url?q=30,31",
            "https://maps.app.goo.gl.evil.example/ABCD",
            "https://maps.app.goo.gl@127.0.0.1/ABCD",
            "https://maps.app.goo.gl:443/ABCD",
            "موقع البلاغ https://maps.app.goo.gl/ABCD",
        ]
        with patch("google_maps.HTTPSConnection") as connection:
            for url in examples:
                with self.subTest(url=url):
                    with self.assertRaises(ValueError):
                        google_maps_shared_coordinates(url)
            connection.assert_not_called()

    def test_short_redirect_does_not_forward_query_or_fetch_long_url(self):
        first = Mock()
        first.getresponse.return_value.status = 302
        first.getresponse.return_value.getheader.return_value = "https://goo.gl/maps/WXYZ?ignored=1"
        second = Mock()
        second.getresponse.return_value.status = 301
        second.getresponse.return_value.getheader.return_value = (
            "https://www.google.com/maps/search/?api=1&query=30.0444%2C31.2357"
        )
        with patch("google_maps.HTTPSConnection", side_effect=[first, second]) as connection:
            url = "https://maps.app.goo.gl/ABCD?g_st=ic&ignored=1#discard"
            self.assertEqual(google_maps_shared_coordinates(url), (30.0444, 31.2357))
        self.assertEqual([c.args[0] for c in connection.call_args_list], ["maps.app.goo.gl", "goo.gl"])
        first.request.assert_called_once_with("HEAD", "/ABCD")
        second.request.assert_called_once_with("HEAD", "/maps/WXYZ")
        first.getresponse.return_value.read.assert_not_called()
        second.getresponse.return_value.read.assert_not_called()

    def test_short_redirect_never_follows_untrusted_target(self):
        with patch("google_maps.HTTPSConnection") as connection:
            response = connection.return_value.getresponse.return_value
            response.status = 302
            response.getheader.return_value = "https://127.0.0.1/private"
            with self.assertRaisesRegex(ValueError, "رابط Google Maps المختصر"):
                google_maps_shared_coordinates("https://maps.app.goo.gl/ABCD")
            self.assertEqual(connection.call_count, 1)

    def test_short_redirect_stops_on_loop_and_limits_hops(self):
        with patch("google_maps.HTTPSConnection") as connection:
            response = connection.return_value.getresponse.return_value
            response.status = 302
            response.getheader.return_value = "/ABCD?different=1"
            with self.assertRaises(ValueError):
                google_maps_shared_coordinates("https://maps.app.goo.gl/ABCD")
            self.assertEqual(connection.call_count, 1)
            connection.reset_mock()
            response.getheader.side_effect = ["/EFGH", "/IJKL", "/MNOP"]
            with self.assertRaises(ValueError):
                google_maps_shared_coordinates("https://maps.app.goo.gl/ABCD")
            self.assertEqual(connection.return_value.request.call_args_list, [
                call("HEAD", "/ABCD"), call("HEAD", "/EFGH"), call("HEAD", "/IJKL"),
            ])

    def test_timeout_message_does_not_expose_provider_details(self):
        with patch("google_maps.HTTPSConnection", side_effect=TimeoutError("private test details")):
            with self.assertRaises(ValueError) as error:
                google_maps_shared_coordinates("https://maps.app.goo.gl/ABCD")
        self.assertNotIn("private test details", str(error.exception))
