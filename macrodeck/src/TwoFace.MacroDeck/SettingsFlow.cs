using System.Globalization;
using MacroDeck.Localization;
using MacroDeck.Sdk.Actions;
using MacroDeck.Sdk.ConfigFlow;
using TwoFace.MacroDeck.Chat;

namespace TwoFace.MacroDeck;

/// <summary>Optional settings: where TwoFace runs. Without an entry the plugin uses the defaults.</summary>
public sealed class SettingsFlow : IConfigFlow
{
	public const string HostKey = "host";

	public const string PortKey = "port";

	public const string TokenKey = "token";

	private const string StepId = "connection";

	public Task<ConfigFlowResult> StartAsync(IConfigFlowContext context, CancellationToken cancellationToken)
		=> Task.FromResult(ConfigFlowResult.Step(Step()));

	public Task<ConfigFlowResult> SubmitAsync(
		string stepId,
		IReadOnlyDictionary<string, object?> input,
		IConfigFlowContext context,
		CancellationToken cancellationToken)
	{
		var host = Convert.ToString(input.GetValueOrDefault(HostKey), CultureInfo.InvariantCulture)?.Trim();
		var port = Convert.ToString(input.GetValueOrDefault(PortKey), CultureInfo.InvariantCulture);
		var errors = new Dictionary<string, LocalizedText>();
		if (!TwoFaceSettings.IsValidHost(host))
		{
			errors[HostKey] = Strings.Setup.InvalidHost();
		}

		if (!TwoFaceSettings.TryParsePort(port, out _))
		{
			errors[PortKey] = Strings.Setup.InvalidPort();
		}

		return Task.FromResult(errors.Count > 0
			? ConfigFlowResult.Error(Step(), fieldErrors: errors)
			: ConfigFlowResult.Complete("TwoFace"));
	}

	private static ConfigFlowStep Step() => new()
	{
		StepId = StepId,
		Title = Strings.Setup.Title(),
		Description = Strings.Setup.Description(),
		Fields =
		[
			ActionParameter.Text(HostKey, label: Strings.Setup.Host.Label(), description: Strings.Setup.Host.Description(),
				defaultValue: TwoFaceSettings.DefaultHost, required: true),
			ActionParameter.Number(PortKey, label: Strings.Setup.Port.Label(), description: Strings.Setup.Port.Description(),
				min: 1, max: 65535, step: 1, defaultValue: TwoFaceSettings.DefaultPort, required: true),
			ActionParameter.Secret(TokenKey, label: Strings.Setup.Token.Label(), description: Strings.Setup.Token.Description())
		]
	};
}
