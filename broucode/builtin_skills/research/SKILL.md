---
name: research
description: Answer a question from the web with numbered citations, like an answer engine. Needs web access on.
---
# Research

1. Split the question into 1-3 short search queries (names, versions, dates; no filler words). Run web_search for each.
2. Open the 2-4 most relevant, most authoritative results with web_fetch: official docs, specs, the project's own site and
   release notes first, then well-known references. Skip SEO pages and pages that only repeat others.
3. If sources disagree or a fact is missing, search again with sharper words. Prefer the newest dated source for anything
   that changes (versions, prices, limits).
4. Answer in your own words, short and direct: the answer first, then the details that matter. Put a citation [n] after
   every sentence that uses a source, with the numbers the tools gave you. Never cite a page you did not open or see in results.
5. Say plainly what you could not confirm. Do not invent numbers, quotes or URLs.
6. If the question is about this repository too, read the code with search_text and read_file and cite files as path:line.
7. Call finish with the answer, ending with a "Sources:" list: [n] title - URL, only the ones you cited.
