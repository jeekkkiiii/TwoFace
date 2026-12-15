using MacroDeck.Localization;
using MacroDeck.Ui.Components;
using MacroDeck.Ui.Dsl;
using MacroDeck.Ui.Runtime;
using MacroDeck.Ui.Widgets;
using TwoFace.MacroDeck.Chat;

namespace TwoFace.MacroDeck.Widget;

/// <summary>
/// The TwoFace chat widget: the live chat, and on a tile of at least 2x2 a title and TwoFace's status line.
/// Proportional sizes, so one tree reads right at every tile size.
/// </summary>
public static class ChatWidgetView
{
	private static readonly UiLength _textSize = UiLength.Capped(0.1, 12);

	private static readonly UiLength _smallTextSize = UiLength.Capped(0.08, 10);

	private static readonly UiLength _lineGap = UiLength.Capped(0.015, 2);

	private static readonly UiLength _logPadding = UiLength.Capped(0.025, 3);

	private static readonly UiLength _groupGap = UiLength.Capped(0.03, 4);

	// The header needs a definite height, or the chat below it cannot fill the rest.
	internal static readonly UiLength HeaderHeight = UiLength.Capped(0.2, 22);

	public static UiElement Build(UiState<TwoFaceChatState> state, int cornerRadius = UiWidgetSafeArea.DefaultCornerRadius)
	{
		ArgumentNullException.ThrowIfNull(state);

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
						Children = [Header(state), Body("full", state)]
					}
				}
			]
		};
	}

	internal static UiStack Header(UiState<TwoFaceChatState> state)
	{
		return new UiStack
		{
			Key = "header",
			MainSize = HeaderHeight,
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

	internal static UiText StatusText(TwoFaceChatState state)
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
}
