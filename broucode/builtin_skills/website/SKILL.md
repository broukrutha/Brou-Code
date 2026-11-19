---
name: website
description: Build a fast, accessible static website (HTML, CSS, a little JavaScript) that opens in BrouCode's preview.
---
# Website

1. Ask nothing you can decide: pick a clear structure for the request (landing page, portfolio, docs, small app).
2. Files: index.html, style.css, and script.js only if something must move or react. More pages only if asked
   (about.html, ...). Images: inline SVG or CSS shapes; never link to files that do not exist.
3. No frameworks, build steps or CDN links unless the user asks; it must open by double-clicking index.html.
4. HTML: semantic landmarks (header, nav, main, section, footer), one h1, alt text, labels on every form field,
   lang on <html>, <meta name="viewport" content="width=device-width, initial-scale=1">.
5. CSS: variables for colours, spacing and fonts; a system font stack; works from 360 px wide to desktop
   (no horizontal scroll); visible focus outlines; light and dark via prefers-color-scheme; contrast at least 4.5:1;
   respect prefers-reduced-motion.
6. Real, specific copy for the request, never lorem ipsum.
7. Create each file with propose_patch (create=true). Every href and src must point at a file you created.
8. Finish with what you built and which file to open. BrouCode checks that every local link and asset exists.
