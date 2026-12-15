using MacroDeck.Localization;
using MacroDeck.Sdk;
using MacroDeck.Sdk.Actions;
using TwoFace.MacroDeck.Chat;

namespace TwoFace.MacroDeck.Actions;

/// <summary>The widget's quick buttons as an action, for an ordinary deck button or a flow.</summary>
public sealed class ControlAction : IActionDefinition
{
	public const string ActionId = "control";

	public const string CommandParameter = "command";

	private static readonly IReadOnlyDictionary<string, TwoFaceCommand> _commands = new Dictionary<string, TwoFaceCommand>
	{
		["toggle-pause"] = TwoFaceCommand.TogglePause,
		["chat-now"] = TwoFaceCommand.ChatNow,
		["toggle-emote-only"] = TwoFaceCommand.ToggleEmoteOnly,
		["toggle-glazing"] = TwoFaceCommand.ToggleGlazing,
		["clear"] = TwoFaceCommand.Clear,
		["toggle-discord"] = TwoFaceCommand.ToggleDiscord
	};

	private readonly ITwoFaceControls _controls;

	public ControlAction(ITwoFaceControls controls) => _controls = controls;

	public string Id => ActionId;

	public LocalizedText Name => Strings.Actions.Control.Name();

	public LocalizedText Description => Strings.Actions.Control.Description();

	public IReadOnlyList<ActionParameter> Parameters { get; } =
	[
		ActionParameter.Choice(
			CommandParameter,
			[
				new ActionParameterOption { Value = "toggle-pause", Label = Strings.Actions.Control.Command.TogglePause() },
				new ActionParameterOption { Value = "chat-now", Label = Strings.Actions.Control.Command.ChatNow() },
				new ActionParameterOption { Value = "toggle-emote-only", Label = Strings.Actions.Control.Command.ToggleEmoteOnly() },
				new ActionParameterOption { Value = "toggle-glazing", Label = Strings.Actions.Control.Command.ToggleGlazing() },
				new ActionParameterOption { Value = "clear", Label = Strings.Actions.Control.Command.Clear() },
				new ActionParameterOption { Value = "toggle-discord", Label = Strings.Actions.Control.Command.ToggleDiscord() }
			],
			label: Strings.Actions.Control.Command.Label(),
			defaultValue: "toggle-pause",
			required: true)
	];

	public MacroDeckPlatform Platforms => MacroDeckPlatform.All;

	public IActionExecutor CreateExecutor() => new Executor(_controls);

	private sealed class Executor(ITwoFaceControls controls) : IActionExecutor
	{
		public async Task<ActionResult> ExecuteAsync(ActionExecutionContext context)
		{
			var value = context.Parameters.TryGetValue(CommandParameter, out var raw) ? raw?.ToString() : null;
			if (value is null || !_commands.TryGetValue(value, out var command))
			{
				return ActionResult.Failed(
					ActionErrorCodes.InvalidParameter,
					MacroDeckStrings.Validation.Required(Strings.Actions.Control.Command.Label()));
			}

			return await controls.SendAsync(command, context.CancellationToken).ConfigureAwait(false)
				? ActionResult.Success()
				: ActionResult.Failed(ActionErrorCodes.NotConnected, Strings.Actions.Control.NotConnected());
		}
	}
}
