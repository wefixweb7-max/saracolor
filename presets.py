"""The six original SARACOLOR presets. Values are exactly as specified and must not be modified."""
import re

from app.schemas.filter_schema import FilterPreset


def slugify(name: str) -> str:
    return re.sub(r"[\s_\-]+", "-", name.strip().lower())


def _p(**kw) -> FilterPreset:
    return FilterPreset(id=slugify(kw["name"]), **kw)


PRESETS: tuple[FilterPreset, ...] = (
    _p(name="Psychedelic Dream", tint="#FF38D1", shadowTint="#8B2EFF", highlightTint="#FFE45C",
       brightness=108, contrast=118, saturation=145, temperature=12, grain=24, vignette=18),
    _p(name="Acid Trip", tint="#B6FF00", shadowTint="#E600FF", highlightTint="#FF5E00",
       brightness=105, contrast=125, saturation=175, temperature=-8, grain=32, vignette=12),
    _p(name="Purple Haze", tint="#B5179E", shadowTint="#6A00F4", highlightTint="#C8B6FF",
       brightness=110, contrast=108, saturation=130, temperature=-5, grain=28, vignette=22),
    _p(name="Retro Sunset", tint="#FF7B54", shadowTint="#5E239D", highlightTint="#FF4500",
       brightness=112, contrast=115, saturation=140, temperature=24, grain=35, vignette=20),
    _p(name="Electric Blue", tint="#00BFFF", shadowTint="#0015FF", highlightTint="#00F5D4",
       brightness=106, contrast=122, saturation=155, temperature=-22, grain=20, vignette=15),
    _p(name="Acid Film", tint="#D4FF00", shadowTint="#582F0E", highlightTint="#F4A261",
       brightness=104, contrast=110, saturation=125, temperature=18, grain=45, vignette=25),
)

_INDEX = {slugify(p.name): p for p in PRESETS}


def get_preset(name: str) -> FilterPreset | None:
    """Look up by name or id, case-insensitive ('Acid Trip', 'acid-trip', 'ACID_TRIP')."""
    return _INDEX.get(slugify(name))
