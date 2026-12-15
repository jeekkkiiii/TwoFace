using System.Net.WebSockets;
using System.Text;
using System.Text.Json;
using MacroDeck.Ui.Runtime;
using Serilog;

namespace TwoFace.MacroDeck.Chat;

/// <summary>
/// One connection to TwoFace for the whole plugin, shared by every widget on every device. It keeps
/// reconnecting while TwoFace is closed, so starting TwoFace after Macro Deck just works.
/// </summary>
public sealed class TwoFaceConnection : ITwoFaceControls, IAsyncDisposable
{
	private static readonly TimeSpan _firstRetry = TimeSpan.FromMilliseconds(500);

	private static readonly TimeSpan _maxRetry = TimeSpan.FromSeconds(5);

	private readonly ILogger _logger;

	private readonly Lock _gate = new();

	private readonly SemaphoreSlim _sendLock = new(1, 1);

	private CancellationTokenSource? _run;

	private Task _loop = Task.CompletedTask;

	private ClientWebSocket? _socket;

	private TwoFaceSettings? _settings;

	public TwoFaceConnection(ILogger logger)
	{
		_logger = logger.ForContext<TwoFaceConnection>();
	}

	public UiState<TwoFaceChatState> State { get; } = new(TwoFaceChatState.Connecting);

	/// <summary>Connects with these settings. Calling it again with the same settings changes nothing.</summary>
	public async Task StartAsync(TwoFaceSettings settings)
	{
		Task previous;
		CancellationTokenSource? previousRun;
		lock (_gate)
		{
			if (settings == _settings && _run is not null)
			{
				return;
			}

			_settings = settings;
			previousRun = _run;
			previousRun?.Cancel();
			previous = _loop;
			var run = new CancellationTokenSource();
			_run = run;
			_loop = Task.Run(() => RunAsync(settings, run.Token));
		}

		await previous.ConfigureAwait(false);
		previousRun?.Dispose();
	}

	public async Task<bool> SendAsync(Func<TwoFaceStatus, object> message, CancellationToken cancellationToken = default)
	{
		ArgumentNullException.ThrowIfNull(message);
		var socket = _socket;
		var state = State.Peek();
		if (socket is null || socket.State != WebSocketState.Open || state.Link != TwoFaceLink.Connected)
		{
			return false;
		}

		var bytes = JsonSerializer.SerializeToUtf8Bytes(message(state.Status));
		await _sendLock.WaitAsync(cancellationToken).ConfigureAwait(false);
		try
		{
			await socket.SendAsync(bytes, WebSocketMessageType.Text, true, cancellationToken).ConfigureAwait(false);
			return true;
		}
		catch (Exception ex) when (ex is WebSocketException or ObjectDisposedException or InvalidOperationException)
		{
			_logger.Warning("Sending a command to TwoFace failed: {Error}", ex.Message);
			return false;
		}
		finally
		{
			_sendLock.Release();
		}
	}

	private async Task RunAsync(TwoFaceSettings settings, CancellationToken cancellationToken)
	{
		var retry = _firstRetry;
		var reportedOffline = false;
		while (!cancellationToken.IsCancellationRequested)
		{
			using var socket = new ClientWebSocket();
			socket.Options.KeepAliveInterval = TimeSpan.FromSeconds(20);
			try
			{
				await socket.ConnectAsync(settings.SocketUri, cancellationToken).ConfigureAwait(false);
				_socket = socket;
				retry = _firstRetry;
				reportedOffline = false;
				_logger.Information("Connected to TwoFace at {Host}:{Port}", settings.Host, settings.Port);
				// TwoFace replays its recent chat on every connect, so start from an empty log.
				State.Value = TwoFaceChatState.Connected;
				await ReceiveAsync(socket, cancellationToken).ConfigureAwait(false);
			}
			catch (OperationCanceledException) when (cancellationToken.IsCancellationRequested)
			{
				break;
			}
			catch (Exception ex) when (ex is WebSocketException or IOException or HttpRequestException)
			{
				if (!reportedOffline)
				{
					// Logged once per outage: TwoFace being closed is normal, not an error to repeat every few seconds.
					_logger.Information("TwoFace is not reachable at {Host}:{Port}: {Error}", settings.Host, settings.Port, ex.Message);
					reportedOffline = true;
				}
			}
			finally
			{
				_socket = null;
			}

			State.Value = TwoFaceChatState.Offline;
			try
			{
				await Task.Delay(retry, cancellationToken).ConfigureAwait(false);
			}
			catch (OperationCanceledException)
			{
				break;
			}

			retry = TimeSpan.FromTicks(Math.Min(retry.Ticks * 2, _maxRetry.Ticks));
		}
	}

	private async Task ReceiveAsync(ClientWebSocket socket, CancellationToken cancellationToken)
	{
		var buffer = new byte[16 * 1024];
		using var message = new MemoryStream();
		while (socket.State == WebSocketState.Open)
		{
			var result = await socket.ReceiveAsync(buffer, cancellationToken).ConfigureAwait(false);
			if (result.MessageType == WebSocketMessageType.Close)
			{
				return;
			}

			message.Write(buffer, 0, result.Count);
			if (!result.EndOfMessage)
			{
				continue;
			}

			if (result.MessageType == WebSocketMessageType.Text)
			{
				Apply(message.GetBuffer().AsSpan(0, (int)message.Length));
			}

			message.SetLength(0);
		}
	}

	private void Apply(ReadOnlySpan<byte> json)
	{
		try
		{
			using var document = JsonDocument.Parse(json.ToArray());
			State.Value = State.Peek().Apply(document.RootElement);
		}
		catch (JsonException ex)
		{
			_logger.Debug("Ignored a message from TwoFace that is not JSON: {Error}", ex.Message);
		}
	}

	// The host disposes the integration once per capability it registered, so this runs more than once.
	public async ValueTask DisposeAsync()
	{
		Task loop;
		CancellationTokenSource? run;
		lock (_gate)
		{
			run = _run;
			_run = null;
			_settings = null;
			run?.Cancel();
			loop = _loop;
		}

		await loop.ConfigureAwait(false);
		run?.Dispose();
	}
}
