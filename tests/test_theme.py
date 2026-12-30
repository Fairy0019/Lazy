from lazyquiz.gui import theme


def test_apply_theme_switches_palette_globals():
    try:
        assert theme.apply_theme("dark") == "dark"
        assert theme.is_dark()
        assert theme.BG == theme.DARK["BG"]
        assert theme.SURFACE == theme.DARK["SURFACE"]
        assert theme.TEXT == theme.DARK["TEXT"]
        assert theme.PRIMARY_SOFT == theme.DARK["PRIMARY_SOFT"]

        assert theme.apply_theme("light") == "light"
        assert not theme.is_dark()
        assert theme.BG == theme.LIGHT["BG"]
        assert theme.SURFACE == theme.LIGHT["SURFACE"]

        # Unknown values fall back to light.
        assert theme.apply_theme("neon") == "light"
        assert theme.current_theme() == "light"
    finally:
        theme.apply_theme("light")


def test_palettes_have_the_same_tokens_and_icon_colors_differ():
    assert set(theme.LIGHT) == set(theme.DARK)
    try:
        theme.apply_theme("light")
        light_icons = theme.mode_icon_colors()
        theme.apply_theme("dark")
        dark_icons = theme.mode_icon_colors()
        assert set(light_icons) == set(dark_icons) == {"quick", "sequential", "random", "exam", "wrong", "recite"}
        assert light_icons != dark_icons
    finally:
        theme.apply_theme("light")
