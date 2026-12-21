# t3-project-themes

Per-project colors and icons for [T3 Code](https://t3.codes), as an agent skill plus a
small generator. Tell your agent "make my `api-server` project green with a server icon" and
it edits one config file and publishes the theme.

![An expo/expo thread in T3 Code with the theme: project icons and tints in the sidebar with a boxed PINNED section and the expanded Working box pinned to the bottom, the Expo icon and indigo stripe in the header, the thread details as a row of chips under it, and a faded Expo chevron behind the conversation](docs/screenshot-siri-ai.png)

What the theme does:

- **Per-project chat area.** Threads of each configured project get their own header,
  conversation, composer colors and an icon in the breadcrumb. Dark and light mode both.
  The sidebar, right panel and terminal stay on the base look.
- **Optional watermark.** A large faded copy of the project icon behind the conversation.
- **Sidebar boxes (optional).** Your own labelled sections for pinned threads (for example
  **ON CALL** or **MACHINES**; one can stay at the top while you scroll), the other pinned
  threads in a **PINNED** box, and running threads in a **Working** box that stays at the bottom.
- **Details subheader (optional).** The thread details card moves from its own right-hand
  column into a wrapping row of chips under the chat header, which gives the chat more width.
  It stays visible in narrow windows too, where T3 Code would otherwise hide it behind a button.

## Install

Requires the `t3` CLI (it comes with T3 Code) and `python3`. `cwebp` is optional, to shrink
PNG/JPEG icons.

```sh
git clone https://github.com/chrfalch/t3-project-themes ~/.claude/skills/t3-project-themes
mkdir -p ~/.config/t3-project-themes
cp -R ~/.claude/skills/t3-project-themes/examples/* ~/.config/t3-project-themes/
mv ~/.config/t3-project-themes/config.example.json ~/.config/t3-project-themes/config.json
```

Other agents: clone it wherever they look for skills (for example `~/.agents/skills/`).

Then edit `~/.config/t3-project-themes/config.json`, or ask your agent to, and publish:

```sh
~/.claude/skills/t3-project-themes/scripts/publish.sh --dry-run   # build and check only
~/.claude/skills/t3-project-themes/scripts/publish.sh             # build, publish, verify
```

## Config

The smallest project entry is a name and a color:

```json
{ "name": "api-server", "color": "#10b981" }
```

`name` is the project title as T3 Code shows it at the end of the chat breadcrumb. See
[SKILL.md](SKILL.md) for every field (icons, watermark, sidebar tint, full palettes, sidebar sections, features)
and [examples/config.example.json](examples/config.example.json) for a working config.

## Notes

- T3 Code rejects theme CSS of 100,000 characters or more. The build prints the size;
  30 to 35 projects with icons fit.
- `t3 theme set` applies to the desktop app on the machine you run it on and the web app it
  serves. Run it on each machine. The mobile app does not use themes.
- The CSS targets T3 Code's `data-*` attributes. A T3 Code update can rename them; when a
  part stops applying, that is the place to look.

## License

MIT
