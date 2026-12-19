---
name: t3-project-themes
description: Give each project in T3 Code its own colors and icon, and restyle T3 Code's chat header, sidebar sections and thread-details card, through a generated custom theme. Use when the user asks to theme or restyle T3 Code, color a project, add a project icon or watermark, frame pinned machine/controller threads, pin the Working section, move the details card into a subheader, or publish the theme. Not for the T3 Code mobile app, which does not use themes.
---

# T3 Code project themes

One custom T3 Code theme is generated from a JSON config by `scripts/t3theme.py` and
published with `scripts/publish.sh`. The config is the source of truth:
**never hand-edit the installed theme JSON** in `~/.t3/userdata/themes/` — the next
publish overwrites it.

Config location: `$T3_PROJECT_THEMES_CONFIG`, else `~/.config/t3-project-themes/config.json`.
If it does not exist, copy `examples/config.example.json` there (and its `icons/` if used)
and ask the user which projects they want before filling it in.

## Workflow

1. Edit the config (schema below). Relative icon paths resolve against the config's folder.
2. `scripts/publish.sh --dry-run` — builds, checks braces and the CSS size cap, says
   whether it differs from what is installed.
3. `scripts/publish.sh` — builds, runs `t3 theme set --id <themeId> <file>`, checks
   `t3 theme show` reports it active and that the installed file matches, deletes the temp file.
4. Ask the user how it looks. You cannot see their window; ask for a screenshot when a
   layout change is involved.

T3 Code rejects theme CSS of 100,000 characters or more. The build prints the size; each
project costs roughly 1–3k (more with a raster icon or a backdrop). Keep icons as small SVGs.

## Config schema

```jsonc
{
  "themeId": "project-accents",          // id published under ~/.t3/userdata/themes/
  "theme": { "name": "Project Accents", "appearance": "dark" },  // other top-level theme keys
  "features": {
    "machines": true,          // frame pinned threads listed in machineThreadIds as a sticky-top MACHINES box
    "pinned": true,            // frame the other pinned threads as a PINNED box
    "working": true,           // sticky-bottom Working box in the sidebar
    "detailsSubheader": true   // inline thread-details card becomes a wrapping chip bar under the chat header
  },
  "machineThreadIds": ["<thread id>"],   // ids of pinned threads to put in MACHINES
  "projects": [
    {
      "name": "my-app",                  // project title as shown at the end of the chat breadcrumb
      "match": [" my-app", "/my-app"],   // optional: aria-label suffixes; default " <name>" (+ "/<last segment>" for a/b names)
      "color": "#7c3aed",                // shorthand: dark + light palettes are derived from it
      "icon": "icons/my-app.svg",        // optional: path (.svg/.png/.jpg/.webp), inline <svg>, data: URI or url(...); default: letter monogram
      "backdrop": true,                  // optional: big faded copy of the icon behind the conversation;
                                         //   or { "icon": ..., "size": "min(42vw,380px)", "dark": {"opacity": [".14",".055"], "glow": [c1,c2]}, "light": {...} }
      "sidebarTint": true                // optional: gradient on this project's sidebar thread rows; or {"dark":[base,hover],"light":[base,hover]}
    }
  ]
}
```

Full control instead of `color`: give `dark` and `light` objects with `bg`, `fg`,
`primary`, `g1`, `g2` (glow colors), `stripe` (CSS background for the 2px header underline),
and optionally `primaryFg`, `toolbar`, `grid` (dot grid in header), `watermarkOpacity`.
With `color`, `dark`/`light` partially override the derived values. The build enforces
contrast (fg/bg ≥ 10:1, primary text ≥ 4.5:1) by nudging `primary`/`primaryFg`.

Finding a thread id for `machineThreadIds`: the sidebar row's `data-thread-item` attribute
ends with it; T3's thread tools (`t3_thread_list`) also list ids.

## How the CSS is scoped (read before changing t3theme.py)

- A project is matched by `[data-chat-column]:has(>[data-chat-header] nav ol>li:first-child button[aria-label$=" <project>"])`.
- Only the chat area is tinted: `>[data-chat-header]`, `[data-workspace-area="conversation"]`,
  `[data-workspace-area="composer"]`, `aside[data-thread-details-panel="inline"]`. Sidebar
  (`[data-slot="sidebar"]`), right panel and terminal drawer keep the base theme.
- T3 resolves `--background: var(--app-theme-canvas)` etc. on `html[data-theme-id]`, so
  setting `--app-theme-*` on a subtree does nothing. The build overrides the semantic vars
  (`--background --foreground --toolbar-* --card --popover --primary --muted* --accent
  --message-surface --border --input --ring ...`) **and** recomputes every `--contrast-*`
  var on the subtree; skipping the latter breaks text contrast.
- Dark vs light rules: `.dark …` and `:root:not(.dark) …`.
- Images must be inline `data:` URIs: T3 drops declarations that load remote files.
- Sticky sidebar boxes need `content-visibility:visible; contain:none` on the `li`, an
  opaque `color-mix(… var(--sidebar))` background, and per-row offsets with
  `:nth-child(k of …)` / `:nth-last-child(k of …)`.
- Details subheader: `order:-1` inside `[data-chat-canvas]`, `--chat-lane-inset-end:0` when
  no inline preview is open, wrappers flattened with `display:contents` so chips wrap
  flush-left, every chip a fixed `--dch` (25px) tall, `button[role="switch"]` excluded.
- Native CSS nesting (`&`) and `:is()` are used to stay under the size cap.

Hooks used: `data-chat-column`, `data-chat-header`, `data-chat-canvas`, `data-workspace-area`,
`data-thread-details-panel|card|unit|block|block-id|pr-list|issue-list`,
`data-thread-panel-run-context`, `data-thread-automations-panel`,
`data-thread-relationships-panel`, `data-preview-panel-mode`, `data-slot="sidebar"`,
`data-sidebar-section="pinned|working"`, `data-sidebar-row`, `data-thread-item`,
`data-testid="sidebar-working-header"`. T3 Code can rename these in an update; if a rule stops
applying, inspect the live DOM (T3's web app in a browser) before guessing.

## Scope

- `t3 theme set` changes this machine's desktop app and the web app it serves. A desktop
  app on another machine needs its own publish there. The mobile app never uses themes.
- Built-in themes cannot be edited; this publishes a separate custom theme.
