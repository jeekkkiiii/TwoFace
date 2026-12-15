using System.Text.Json;
using MacroDeck.Sdk.Ui;
using MacroDeck.Ui.Components;
using MacroDeck.Ui.Dsl;
using MacroDeck.Ui.Model.Surfaces;
using TwoFace.MacroDeck.Chat;

namespace TwoFace.MacroDeck.Widget;

/// <summary>
/// The "what you're streaming" dialog: TwoFace's games, grouped as its control panel groups them. Each row answers
/// with the game's name, which the controls widget sends to TwoFace.
/// </summary>
public static class CategoryPickerView
{
	public const string ViewId = "category-picker";

	private static readonly UiSize _textSize = UiSize.FromBasis(0.04);

	private static readonly UiSize _groupSize = UiSize.FromBasis(0.032);

	public static ModalDefinition Modal() => new()
	{
		ViewId = ViewId,
		Title = Strings.Picker.Title()
	};

	public static bool IsFor(UiSurface surface)
	{
		ArgumentNullException.ThrowIfNull(surface);
		return surface.Kind == UiSurfaceKinds.Dialog
			&& surface.Attributes.TryGetValue(UiDialogSurfaceAttributes.ViewId, out var value)
			&& value.ValueKind == JsonValueKind.String
			&& value.GetString() == ViewId;
	}

	/// <summary>The picker for the games TwoFace sent, with the one it is set to marked.</summary>
	public static UiElement Build(TwoFaceOptions options, string current)
	{
		ArgumentNullException.ThrowIfNull(options);

		var children = new List<UiElement>();
		if (options.Categories.Count == 0)
		{
			children.Add(new UiTextRun
			{
				Key = "empty",
				Text = UiText.FromLocalized(() => Strings.Picker.Empty()),
				Size = _textSize,
				Role = UiComponentTextRoles.Secondary,
				Align = UiComponentAlignments.Center,
				Wrap = true
			});
		}

		var index = 0;
		foreach (var group in options.Categories.GroupBy(category => category.Group))
		{
			if (!string.IsNullOrEmpty(group.Key))
			{
				children.Add(new UiTextRun
				{
					Key = "group" + index,
					Text = group.Key,
					Size = _groupSize,
					Role = UiComponentTextRoles.Secondary,
					Weight = UiComponentTextWeights.SemiBold
				});
			}

			foreach (var category in group)
			{
				children.Add(Row("game" + index++, category.Name, category.Name == current));
			}
		}

		return new UiStack
		{
			Key = "picker",
			Padding = UiSize.FromBasis(0.02),
			Children = [new UiList { Key = "games", Fill = true, Gap = UiSize.FromBasis(0.01), Children = [.. children] }]
		};
	}

	private static UiStack Row(string key, string name, bool selected)
	{
		// A stack rather than a button, as Macro Deck's own pickers do: a button's empty background is the accent.
		return new UiStack
		{
			Key = key,
			Answer = UiValue.Of(name),
			Events = [UiEventHandler.On(UiComponentEvents.Press, static () => { })],
			Direction = UiComponentDirections.Horizontal,
			Align = UiComponentAlignments.Center,
			Padding = UiSize.FromBasis(0.02),
			Background = selected ? UiValue.Of(ControlsWidgetView.ActiveColor) : UiValue.None<string>(),
			Children =
			[
				new UiTextRun
				{
					Key = "name",
					Text = name,
					Size = _textSize,
					Color = selected ? UiValue.Of("#ffffff") : UiValue.None<string>(),
					Weight = selected ? UiComponentTextWeights.SemiBold : UiComponentTextWeights.Regular
				}
			]
		};
	}
}
