---
name: frontend-design
description: Build polished, accessible web UI: design tokens, layout, responsive behaviour, states, contrast.
---
# Frontend design

- Start from tokens: colours, spacing scale, radius, font sizes as CSS variables; support light and dark (prefers-color-scheme).
- Layout with flex/grid; it must work from 360 px wide (no horizontal scroll) to wide desktops.
- Every interactive element: visible focus style, keyboard reachable, a real <button>/<a>, an accessible name.
- Contrast at least 4.5:1 for text; never rely on colour alone to show state.
- Design all states: empty, loading, error, success, disabled, long text.
- Motion is subtle and respects prefers-reduced-motion.
- Reuse the project's existing components and styles before adding new ones.
