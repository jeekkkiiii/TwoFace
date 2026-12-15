using System.Globalization;
using MacroDeck.Localization;
using MacroDeck.Sdk.Ui;
using MacroDeck.Ui.Components;
using MacroDeck.Ui.Dsl;
using MacroDeck.Ui.Runtime;
using MacroDeck.Ui.Widgets;
using TwoFace.MacroDeck.Chat;

namespace TwoFace.MacroDeck.Widget;

/// <summary>
/// The TwoFace controls widget. Small tiles get the OBS dock's quick buttons, laid out for the tile's shape: one
/// row when wide, a column when tall, a 2-2-1 grid when square, with the title and status on top from 2x2. From
/// 3x3, and on a tall tile from 2x4, it is TwoFace's whole control panel: what you're streaming, the quick buttons, chat speed, chat mood,
/// glazing, emote only and Listen on Discord.
/// </summary>
public static class ControlsWidgetView
{
	// TwoFace's own accent, so an active toggle looks like it does in the OBS dock.
	public const string ActiveColor = "#7c3aed";

	/// <summary>The moods TwoFace's control panel offers, used until TwoFace has sent its own list.</summary>
	public static readonly IReadOnlyList<string> DefaultMoods =
		["cheerful", "hype", "wholesome", "empathetic", "chill", "troll", "prank", "stupid", "roast", "brainrot"];

	private static readonly UiLength _labelSize = UiLength.Capped(0.08, 10);

	private static readonly UiLength _panelLabelSize = UiLength.Capped(0.06, 10);

	private static readonly UiLength _captionSize = UiLength.Capped(0.05, 8);

	private static readonly UiLength _captionHeight = UiLength.Capped(0.07, 10);

	private static readonly UiLength _buttonGap = UiLength.Capped(0.02, 3);

	private static readonly TwoFaceCommand[][] _quickGrid =
	[
		[TwoFaceCommand.TogglePause, TwoFaceCommand.ChatNow],
		[TwoFaceCommand.ToggleEmoteOnly, TwoFaceCommand.ToggleGlazing],
		[TwoFaceCommand.Clear]
	];

	private static readonly TwoFaceCommand[] _quickLine =
	[
		TwoFaceCommand.TogglePause, TwoFaceCommand.ChatNow, TwoFaceCommand.ToggleEmoteOnly, TwoFaceCommand.ToggleGlazing,
		TwoFaceCommand.Clear
	];

	public static UiElement Build(
		UiState<TwoFaceChatState> state,
		ITwoFaceControls controls,
		int cornerRadius = UiWidgetSafeArea.DefaultCornerRadius,
		UiOriginScope? origins = null)
	{
		ArgumentNullException.ThrowIfNull(state);
		ArgumentNullException.ThrowIfNull(controls);

		var safeArea = UiWidgetSafeArea.For(cornerRadius);
		return new UiResponsive
		{
			Key = "twofaceControls",
			Default = Rows("square", state, controls, _quickGrid, _labelSize) with { Padding = safeArea },
			Variants =
			[
				new UiResponsiveVariant
				{
					MinWidth = 3,
					MinHeight = 3,
					Content = Panel("panel", 4, state, controls, origins, safeArea)
				},
				new UiResponsiveVariant
				{
					// A tall, narrow tile has the room too, with fewer mood chips to a row.
					MinWidth = 2,
					MinHeight = 4,
					Content = Panel("narrowPanel", 3, state, controls, origins, safeArea)
				},
				new UiResponsiveVariant
				{
					MinWidth = 2,
					MinHeight = 2,
					Content = new UiStack
					{
						Key = "large",
						Padding = safeArea,
						Gap = _buttonGap,
						Children =
						[
							ChatWidgetView.Header(state),
							Rows("largeGrid", state, controls, _quickGrid, _labelSize) with { Fill = true }
						]
					}
				},
				new UiResponsiveVariant
				{
					MinAspect = 1.6,
					Content = Line("wide", UiComponentDirections.Horizontal, state, controls, safeArea)
				},
				new UiResponsiveVariant
				{
					MaxAspect = 0.625,
					Content = Line("tall", UiComponentDirections.Vertical, state, controls, safeArea)
				}
			]
		};
	}

