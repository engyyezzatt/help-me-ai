from helpmeai.config import Settings, load_settings, save_settings


def test_settings_round_trip():
    assert load_settings() == Settings()
    save_settings(Settings(api_key="sk-test", model="claude-sonnet-5-5", effort="high"))
    assert load_settings() == Settings(api_key="sk-test", model="claude-sonnet-5-5", effort="high")
