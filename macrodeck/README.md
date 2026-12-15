# TwoFace for Macro Deck

A Macro Deck 3 plugin that puts your TwoFace chat on your deck.

- **TwoFace chat widget**: the live chat, with names in their colours. From 2x2 up it also shows TwoFace's
  status.
- **TwoFace controls widget**: the OBS dock's quick buttons: **Pause/Resume**, **Chat now**, **Emote only**,
  **Glazing** and **Clear**. A button lights up in TwoFace purple while its mode is on. A wide widget puts
  them in a row, a tall one in a column, a square one in a grid, and from 2x2 up TwoFace's status shows
  on top.
- **TwoFace control action**: the same five buttons as an action, for an ordinary deck button or an
  automation.

It talks to TwoFace the way the OBS dock does (`/ws?role=dock`), so nothing in TwoFace needs changing. It
connects by itself when TwoFace starts and shows "TwoFace isn't running" while it's closed.

## Install

1. Get `com.jeekkkiiii.twoface-<version>.macroDeckPlugin` (see [Build](#build) to make it yourself).
2. In Macro Deck, open **Integrations** and click **Install from file…**. Pick the file.
3. Macro Deck says the plugin is unsigned. Tick the box and install. (Only plugins from the Macro Deck Store
   are signed.)
4. Unlock the deck, click an empty cell, and pick **TwoFace chat** under **Select Widget Type**. Drag its
   corner to make it as big as you like.
5. Click another empty cell and pick **TwoFace controls** for the buttons. They fit any size; 3x1 or 2x2
   is comfortable.

The two widgets are independent: put them side by side, or in different folders.

## Settings

None needed when TwoFace runs on the same PC with its default port (8765).

If TwoFace runs on another PC, or you changed its port, open the plugin under **Integrations** and set:

| Setting | What to put |
| --- | --- |
| TwoFace's address | `127.0.0.1` for this PC, otherwise the other PC's IP address, like `192.168.1.20` |
| Port | TwoFace's port: 8765 unless you changed it |
| Access token | Only for another PC: the token TwoFace prints when it starts, also in `access_token.txt` |

## Build

You need the [.NET 10 SDK](https://dotnet.microsoft.com/download/dotnet/10.0) and the Macro Deck plugin CLI,
at the same version as the SDK packages in `Directory.Packages.props`:

```bash
dotnet tool install --global MacroDeck.Plugin.Cli --version 3.1.2
```

Then, in this folder:

```bash
macrodeck-plugin build --source src/TwoFace.MacroDeck --output ./artifacts
```

The package lands in `artifacts/`, built for Windows, macOS (Apple silicon) and Linux.

## Develop

```bash
dotnet build -c Release -warnaserror
```

```bash
dotnet test -c Release
```

```bash
macrodeck-plugin test --project src/TwoFace.MacroDeck
```

```bash
macrodeck-plugin preview render --project src/TwoFace.MacroDeck --cells 1x1 --cells 2x2 --cells 3x3 --output ./previews
```

The last one draws the widget's preview scenarios to PNGs without a running Macro Deck (it needs Chrome,
Chromium or Edge). To try the plugin in a running Macro Deck, start it with the **Macro Deck - Real Host**
launch profile and approve the pairing request in Macro Deck.

```
src/TwoFace.MacroDeck/
  PluginIntegration.cs        the two widget types, their sessions, the action and the settings
  SettingsFlow.cs             the optional settings: address, port, access token
  Chat/TwoFaceConnection.cs   the one socket to TwoFace, reconnecting while TwoFace is closed
  Chat/TwoFaceChatState.cs    TwoFace's chat, clear and status events folded into what the widget shows
  Chat/TwoFaceCommand.cs      the quick buttons and the dock messages they send
  Widget/ChatWidgetView.cs    the chat widget: chat only on small tiles, with a header from 2x2
  Widget/ControlsWidgetView.cs the controls widget: the buttons in a row, column or grid by tile shape
  Widget/ChatWidgetSamples.cs the widget picker's sample and the [UiPreview] scenarios
  Actions/ControlAction.cs    the TwoFace control action
tests/TwoFace.MacroDeck.Tests/
  ConnectionTests.cs          the connection against a stand-in TwoFace socket on loopback
```

## AI

The plugin runs no AI itself. The chat widget shows chat that TwoFace writes with Claude, and **Chat now** asks TwoFace
for more, so the manifest declares AI-generated content with Claude (through TwoFace) as the service. The
plugin sends nothing to any AI service; it only talks to your own TwoFace.

## License

MIT, see [LICENSE](LICENSE).
