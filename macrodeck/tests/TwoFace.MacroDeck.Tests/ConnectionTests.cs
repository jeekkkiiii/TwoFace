using System.Collections.Concurrent;
using System.Net;
using System.Net.WebSockets;
using System.Text;
using Microsoft.AspNetCore.Builder;
using Microsoft.AspNetCore.Hosting;
using Microsoft.AspNetCore.Hosting.Server;
using Microsoft.AspNetCore.Hosting.Server.Features;
using Microsoft.AspNetCore.Http;
using Microsoft.Extensions.DependencyInjection;
using NUnit.Framework;
using Serilog;
using TwoFace.MacroDeck.Chat;

namespace TwoFace.MacroDeck.Tests;

/// <summary>
/// The connection against a stand-in for TwoFace's <c>/ws?role=dock</c> socket on loopback.
/// </summary>
[TestFixture]
public sealed class ConnectionTests
{
	private static readonly TimeSpan _timeout = TimeSpan.FromSeconds(10);

	private static readonly string[] _pauseThenGlazeOff = ["{\"type\":\"pause\"}", "{\"type\":\"glaze\",\"value\":false}"];

	private sealed class FakeTwoFace : IAsyncDisposable
	{
		private readonly WebApplication _app;

		private TaskCompletionSource _closeSocket = new(TaskCreationOptions.RunContinuationsAsynchronously);

		private FakeTwoFace(WebApplication app) => _app = app;

		public ConcurrentQueue<string> Received { get; } = new();

		public ConcurrentQueue<string> Queries { get; } = new();

		public int Port { get; private set; }

		public static async Task<FakeTwoFace> StartAsync(params string[] greeting)
		{
			var builder = WebApplication.CreateSlimBuilder();
			builder.WebHost.UseKestrel(options => options.Listen(IPAddress.Loopback, 0));
			var app = builder.Build();
			var fake = new FakeTwoFace(app);
			app.UseWebSockets();
			app.Map("/ws", async context =>
			{
				fake.Queries.Enqueue(context.Request.QueryString.Value ?? "");
				// Each socket gets its own close signal, so closing one lets the reconnect stay open.
				var close = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
				fake._closeSocket = close;
				using var socket = await context.WebSockets.AcceptWebSocketAsync();
				foreach (var message in greeting)
				{
					await socket.SendAsync(Encoding.UTF8.GetBytes(message), WebSocketMessageType.Text, true, CancellationToken.None);
				}

				var buffer = new byte[4096];
				var receiving = Task.Run(async () =>
				{
					while (socket.State == WebSocketState.Open)
					{
						var result = await socket.ReceiveAsync(buffer, CancellationToken.None);
						if (result.MessageType == WebSocketMessageType.Close)
						{
							return;
						}

						fake.Received.Enqueue(Encoding.UTF8.GetString(buffer, 0, result.Count));
					}
				});
				await Task.WhenAny(close.Task, receiving);
				if (socket.State == WebSocketState.Open)
				{
					await socket.CloseAsync(WebSocketCloseStatus.NormalClosure, "bye", CancellationToken.None);
				}
			});
			await app.StartAsync();
			var address = app.Services.GetRequiredService<IServer>().Features.Get<IServerAddressesFeature>()!.Addresses.First();
			fake.Port = new Uri(address).Port;
			return fake;
		}

		public void CloseSocket() => _closeSocket.TrySetResult();

		public async ValueTask DisposeAsync()
		{
			CloseSocket();
			await _app.StopAsync();
			await _app.DisposeAsync();
		}
	}

	private static async Task WaitFor(Func<bool> condition)
	{
		var deadline = DateTime.UtcNow + _timeout;
		while (!condition())
		{
			if (DateTime.UtcNow > deadline)
			{
				Assert.Fail("Timed out waiting for the connection.");
			}

			await Task.Delay(20);
		}
	}

	[Test]
	public async Task It_shows_TwoFace_chat_and_status_and_sends_the_dock_commands()
	{
		await using var twoFace = await FakeTwoFace.StartAsync(
			"""{"type":"status","paused":false,"emote_only":false,"glaze":true,"stopped":false,"brain":"Chat is live"}""",
			"""{"type":"chat","id":1,"name":"PixelPirate","color":"#ff7f50","text":"chat, left or right??","badges":[],"replay":true}""");
		await using var connection = new TwoFaceConnection(new LoggerConfiguration().CreateLogger());

		await connection.StartAsync(new TwoFaceSettings("127.0.0.1", twoFace.Port, "tok"));
		await WaitFor(() => connection.State.Peek().Lines.Count == 1 && connection.State.Peek().Status.Glaze);

		Assert.That(connection.State.Peek().Link, Is.EqualTo(TwoFaceLink.Connected));
		Assert.That(twoFace.Queries, Does.Contain("?role=dock&token=tok"));

		Assert.That(await connection.SendAsync(TwoFaceCommand.TogglePause), Is.True);
		Assert.That(await connection.SendAsync(TwoFaceCommand.ToggleGlazing), Is.True);
		await WaitFor(() => twoFace.Received.Count == 2);
		Assert.That(twoFace.Received, Is.EqualTo(_pauseThenGlazeOff));
	}

	[Test]
	public async Task It_reports_TwoFace_gone_and_reconnects_with_a_fresh_chat()
	{
		await using var twoFace = await FakeTwoFace.StartAsync(
			"""{"type":"chat","id":1,"name":"lurk_lord","color":"#1e90ff","text":"KEKW","badges":[]}""");
		await using var connection = new TwoFaceConnection(new LoggerConfiguration().CreateLogger());
		await connection.StartAsync(new TwoFaceSettings("127.0.0.1", twoFace.Port, null));
		await WaitFor(() => connection.State.Peek().Lines.Count == 1);

		twoFace.CloseSocket();
		// The stand-in closes only its first socket, so the next connect replays the same message: still one line.
		await WaitFor(() => twoFace.Queries.Count >= 2 && connection.State.Peek().Link == TwoFaceLink.Connected);
		await WaitFor(() => connection.State.Peek().Lines.Count == 1);
	}

	[Test]
	public async Task Commands_fail_while_TwoFace_is_not_running()
	{
		await using var connection = new TwoFaceConnection(new LoggerConfiguration().CreateLogger());
		await connection.StartAsync(new TwoFaceSettings("127.0.0.1", 1, null));
		await WaitFor(() => connection.State.Peek().Link == TwoFaceLink.Offline);

		Assert.That(await connection.SendAsync(TwoFaceCommand.ChatNow), Is.False);
	}
}
