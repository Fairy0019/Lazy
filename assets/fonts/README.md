# Bundled UI fonts

These font files are distributed with LazyQuiz so the optional UI fonts work
completely offline. All are licensed under the SIL Open Font License 1.1.

| File | Family | Source | License |
|---|---|---|---|
| `fusion-pixel.ttf` | Fusion Pixel 12px (pixel font, CJK + Latin, merged from Fontsource 12px proportional SC subsets 6.0.1 / Fusion Pixel 2026.11) | [TakWolf/fusion-pixel-font](https://github.com/TakWolf/fusion-pixel-font) via npm `@fontsource/fusion-pixel-12px-proportional-sc` | SIL OFL 1.1 — see `Fusion-Pixel-OFL.txt` |
| `InterHybrid-Regular.ttf` | Inter Hybrid Regular (Latin/Greek/Cyrillic from Inter 500 Medium + GB2312/UI CJK from Noto Sans SC 500 Medium) | [rsms/inter](https://github.com/rsms/inter) + [Noto Sans SC](https://fonts.google.com/noto/specimen/Noto+Sans+SC), merged with fontTools | SIL OFL 1.1 — see `Inter-OFL.txt`, `NotoSansSC-OFL.txt` |
| `InterHybrid-Bold.ttf` | Inter Hybrid Bold (Inter 700 Bold + Noto Sans SC 700 Bold) | same | SIL OFL 1.1 — see `Inter-OFL.txt`, `NotoSansSC-OFL.txt` |

`Inter Hybrid` is the "OpenCode 同款（Inter）" UI font: Latin/digits/punctuation
use Inter (the OpenCode interface typeface) while Chinese glyphs use Noto Sans
SC so Chinese text stays crisp and consistent instead of falling back to a
serif/system font. The CJK subset covers GB2312 plus every character used by
the app UI (rare characters outside it fall back to the system font).

All fonts are loaded for the current process only on Windows via
`AddFontResourceExW(..., FR_PRIVATE, 0)`; nothing is installed system-wide.
