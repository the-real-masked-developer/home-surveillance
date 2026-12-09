from homesurv.notifier import rfc2047


def test_rfc2047_ascii_untouched():
    assert rfc2047("Direct") == "Direct"


def test_rfc2047_utf8_encoded():
    enc = rfc2047("Mouvement détecté")
    assert enc.startswith("=?UTF-8?B?") and enc.endswith("?=")
    enc.encode("latin-1")