	/// <summary>The whole control panel, top to bottom in the order TwoFace's own panel has it.</summary>
	private static UiStack Panel(
		string key,
		int moodsPerRow,
		UiState<TwoFaceChatState> state,
		ITwoFaceControls controls,
		UiOriginScope? origins,
		UiSize padding)
	{
		var moods = new List<UiElement> { MoodChip(null, state, controls) };
		moods.AddRange(DefaultMoods.Select(mood => MoodChip(mood, state, controls)));
		var moodRows = moods.Chunk(moodsPerRow).Select((row, index) => Row("moods" + index, row)).ToList();

		return new UiStack
		{
			Key = key,
			Padding = padding,
			Gap = _buttonGap,
			Children =
			[
				ChatWidgetView.Header(state),
				Caption("streamingLabel", () => Strings.Panel.Streaming()),
				Row("streaming", Streaming(state, controls, origins)),
				Row("quick",
					Control(TwoFaceCommand.TogglePause, state, controls, _panelLabelSize),
					Control(TwoFaceCommand.ChatNow, state, controls, _panelLabelSize),
					Control(TwoFaceCommand.Clear, state, controls, _panelLabelSize)),
				Caption("speedLabel", () => Strings.Panel.SpeedLabel()),
				Row("speed",
					SpeedButton("quiet", () => Strings.Panel.Speeds.Quiet(), state, controls),
					SpeedButton("normal", () => Strings.Panel.Speeds.Normal(), state, controls),
					SpeedButton("busy", () => Strings.Panel.Speeds.Busy(), state, controls)),
				Caption("moodLabel", () => Strings.Panel.MoodLabel()),
				.. moodRows,
				Row("toggles",
					Control(TwoFaceCommand.ToggleGlazing, state, controls, _panelLabelSize),
					Control(TwoFaceCommand.ToggleEmoteOnly, state, controls, _panelLabelSize),
					Control(TwoFaceCommand.ToggleDiscord, state, controls, _panelLabelSize)),
				new UiTextRun
				{
					Key = "discordStatus",
					MainSize = _captionHeight,
					Text = UiText.Optional(() => state.Value.Link == TwoFaceLink.Connected && state.Value.Status.Discord.Length > 0
						? UiText.Of(state.Value.Status.Discord)
						: null),
					Size = _captionSize,
					Role = UiComponentTextRoles.Secondary,
					MaxLines = 1
				}
			]
		};
	}

	private static UiStack Row(string key, params UiElement[] children)
	{
		return new UiStack
		{
			Key = key,
			Direction = UiComponentDirections.Horizontal,
			Gap = _buttonGap,
			Fill = true,
			Children = children
		};
	}

	private static UiTextRun Caption(string key, Func<LocalizedString> text)
	{
		return new UiTextRun
		{
			Key = key,
			MainSize = _captionHeight,
			Text = UiText.FromLocalized(text),
			Size = _captionSize,
			Role = UiComponentTextRoles.Secondary,
			Weight = UiComponentTextWeights.Medium,
			MaxLines = 1
		};
	}

	private static UiModifier Streaming(UiState<TwoFaceChatState> state, ITwoFaceControls controls, UiOriginScope? origins)
	{
		return Button(
			"streaming",
			state,
			() => state.Value.Status.Category.Length > 0
				? UiText.Of(state.Value.Status.Category)
				: UiText.FromLocalized(() => Strings.Panel.PickGame()),
			_ => false,
			UiEventHandler.On(UiComponentEvents.Press, () =>
			{
				// Read before anything awaits: the origin is only known while the press is being dispatched.
				var origin = origins?.Current;
				if (origin is not null)
				{
					_ = PickCategoryAsync(origin, controls);
				}
			}),
			_panelLabelSize);
	}

	private static async Task PickCategoryAsync(IUiEventOrigin origin, ITwoFaceControls controls)
	{
		try
		{
			var result = await origin.ShowModalAsync<string>(CategoryPickerView.Modal()).ConfigureAwait(false);
			if (!result.Cancelled && !string.IsNullOrWhiteSpace(result.Value))
			{
				await controls.SendAsync(_ => TwoFaceCommands.Category(result.Value)).ConfigureAwait(false);
			}
		}
#pragma warning disable CA1031 // A press has nobody to report to; a picker that fails to open changes nothing.
		catch (Exception)
#pragma warning restore CA1031
		{
		}
	}

	private static UiModifier SpeedButton(
		string speed,
		Func<LocalizedString> label,
		UiState<TwoFaceChatState> state,
		ITwoFaceControls controls)
	{
		return Button(
			"speed-" + speed,
			state,
			() => UiText.FromLocalized(label),
			status => status.Speed == speed,
			UiEventHandler.OnAsync(UiComponentEvents.Press, ct => controls.SendAsync(_ => TwoFaceCommands.Speed(speed), ct)),
			_panelLabelSize);
	}

