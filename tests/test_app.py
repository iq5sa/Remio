from jood_tv_remote import APP_NAME, APP_ORG, AdbError


def test_application_identity():
    assert APP_ORG == "JoodTools"
    assert APP_NAME == "JoodTVRemote"


def test_adb_error_is_a_runtime_error():
    error = AdbError("ADB unavailable")

    assert isinstance(error, RuntimeError)
    assert str(error) == "ADB unavailable"
