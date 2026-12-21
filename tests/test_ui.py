import os
from app.ui import add_button

class FakeBuilder:
    def __init__(self):
        self.kwargs = None
    def button(self, **kwargs):
        self.kwargs = kwargs

def test_add_button_sets_custom_emoji_id(monkeypatch):
    monkeypatch.setenv("EMOJI_PROFILE_ID", "5267014542222723292")
    builder = FakeBuilder()
    add_button(builder, "profile", "Профиль", callback_data="profile")
    assert builder.kwargs["icon_custom_emoji_id"] == "5267014542222723292"
    assert builder.kwargs["callback_data"] == "profile"

def test_add_button_omits_missing_custom_emoji(monkeypatch):
    monkeypatch.delenv("EMOJI_ADMIN_ID", raising=False)
    builder = FakeBuilder()
    add_button(builder, "admin", "Администраторы", callback_data="admins")
    assert "icon_custom_emoji_id" not in builder.kwargs
