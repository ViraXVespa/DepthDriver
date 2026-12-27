"""The studio Hardware surface's request-shape contracts (#1860):
a bad body shape answers 400 in plain words, never a bare 500
(split out of test_hardware.py, DD #2023). The practice and real
mode flows stay in test_hardware; these judge the shapes."""
import unittest

from tests.helpers import GameCase
from tests.unit.test_hardware import new_profile_body

from depthdriver.config.load import load_game
from depthdriver.studio.server import make_api

class ProfileShapeContract(GameCase):
    """Issue #1860: POST /hardware/profiles answers 400 for a bad shape.

    The route used to call .get on each pick and on offload, so a string,
    a list of strings, or a null in the list raised AttributeError and the
    client got a bare 500. These go through the API handle: an uncaught
    error fails the test instead of coming back as a status.
    """

    def setUp(self):
        super().setUp()
        self.api = make_api(load_game(self.root), True)

    def post(self, body: dict) -> tuple[int, dict]:
        return self.api.handle("POST", "/api/studio/hardware/profiles", body)

    def test_a_valid_body_is_saved(self):
        code, out = self.post(new_profile_body())
        self.assertEqual(code, 200, out)
        self.assertEqual(out["created"], "5gb")
        self.assertTrue((self.api.b.hw_profiles_dir() / "5gb.toml").is_file())

    def test_picks_must_be_a_list_of_objects(self):
        for picks in ("still", ["still"], {"kind": "still"}, [None], 8):
            code, out = self.post(new_profile_body(picks=picks))
            self.assertEqual((code, out.get("error")), (400, "picks must be a list of objects"), (picks, out))

    def test_offload_must_be_an_object(self):
        for offload in ("cpu", ["cpu"], 1):
            code, out = self.post(new_profile_body(offload=offload))
            self.assertEqual((code, out.get("error")), (400, "offload must be an object"), (offload, out))

    def test_a_left_out_field_is_empty_not_a_crash(self):
        code, out = self.post(new_profile_body(picks=None))
        self.assertEqual(code, 400, out)
        self.assertIn("pick at least one setup", out["error"])
        body = new_profile_body()
        del body["offload"]
        code, out = self.post(body)
        self.assertEqual(code, 200, out)
        self.assertEqual(out["created"], "5gb")


class DownloadShapeContract(GameCase):
    """Issue #1860: a download's setups and accepted are lists of strings.

    A string used to be walked character by character and answered as
    unknown setup names. The shape is refused up front, in plain words,
    and a well-shaped body still reaches the checks it always did.
    """

    def setUp(self):
        super().setUp()
        self.api = make_api(load_game(self.root), False)

    def post(self, body: dict) -> tuple[int, dict]:
        return self.api.handle("POST", "/api/studio/hardware/download", body)

    def test_setups_must_be_a_list_of_strings(self):
        for setups in ("klein-base-4b", [1], [None], {"id": "klein-base-4b"}):
            code, out = self.post({"setups": setups})
            self.assertEqual((code, out.get("error")), (400, "setups must be a list of strings"), (setups, out))

    def test_accepted_must_be_a_list_of_strings(self):
        for accepted in ("https://example.test/license", [1], [None]):
            code, out = self.post({"setups": ["klein-base-4b"], "accepted": accepted})
            self.assertEqual((code, out.get("error")), (400, "accepted must be a list of strings"), (accepted, out))

    def test_a_valid_body_still_reaches_the_later_checks(self):
        code, out = self.post({"setups": ["klein-base-4b"]})
        self.assertEqual(code, 400, out)
        self.assertIn("models folder is not set", out["error"])
        code, out = self.post({"setups": ["not-a-setup"]})
        self.assertEqual(code, 400, out)
        self.assertEqual(out["error"], "no model setup 'not-a-setup'")
        models_dir = self.root / "models"
        models_dir.mkdir()
        self.api.b._hw_models_dir = lambda: models_dir  # type: ignore[method-assign]
        code, out = self.post({"setups": ["krea2-turbo"], "accepted": []})
        self.assertEqual(code, 400, out)
        self.assertIn("License check first", out["error"])
        self.assertFalse(self.api.b._hw_download_state()["running"])


if __name__ == "__main__":
    unittest.main()
