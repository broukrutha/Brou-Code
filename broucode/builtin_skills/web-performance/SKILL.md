---
name: web-performance
description: Make web pages fast: measure first, then fix the biggest costs (assets, rendering, network, caching).
---
# Web performance

1. Measure before changing: page weight, number of requests, largest image, slowest API call.
2. Images: right size and modern format, lazy-load below the fold, set width/height to avoid layout shift.
3. JavaScript: remove unused code, split large bundles, defer non-critical scripts.
4. CSS: inline critical CSS, avoid render-blocking imports.
5. Network: cache static assets with long max-age and hashed names; compress text; avoid request waterfalls.
6. Backend: paginate, add indexes for slow queries, cache expensive reads.
7. Re-measure and report before/after numbers.
