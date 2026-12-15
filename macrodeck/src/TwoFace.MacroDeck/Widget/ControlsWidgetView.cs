using MacroDeck.Localization;
using MacroDeck.Ui.Components;
using MacroDeck.Ui.Dsl;
using MacroDeck.Ui.Runtime;
using MacroDeck.Ui.Widgets;
using TwoFace.MacroDeck.Chat;

namespace TwoFace.MacroDeck.Widget;

/// <summary>
/// The TwoFace controls widget: the OBS dock's quick buttons, laid out for the tile's shape. A wide tile gets
/// one row, a tall one a column, a square one a 2-2-1 grid, and from 2x2 up the title and TwoFace's status on top.
/// </summary>
public static class ControlsWidgetView
{
	// TwoFace's own accent, so an active toggle looks like it does in the OBS dock.
	public const string ActiveColor = "#7c3aed";

	private static readonly UiLength _labelSize = UiLength.Capped(0.08, 10);

	private static readonly UiLength _buttonGap = UiLength.Capped(0.02, 3);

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
			Key = "twofaceControls",
			Default = Grid("square", state, controls, safeArea),
			Variants =
			[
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
							Rows("largeGrid", state, controls, [[TwoFaceCommand.TogglePause, TwoFaceCommand.ChatNow],
								[TwoFaceCommand.ToggleEmoteOnly, TwoFaceCommand.ToggleGlazing], [TwoFaceCommand.Clear]]) with { Fill = true }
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

	private static UiStack Grid(string key, UiState<TwoFaceChatState> state, ITwoFaceControls controls, UiSize padding)
	{
		return Rows(key, state, controls, [[TwoFaceCommand.TogglePause, TwoFaceCommand.ChatNow],
			[TwoFaceCommand.ToggleEmoteOnly, TwoFaceCommand.ToggleGlazing], [TwoFaceCommand.Clear]]) with { Padding = padding };
	}

	private static UiStack Rows(string key, UiState<TwoFaceChatState> state, ITwoFaceControls controls, TwoFaceCommand[][] rows)
	{
		return new UiStack
		{
			Key = key,
			Gap = _buttonGap,
			Children = [.. rows.Select((row, index) => (UiElement)new UiStack
			{
				Key = "row" + index,
				Direction = UiComponentDirections.Horizontal,
				Gap = _buttonGap,
				Fill = true,
				Children = [.. row.Select(command => Control(command, state, controls))]
			})]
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
			Children = [.. Enum.GetValues<TwoFaceCommand>().Select(command => Control(command, state, controls))]
		};
	}

	private static UiModifier Control(TwoFaceCommand command, UiState<TwoFaceChatState> state, ITwoFaceControls controls)
	{
		var (key, label, isOn) = Describe(command, state);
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
						Size = _labelSize,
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
			_ => throw new ArgumentOutOfRangeException(nameof(command), command, null)
		};
	}
}
