# Brand assets

Web-ready files generated from the source logos in `/logo` (1024px PNGs).
Vite copies everything in `web/public/` into `web/dist/`, so these are served at `/brand/...`.

| File | Used by | Notes |
|---|---|---|
| `wordmark-dark.png` | Sidebar, boot screen (dark) | White artwork, transparent. For dark backgrounds only. |
| `wordmark-light.png` | Boot screen (light) | Navy `#021b4a`, transparent. For light backgrounds only. |
| `mark.png`, `mark-512.png` | Spare / social | Cloud + swallow, full gradient, transparent. |
| `favicon.ico` | Browser tab | 16/32/48. |
| `favicon-32.png` | Browser tab | |
| `apple-touch-icon.png` | iOS home screen | Opaque white background, as iOS requires. |

## Brand palette

Sampled from the source logos; these are the values in `web/src/styles.css`.

| Token | Hex | Role |
|---|---|---|
| `--navy` | `#021b4a` | Wordmark, deepest brand tone |
| `--brand` | `#0072d4` | Primary blue |
| `--cyan` | `#01cad4` | Accent, gradient end, active-nav indicator |
| `--accent` | `#0b5cad` | Interactive blue (darkened for AA contrast on white) |

The sidebar stays dark in both light and dark mode, so the white wordmark always has
enough contrast against it.

## Regenerating

The wordmarks are both derived from `logo/sipresk-monochrome.png`: its darkness becomes the
alpha channel, then the colour is set to navy or white. Deriving the dark version this way
(rather than cutting the background out of `logo/sipresk-dark.png`) avoids hollowing out the
white letters, which are indistinguishable from the background by colour alone.

If the logo changes, replace the files in `/logo` and regenerate; keep the same filenames here
and no code changes are needed.
