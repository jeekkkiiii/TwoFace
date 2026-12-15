using MacroDeck.Plugin.Testing;
using MacroDeck.Sdk.ConfigFlow;
using NUnit.Framework;
using TwoFace.MacroDeck.Actions;

namespace TwoFace.MacroDeck.Tests;

/// <summary>Behaviour through <see cref="PluginTestHarness"/>: the plugin's own capability handlers, no socket.</summary>
[TestFixture]
public sealed class PluginTests
{
	private static PluginTestHarness CreateHarness() =>
		PluginTestHarness.Create(builder => builder
			.UseLocalization(Strings.LocalizationCatalog)
			.RegisterIntegration<PluginIntegration>());

	[Test]
	public async Task The_plugin_builds_and_initializes_without_settings()
	{
		await using var harness = CreateHarness();

		Assert.DoesNotThrowAsync(harness.InitializeIntegrationsAsync);
	}

	[Test]
	public async Task The_plugin_initializes_with_saved_settings()
	{
		await using var harness = CreateHarness();
		var entry = harness.Context.Config.AddEntry("TwoFace");
		harness.Context.Config.SeedString(entry, SettingsFlow.HostKey, "127.0.0.1");
		harness.Context.Config.SeedString(entry, SettingsFlow.PortKey, "1");
		harness.Context.Config.SeedSecret(entry, SettingsFlow.TokenKey, "secret");

		Assert.DoesNotThrowAsync(harness.InitializeIntegrationsAsync);
	}

	[Test]
	public async Task The_chat_and_controls_widget_types_are_offered()
	{
		await using var harness = CreateHarness();
		await harness.InitializeIntegrationsAsync();

		var outcome = await harness.WidgetTypeProvider.GetWidgetTypesAsync();

		Assert.That(outcome.Succeeded, Is.True);
		Assert.That(outcome.Data?.GetRawText(), Does.Contain("\"" + PluginIntegration.ChatWidgetTypeId + "\""));
		Assert.That(outcome.Data?.GetRawText(), Does.Contain("\"" + PluginIntegration.ControlsWidgetTypeId + "\""));
	}

	[Test]
	public async Task The_control_action_fails_honestly_while_TwoFace_is_not_running()
	{
		await using var harness = CreateHarness();
		var entry = harness.Context.Config.AddEntry("TwoFace");
		// Port 1 on loopback: nothing listens there, so TwoFace counts as not running.
		harness.Context.Config.SeedString(entry, SettingsFlow.HostKey, "127.0.0.1");
		harness.Context.Config.SeedString(entry, SettingsFlow.PortKey, "1");
		await harness.InitializeIntegrationsAsync();

		var outcome = await harness.Actions.ExecuteAsync(
			ControlAction.ActionId,
			new Dictionary<string, object?> { [ControlAction.CommandParameter] = "chat-now" });

		Assert.That(outcome.Succeeded, Is.False);
	}

	[Test]
	public async Task The_control_action_refuses_an_unknown_command()
	{
		await using var harness = CreateHarness();
		await harness.InitializeIntegrationsAsync();

		var outcome = await harness.Actions.ExecuteAsync(
			ControlAction.ActionId,
			new Dictionary<string, object?> { [ControlAction.CommandParameter] = "self-destruct" });

		Assert.That(outcome.Succeeded, Is.False);
	}
}

[TestFixture]
public sealed class SettingsFlowTests
{
	private static Task<ConfigFlowResult> Submit(string? host, object? port)
	{
		// The flow never reads its context: it only validates what was typed.
		return new SettingsFlow().SubmitAsync("connection",
			new Dictionary<string, object?> { [SettingsFlow.HostKey] = host, [SettingsFlow.PortKey] = port },
			null!, CancellationToken.None);
	}

	[Test]
	public async Task Valid_settings_are_saved()
	{
		var result = await Submit("192.168.1.20", 8765d);

		Assert.That(result.Kind, Is.EqualTo(ConfigFlowResultKind.Complete));
	}

	[Test]
	public async Task A_bad_address_and_port_are_both_reported()
	{
		var result = await Submit("not a host", "99999");

		Assert.That(result.Kind, Is.EqualTo(ConfigFlowResultKind.Error));
		Assert.That(result.FieldErrors!.Keys, Is.EquivalentTo(new[] { SettingsFlow.HostKey, SettingsFlow.PortKey }));
	}
}

[TestFixture]
public sealed class LocalizationTests
{
	[Test]
	public void The_catalog_is_scoped_to_the_plugin_id()
	{
		Assert.That(Strings.LocalizationCatalog.Scope, Is.EqualTo("plugin:com.jeekkkiiii.twoface"));
	}

	[Test]
	public void Every_key_the_default_culture_declares_resolves_to_text()
	{
		foreach (var key in Strings.LocalizationCatalog.KeysOf("en"))
		{
			Assert.That(Strings.LocalizationCatalog.TryGetTemplate("en", key, out var text), Is.True);
			Assert.That(text, Is.Not.Empty);
		}
	}
}
