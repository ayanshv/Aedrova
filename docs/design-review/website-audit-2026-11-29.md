# Website audit: why it can feel bad, 2026-11-29

Checked: `aedrova.com` (home, desktop and an emulated 375-point phone) and the staging plans
page, with the source in the local website checkout. Methods: Impeccable audit guidance and
Emil Kowalski's motion and mobile rules. Nothing on the site was changed.

Not checked: a real phone, Safari, frame rate (the test tab was throttled, so those readings
were thrown away), signed-in pages. The local source may differ a little from what is deployed
(one hero sentence already does).

## Findings, most damaging first

| # | Problem | Evidence | Fix |
| --- | --- | --- | --- |
| 1 | The header is see-through, so page text runs through the logo and looks warped | Seen on desktop and phone. `site.css` `.nav`: transparent, 1 to 2px blur, plus an SVG displacement filter `url(#nav-glass)` (`base.html`) | Solid or about 85% background once past the hero, 16 to 20px blur, remove the displacement filter |
| 2 | Logo colour is sometimes wrong on phone: white on a light page, dark on the dark hero | Seen in two phone screenshots | Tie the logo colour to what is behind it; recheck on a real phone |
| 3 | "Coming soon for Mac and Windows" is drawn like a text box | Hero, desktop. People will try to type in it | Plain text above one button |
| 4 | The real product is never shown by default | Every picture is an illustration; real screenshots sit behind a closed "See the actual workspace +" | Put one real screenshot or short recording near the top |
| 5 | Too much moves at once, and none of it is information | 4.7MB autoplay video, 7 peeking Buds, floating and bobbing loops, 42 animations on the page, two separate pause buttons. Buds are cut off at screen edges | One moving thing per screen; Buds still unless looked at |
| 6 | Content arrives late as you scroll | `.reveal`: starts invisible, 0.7s fade and rise, 20 uses on the home page | Remove for text; elsewhere 250ms or less, `cubic-bezier(0.23, 1, 0.32, 1)` |
| 7 | The home page throws you back to the top | `site.js` sets `scrollRestoration='manual'` and scrolls to 0 on `pageshow`, so Back loses your place | Let the browser restore the position |
| 8 | Text is very small | 77 style rules at 10px or less; on screen, 30 pieces under 13px on desktop and 33 on phone, including 10px controls | 12px floor for captions, 14 to 16px for reading |
| 9 | Awkward to tap | 34 of 47 controls under 44px high on the phone view | 44px targets, mainly footer links and small toggles |
| 10 | Feels like a web page on a phone | Default blue tap flash; 24 hover styles, none limited to mouse devices; no `viewport-fit=cover`, so the safe-area padding in the styles does nothing; one `theme-color` only | Apply the mobile baseline; confirm on hardware |
| 11 | Heavy | About 7MB: video 4.7MB (set to preload), `buds-atlas.png` 1.6MB, hero picture 450KB, a 960px logo shown at 36px, font as TTF | Poster only on phones, compress to WebP or AVIF, WOFF2 |
| 12 | Cookie banner covers the page | Covers the lower quarter on desktop; on phone it covers the plan prices | One compact bar |
| 13 | Beta testers have to hunt for the download | Staging `/download` lands on the plans page; the "Beta password" box is below all four plans | Give testers their own short download page |

## What already works

- Pages answered in about 0.4 to 1.2 seconds from this computer.
- Reduce Motion is handled, the menu keeps keyboard focus, and the video has a pause button.
- Text contrast is fine apart from two lines at 4.22 to 1 (target 4.5).
- No sideways scrolling on the phone view. Copy is plain and honest about what is not ready.

## Suggested order

1. Header (1, 2) and the false text box (3). Small changes, largest effect.
2. Show the real product (4) and calm the motion (5, 6, 7).
3. Text size, tap targets and phone basics (8, 9, 10).
4. Weight, banner and tester download (11, 12, 13).