	/// <summary>A mood chip; <paramref name="mood"/> null is Normal, lit when no mood is picked.</summary>
	private static UiModifier MoodChip(string? mood, UiState<TwoFaceChatState> state, ITwoFaceControls controls)
	{
		return Button(
			"mood-" + (mood ?? "normal"),
			state,
			mood is null
				? () => UiText.FromLocalized(() => Strings.Panel.Moods.Normal())
				: () => UiText.Of(CultureInfo.InvariantCulture.TextInfo.ToTitleCase(mood)),
			status => mood is null ? status.Moods.Count == 0 : status.Moods.Contains(mood),
			UiEventHandler.OnAsync(UiComponentEvents.Press, ct => controls.SendAsync(status => TwoFaceCommands.ToggleMood(mood, status), ct)),
			_panelLabelSize);
	}

	private static UiStack Rows(
		string key,
		UiState<TwoFaceChatState> state,
		ITwoFaceControls controls,
		TwoFaceCommand[][] rows,
		UiLength labelSize)
	{
		return new UiStack
		{
			Key = key,
			Gap = _buttonGap,
			Children = [.. rows.Select((row, index) => (UiElement)Row("row" + index,
				[.. row.Select(command => Control(command, state, controls, labelSize))]))]
		};
	}

	private static UiStack Line(
		string key,
		string direction,
		UiState<TwoFaceChatState> state,
		ITwoFaceControls controls,
		UiSize padding)
	{
		return new UiStack
		{
			Key = key,
			Direction = direction,
			Padding = padding,
			Gap = _buttonGap,
			Children = [.. _quickLine.Select(command => Control(command, state, controls, _labelSize))]
		};
	}

	private static UiModifier Control(
		TwoFaceCommand command,
		UiState<TwoFaceChatState> state,
		ITwoFaceControls controls,
		UiLength labelSize)
	{
		var (key, label, isOn) = Describe(command, state);
		return Button(
			key,
			state,
			() => UiText.FromLocalized(label),
			isOn,
			UiEventHandler.OnAsync(UiComponentEvents.Press, cancellationToken => controls.SendAsync(command, cancellationToken)),
			labelSize);
	}

	/// <summary>A button that is lit while <paramref name="isOn"/> holds, and greyed out while TwoFace is away.</summary>
	private static UiModifier Button(
		string key,
		UiState<TwoFaceChatState> state,
		Func<UiText> label,
		Func<TwoFaceStatus, bool> isOn,
		UiEventHandler press,
		UiLength labelSize)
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
				Events = [press],
				Children =
				[
					new UiTextRun
					{
						Key = "label",
						Text = UiText.Optional(() => label()),
						// The face is the accent colour in both themes, where the primary role would turn dark.
						Color = "#ffffff",
						Size = labelSize,
						Weight = UiComponentTextWeights.Medium,
						Align = UiComponentAlignments.Center,
						MaxLines = 2,
						Wrap = true
					}
				]
			}
		};
	}

	private static (string Key, Func<LocalizedString> Label, Func<TwoFaceStatus, bool> IsOn) Describe(
		TwoFaceCommand command,
		UiState<TwoFaceChatState> state)
	{
		return command switch
		{
			TwoFaceCommand.TogglePause => ("pause",
				() => state.Value.Status.Paused ? Strings.Widget.Buttons.Resume() : Strings.Widget.Buttons.Pause(), s => s.Paused),
			TwoFaceCommand.ChatNow => ("chatNow", () => Strings.Widget.Buttons.ChatNow(), _ => false),
			TwoFaceCommand.ToggleEmoteOnly => ("emoteOnly", () => Strings.Widget.Buttons.EmoteOnly(), s => s.EmoteOnly),
			TwoFaceCommand.ToggleGlazing => ("glazing", () => Strings.Widget.Buttons.Glazing(), s => s.Glaze),
			TwoFaceCommand.Clear => ("clear", () => Strings.Widget.Buttons.Clear(), _ => false),
			TwoFaceCommand.ToggleDiscord => ("discord", () => Strings.Widget.Buttons.Discord(), s => s.DiscordListen),
			_ => throw new ArgumentOutOfRangeException(nameof(command), command, null)
		};
	}
}
