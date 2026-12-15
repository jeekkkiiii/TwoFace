using MacroDeck.Localization;
using MacroDeck.Ui.Components;
using MacroDeck.Ui.Dsl;
using MacroDeck.Ui.Runtime;
using MacroDeck.Ui.Widgets;
using TwoFace.MacroDeck.Chat;

namespace TwoFace.MacroDeck.Widget;

/// <summary>
/// The TwoFace chat widget: the live chat, and on a tile of at least 2x2 a status line and the OBS dock's
/// quick buttons. Proportional sizes, so one tree reads right at every tile size.
/// </summary>
public static class ChatWidgetView
{
	// TwoFace's own accent, so an active toggle looks like it does in the OBS dock.
	public const string ActiveColor = "#7c3aed";

	private static readonly UiLength _textSize = UiLength.Capped(0.1, 12);

	private static readonly UiLength _smallTextSize = UiLength.Capped(0.08, 10);

	private static readonly UiLength _lineGap = UiLength.Capped(0.015, 2);

	private static readonly UiLength _logPadding = UiLength.Capped(0.025, 3);

	private static readonly UiLength _groupGap = UiLength.Capped(0.03, 4);

	// The header and the button row need a definite height, or the chat between them cannot fill the rest.
	private static readonly UiLength _headerHeight = UiLength.Capped(0.2, 22);

	private static readonly UiLength _controlsHeight = UiLength.Capped(0.2, 50);

	public static UiElement Build(
		UiState<TwoFaceChatState> state,
		ITwoFaceControls controls,
		int cornerRadius = UiWidgetSafeArea.DefaultCornerRadius)
	{
		ArgumentNullException.ThrowIfNull(state);
		ArgumentNullException.ThrowIfNull(controls);

		var safeArea = UiWidgetSafeArea.For(cornerRadius);
		return new UiResponsive
		{
			Key = "twoface",
			Default = new UiStack
			{
				Key = "compact",
				Padding = safeArea,
				Children = [Body("compact", state)]
			},
			Variants =
			[
				new UiResponsiveVariant
				{
					MinWidth = 2,
					MinHeight = 2,
					Content = new UiStack
					{
						Key = "full",
						Padding = safeArea,
						Gap = _groupGap,
						Children = [Header(state), Body("full", state), Controls(state, controls)]
					}
				}
			]
		};
	}

	private static UiStack Header(UiState<TwoFaceChatState> state)
	{
		return new UiStack
		{
			Key = "header",
			MainSize = _headerHeight,
			Direction = UiComponentDirections.Horizontal,
			Align = UiComponentAlignments.Center,
			Gap = _groupGap,
			Padding = _logPadding,
			Children =
			[
				new UiTextRun
				{
					Key = "title",
					Text = Strings.Widget.Title(),
					Size = _textSize,
					Weight = UiComponentTextWeights.SemiBold,
					MainSize = 0.3
				},
				new UiTextRun
				{
					Key = "state",
					Text = UiText.Optional(() => StatusText(state.Value)),
					Size = _smallTextSize,
					Role = UiComponentTextRoles.Muted,
					Align = UiComponentAlignments.End,
					MaxLines = 1,
					Fill = true
				}
			]
		};
	}

	private static UiText StatusText(TwoFaceChatState state)
	{
		return state.Link switch
		{
			TwoFaceLink.Connecting => Strings.Widget.Connecting(),
			TwoFaceLink.Offline => Strings.Widget.Offline(),
			_ when state.Status.Paused => Strings.Widget.Paused(),
			// TwoFace's own status line, shown as it sends it, like the OBS dock does.
			_ => UiText.Of(state.Status.Brain)
		};
	}

	private static UiStack Body(string key, UiState<TwoFaceChatState> state)
	{
		return new UiStack
		{
			Key = key + "Body",
			Direction = UiComponentDirections.Vertical,
			Justify = UiComponentJustify.Center,
			Fill = true,
			Children =
			[
				new UiWhen
				{
					Key = "offlineGate",
					Condition = () => state.Value.Link != TwoFaceLink.Connected,
					Content = () => Notice("offline", UiText.FromLocalized(() => state.Value.Link == TwoFaceLink.Offline
						? Strings.Widget.OfflineHint()
						: Strings.Widget.Connecting()))
				},
				new UiWhen
				{
					Key = "emptyGate",
					Condition = () => state.Value.Link == TwoFaceLink.Connected && state.Value.Lines.Count == 0,
					Content = () => Notice("empty", Strings.Widget.Empty())
				},
				new UiWhen
				{
					Key = "logGate",
					Condition = () => state.Value.Link == TwoFaceLink.Connected && state.Value.Lines.Count > 0,
					Content = () => Log(state)
				}
			]
		};
	}

