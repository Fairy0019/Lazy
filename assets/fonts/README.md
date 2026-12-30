# Bundled UI fonts

These font files are distributed with LazyQuiz so the optional UI fonts work
completely offline. Both are licensed under the SIL Open Font License 1.1.

| File | Family | Source | License |
|---|---|---|---|
| `fusion-pixel.ttf` | Fusion Pixel (12px pixel font, CJK + Latin) | [TakWolf/fusion-pixel-font](https://github.com/TakWolf/fusion-pixel-font), TTF build from npm `@fontpkg/fusion-pixel` 20220405.0.0 | SIL OFL 1.1 — see `Fusion-Pixel-OFL.txt` |
| `InterVariable.ttf` | Inter (variable, UI font used by OpenCode) | [rsms/inter](https://github.com/rsms/inter), file from [anomalyco/opencode](https://github.com/anomalyco/opencode) desktop assets | SIL OFL 1.1 — see `Inter-OFL.txt` |

Both fonts are loaded for the current process only on Windows via
`AddFontResourceExW(..., FR_PRIVATE, 0)`; nothing is installed system-wide.
