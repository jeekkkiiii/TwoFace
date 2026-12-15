using MacroDeck.Sdk;
using MacroDeck.Sdk.Actions;
using MacroDeck.Sdk.ConfigFlow;
using MacroDeck.Sdk.Ui;
using MacroDeck.Sdk.Widgets;
using MacroDeck.Ui.Model.Surfaces;
using MacroDeck.Ui.Runtime;
using MacroDeck.Ui.Widgets;
using Serilog;
using TwoFace.MacroDeck.Actions;
using TwoFace.MacroDeck.Chat;
using TwoFace.MacroDeck.Widget;

namespace TwoFace.MacroDeck;

/// <summary>
/// TwoFace on the deck: the chat and controls widgets, the control action, and optional settings for where TwoFace runs.
/// </summary>
public sealed class PluginIntegration : IPluginIntegration, IWidgetTypeProvider, IUiProvider, IConfigFlowProvider, IAsyncDisposable
{
	public const string ChatWidgetTypeId = "chat";

	public const string ControlsWidgetTypeId = "controls";

	private readonly ILogger _logger;

	private readonly TwoFaceConnection _connection;

	private string? _chatWidgetType;

	private string? _controlsWidgetType;

	public PluginIntegration(ILogger logger)
	{
		_logger = logger.ForContext<PluginIntegration>();
		_connection = new TwoFaceConnection(logger);
		Actions = [new ControlAction(_connection)];
	}

	public IReadOnlyList<IActionDefinition> Actions { get; }

	public IReadOnlyList<UiSurfaceDeclaration> Surfaces { get; } =
	[
		new() { Kind = UiSurfaceKinds.Widget, SessionMode = UiSessionModes.Shared },
		new() { Kind = UiSurfaceKinds.Preview, SessionMode = UiSessionModes.Shared },
		new() { Kind = UiSurfaceKinds.Dialog, SessionMode = UiSessionModes.Exclusive }
	];

	public bool RequiresConfiguration => false;

	public bool AllowsMultipleConfigurations => false;

	public IConfigFlow CreateConfigFlow() => new SettingsFlow();

	public async Task InitializeAsync(IIntegrationContext context)
	{
		var settings = await ReadSettingsAsync(context.Config).ConfigureAwait(false);
		await _connection.StartAsync(settings).ConfigureAwait(false);
	}

	public async Task InitializeAsync(IWidgetTypeProviderContext context, CancellationToken cancellationToken = default)
	{
		var chat = await context.RegisterWidgetTypeAsync(ChatWidgetType(), cancellationToken).ConfigureAwait(false);
		_chatWidgetType = chat.WidgetTypeId;
		var controls = await context.RegisterWidgetTypeAsync(ControlsWidgetType(), cancellationToken).ConfigureAwait(false);
		_controlsWidgetType = controls.WidgetTypeId;
	}

	public IReadOnlyList<WidgetTypeDescriptor> GetWidgetTypes() => [ChatWidgetType(), ControlsWidgetType()];

	public Task<IUiSession?> CreateSessionAsync(UiSessionRequest request, CancellationToken cancellationToken)
	{
		var surface = request.Surface;
		if (CategoryPickerView.IsFor(surface))
		{
			var current = _connection.State.Peek();
			var picker = CategoryPickerView.Build(current.Options, current.Status.Category);
			return Task.FromResult<IUiSession?>(new ViewSession(new UiView(surface, picker)));
		}

		var isChat = _chatWidgetType is not null && UiWidgetSurface.IsFor(surface, _chatWidgetType);
		var isControls = _controlsWidgetType is not null && UiWidgetSurface.IsFor(surface, _controlsWidgetType);
		if (!isChat && !isControls)
		{
			return Task.FromResult<IUiSession?>(null);
		}

		// The picker card draws a sample: nothing is connected while someone chooses a widget type.
		var state = UiWidgetSurface.IsSampleRequested(surface)
			? new UiState<TwoFaceChatState>(ChatWidgetSamples.Chatting)
			: _connection.State;
		var radius = UiWidgetSafeArea.RadiusOf(surface);
		var origins = new UiOriginScope();
		var root = isChat
			? ChatWidgetView.Build(state, radius)
			: ControlsWidgetView.Build(state, _connection, radius, origins);
		return Task.FromResult<IUiSession?>(new ViewSession(new UiView(surface, root), origins));
	}

	public Task ShutdownAsync() => Task.CompletedTask;

	public ValueTask DisposeAsync() => _connection.DisposeAsync();

	private static WidgetTypeDescriptor ChatWidgetType()
		=> new(ChatWidgetTypeId, Strings.Widget.Name(), Strings.Widget.Description());

	private static WidgetTypeDescriptor ControlsWidgetType()
		=> new(ControlsWidgetTypeId, Strings.ControlsWidget.Name(), Strings.ControlsWidget.Description());

	private async Task<TwoFaceSettings> ReadSettingsAsync(IIntegrationConfig config)
	{
		var entries = await config.GetEntriesAsync().ConfigureAwait(false);
		var entry = entries.Count > 0 ? entries[0] : null;
		if (entry is null)
		{
			return TwoFaceSettings.Default;
		}

		var host = (await config.GetStringAsync(entry.Id, SettingsFlow.HostKey).ConfigureAwait(false))?.Trim();
		var port = await config.GetStringAsync(entry.Id, SettingsFlow.PortKey).ConfigureAwait(false);
		var token = await config.GetSecretAsync(entry.Id, SettingsFlow.TokenKey).ConfigureAwait(false);
		if (!TwoFaceSettings.IsValidHost(host) || !TwoFaceSettings.TryParsePort(port, out var portNumber))
		{
			_logger.Warning("The saved TwoFace settings are not usable, so the defaults are used");
			return TwoFaceSettings.Default;
		}

		return new TwoFaceSettings(host!, portNumber, token);
	}
}
