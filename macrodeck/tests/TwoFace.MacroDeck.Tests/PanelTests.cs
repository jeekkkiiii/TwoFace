using System.Text.Json;
using MacroDeck.Plugin.Testing.Fakes;
using MacroDeck.Ui.Components;
using MacroDeck.Ui.Model.Events;
using MacroDeck.Ui.Model.Nodes;
using MacroDeck.Ui.Model.Surfaces;
using MacroDeck.Ui.Runtime;
using NUnit.Framework;
using TwoFace.MacroDeck.Chat;
using TwoFace.MacroDeck.Widget;

namespace TwoFace.MacroDeck.Tests;

[TestFixture]
public sealed class PanelTests
{
	private static readonly TwoFaceChatState _state = TwoFaceChatState.Connected with
	{
		Status = TwoFaceStatus.Unknown with { Moods = ["troll"], Category = "Just Chatting" }
	};

	private static readonly string[] _sentCategory = ["""{"type":"category","value":"Minecraft"}"""];

	private static readonly string[] _sentMoodAndSpeed =
		["""{"type":"mood","value":["troll","hype"]}""", """{"type":"speed","value":"busy"}"""];

	private static readonly string[] _games = ["Just Chatting", "Minecraft"];

	[Test]
	public async Task Picking_a_game_sends_it_to_TwoFace()
	{
		var controls = new RecordingControls(_state.Status);
		var origins = new UiOriginScope();
		await using var session = new ViewSession(
			new UiView(new UiSurface { Kind = UiSurfaceKinds.Widget, SessionMode = UiSessionModes.Shared },
				ControlsWidgetView.Build(new UiState<TwoFaceChatState>(_state), controls, origins: origins)),
			origins);
		var origin = new FakeUiEventOrigin { ModalAnswer = _ => JsonSerializer.SerializeToElement("Minecraft") };

		Press(session, "streaming", origin);

		await controls.WaitAsync();
		Assert.Multiple(() =>
		{
			Assert.That(origin.OpenedModals.Single().ViewId, Is.EqualTo(CategoryPickerView.ViewId));
			Assert.That(controls.Sent, Is.EqualTo(_sentCategory));
		});
	}

	[Test]
	public async Task Mood_chips_and_speed_send_what_the_control_panel_sends()
	{
		var controls = new RecordingControls(_state.Status);
		await using var session = new ViewSession(
			new UiView(new UiSurface { Kind = UiSurfaceKinds.Widget, SessionMode = UiSessionModes.Shared },
				ControlsWidgetView.Build(new UiState<TwoFaceChatState>(_state), controls)));
		var origin = new FakeUiEventOrigin();

		Press(session, "mood-hype", origin);
		await controls.WaitAsync();
		Press(session, "speed-busy", origin);
		await controls.WaitAsync(2);

		Assert.That(controls.Sent, Is.EqualTo(_sentMoodAndSpeed));
	}

	[Test]
	public void The_picker_lists_TwoFaces_games()
	{
		var options = new TwoFaceOptions([new TwoFaceCategory("Just Chatting", "Not a game"), new TwoFaceCategory("Minecraft", "Sandbox")], []);
		using var view = new UiView(
			new UiSurface { Kind = UiSurfaceKinds.Dialog, SessionMode = UiSessionModes.Exclusive },
			CategoryPickerView.Build(options, "Minecraft"));

		var answers = Flatten(view.Tree.Root)
			.Where(node => node.Properties.ContainsKey(UiComponentProperties.Answer))
			.Select(node => node.Properties[UiComponentProperties.Answer].GetString())
			.ToList();

		Assert.That(answers, Is.EqualTo(_games));
	}

	private static void Press(ViewSession session, string key, FakeUiEventOrigin origin)
	{
		var node = Flatten(session.BuildTree().Root)
			.First(node => node.Type == "ui.button" && node.Id.EndsWith("." + key, StringComparison.Ordinal));
		session.Dispatch(new UiEvent { NodeId = node.Id, Name = UiComponentEvents.Press }, origin);
	}

	private static IEnumerable<UiNode> Flatten(UiNode node)
	{
		yield return node;
		foreach (var child in node.Children.Concat(node.Fallback is null ? [] : [node.Fallback]).SelectMany(Flatten))
		{
			yield return child;
		}
	}

	private sealed class RecordingControls(TwoFaceStatus status) : ITwoFaceControls
	{
		private readonly List<string> _sent = [];

		public IReadOnlyList<string> Sent
		{
			get
			{
				lock (_sent)
				{
					return [.. _sent];
				}
			}
		}

		public Task<bool> SendAsync(Func<TwoFaceStatus, object> message, CancellationToken cancellationToken = default)
		{
			lock (_sent)
			{
				_sent.Add(JsonSerializer.Serialize(message(status)));
			}

			return Task.FromResult(true);
		}

		public async Task WaitAsync(int count = 1)
		{
			for (var i = 0; i < 200 && Sent.Count < count; i++)
			{
				await Task.Delay(10);
			}
		}
	}
}