	private static UiStack Log(UiState<TwoFaceChatState> state)
	{
		return new UiStack
		{
			Key = "log",
			Direction = UiComponentDirections.Vertical,
			Fill = true,
			Overflow = UiComponentOverflows.ClipStart,
			RequiredComponentVersion = 2,
			Padding = _logPadding,
			Gap = _lineGap,
			Children =
			[
				new UiRepeat<ChatLine>
				{
					Key = "lines",
					Items = UiValue.From(() => state.Value.Lines),
					KeySelector = line => line.Key,
					Template = (line, key) => Message(key, line)
				}
			],
			// A reader without clip-start shrinks every line, so the fallback holds only the newest few.
			Fallback = new UiStack
			{
				Key = "logFallback",
				Direction = UiComponentDirections.Vertical,
				Fill = true,
				Justify = UiComponentJustify.End,
				Padding = _logPadding,
				Gap = _lineGap,
				Children =
				[
					new UiRepeat<ChatLine>
					{
						Key = "fallbackLines",
						Items = UiValue.From<IReadOnlyList<ChatLine>>(() => state.Value.Lines.TakeLast(3).ToList()),
						KeySelector = line => line.Key,
						Template = (line, key) => Message(key, line) with { MaxLines = 2 }
					}
				]
			}
		};
	}

	private static UiTextRun Message(string key, ChatLine line)
	{
		return new UiTextRun
		{
			Key = key,
			Text = line.Name + ": " + line.Text,
			Spans = UiValue.Of<IReadOnlyList<UiTextSpan>>(
			[
				UiTextSpan.FromText(line.Name, line.Color, UiComponentTextWeights.Bold),
				UiTextSpan.FromText(": " + line.Text)
			]),
			Size = _textSize,
			Wrap = true
		};
	}

	private static UiTextRun Notice(string key, UiText text)
	{
		return new UiTextRun
		{
			Key = key,
			Text = text,
			Size = _textSize,
			Role = UiComponentTextRoles.Secondary,
			Align = UiComponentAlignments.Center,
			Wrap = true,
			MaxLines = 3
		};
	}

	private static UiStack Controls(UiState<TwoFaceChatState> state, ITwoFaceControls controls)
	{
		return new UiStack
		{
			Key = "controls",
			Direction = UiComponentDirections.Horizontal,
			Gap = _lineGap,
			MainSize = _controlsHeight,
			Children =
			[
				Control("pause", TwoFaceCommand.TogglePause, state, controls,
					() => state.Value.Status.Paused ? Strings.Widget.Buttons.Resume() : Strings.Widget.Buttons.Pause(),
					s => s.Paused),
				Control("chatNow", TwoFaceCommand.ChatNow, state, controls, () => Strings.Widget.Buttons.ChatNow(), _ => false),
				Control("emoteOnly", TwoFaceCommand.ToggleEmoteOnly, state, controls, () => Strings.Widget.Buttons.EmoteOnly(), s => s.EmoteOnly),
				Control("glazing", TwoFaceCommand.ToggleGlazing, state, controls, () => Strings.Widget.Buttons.Glazing(), s => s.Glaze),
				Control("clear", TwoFaceCommand.Clear, state, controls, () => Strings.Widget.Buttons.Clear(), _ => false)
			]
		};
	}

	private static UiModifier Control(
		string key,
		TwoFaceCommand command,
		UiState<TwoFaceChatState> state,
		ITwoFaceControls controls,
		Func<LocalizedString> label,
		Func<TwoFaceStatus, bool> isOn)
	{
		return new UiModifier
		{
			Key = key + "Gate",
			Disabled = UiValue.From(() => state.Value.Link != TwoFaceLink.Connected),
			Child = new UiButton
			{
				Key = key,
				Fill = true,
				Justify = UiComponentJustify.Center,
				Background = UiValue.Optional(() => state.Value.Link == TwoFaceLink.Connected && isOn(state.Value.Status)
					? UiValue.Of(ActiveColor)
					: UiValue.None<string>()),
				Events = [UiEventHandler.OnAsync(UiComponentEvents.Press, cancellationToken => controls.SendAsync(command, cancellationToken))],
				Children =
				[
					new UiTextRun
					{
						Key = "label",
						Text = UiText.FromLocalized(label),
						// The face is the accent colour in both themes, where the primary role would turn dark.
						Color = "#ffffff",
						Size = _smallTextSize,
						Weight = UiComponentTextWeights.Medium,
						Align = UiComponentAlignments.Center,
						MaxLines = 2,
						Wrap = true
					}
				]
			}
		};
	}
}
