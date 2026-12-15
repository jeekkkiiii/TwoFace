using System.Text.Json;
using NUnit.Framework;
using TwoFace.MacroDeck.Chat;

namespace TwoFace.MacroDeck.Tests;

[TestFixture]
public sealed class ChatStateTests
{
	private static TwoFaceChatState Apply(TwoFaceChatState state, string json)
	{
		using var document = JsonDocument.Parse(json);
		return state.Apply(document.RootElement);
	}

	private static string Chat(int id, string name = "lurk_lord", string text = "KEKW", string color = "#1E90FF")
		=> JsonSerializer.Serialize(new { type = "chat", id, name, color, text, badges = Array.Empty<string>() });

	[Test]
	public void A_chat_event_adds_a_line_with_its_name_colour()
	{
		var state = Apply(TwoFaceChatState.Connected, Chat(7));

		Assert.That(state.Lines, Has.Count.EqualTo(1));
		Assert.That(state.Lines[0], Is.EqualTo(new ChatLine("m7", "lurk_lord", "#1e90ff", "KEKW")));
	}

	[Test]
	public void A_replayed_message_is_not_shown_twice()
	{
		var state = Apply(Apply(TwoFaceChatState.Connected, Chat(7)), Chat(7));

		Assert.That(state.Lines, Has.Count.EqualTo(1));
	}

	[Test]
	public void Only_the_newest_lines_are_kept()
	{
		var state = TwoFaceChatState.Connected;
		for (var id = 1; id <= TwoFaceChatState.MaxLines + 5; id++)
		{
			state = Apply(state, Chat(id));
		}

		Assert.That(state.Lines, Has.Count.EqualTo(TwoFaceChatState.MaxLines));
		Assert.That(state.Lines[0].Key, Is.EqualTo("m6"));
		Assert.That(state.Lines[^1].Key, Is.EqualTo("m" + (TwoFaceChatState.MaxLines + 5)));
	}

	[Test]
	public void A_colour_the_deck_cannot_draw_is_dropped()
	{
		var state = Apply(TwoFaceChatState.Connected, Chat(1, color: "red"));

		Assert.That(state.Lines[0].Color, Is.Null);
	}

	[Test]
	public void A_long_message_is_cut_short()
	{
		var state = Apply(TwoFaceChatState.Connected, Chat(1, text: new string('a', 1000)));

		Assert.That(state.Lines[0].Text, Has.Length.EqualTo(TwoFaceChatState.MaxTextLength));
		Assert.That(state.Lines[0].Text, Does.EndWith("…"));
	}

	[Test]
	public void A_message_without_text_or_name_is_ignored()
	{
		var state = Apply(TwoFaceChatState.Connected, """{"type":"chat","id":1,"name":"x","text":"  "}""");
		state = Apply(state, """{"type":"chat","id":2,"text":"hi"}""");

		Assert.That(state.Lines, Is.Empty);
	}

	[Test]
	public void Clear_empties_the_chat()
	{
		var state = Apply(Apply(TwoFaceChatState.Connected, Chat(1)), """{"type":"clear"}""");

		Assert.That(state.Lines, Is.Empty);
	}

	[Test]
	public void Status_is_read_from_the_dock_status_event()
	{
		var state = Apply(TwoFaceChatState.Connected,
			"""{"type":"status","paused":true,"emote_only":true,"glaze":false,"stopped":false,"brain":"Chat is live","speed":1}""");

		Assert.That(state.Status, Is.EqualTo(new TwoFaceStatus(true, true, false, false, "Chat is live")));
	}

	[TestCase("""{"type":"poll","question":"left or right"}""")]
	[TestCase("""{"type":"emotes","emotes":[]}""")]
	[TestCase("""{"no_type":true}""")]
	[TestCase("""[1,2,3]""")]
	public void Other_events_change_nothing(string json)
	{
		var before = Apply(TwoFaceChatState.Connected, Chat(1));

		Assert.That(Apply(before, json), Is.SameAs(before));
	}
}

[TestFixture]
public sealed class CommandTests
{
	private static string Message(TwoFaceCommand command, TwoFaceStatus status)
		=> JsonSerializer.Serialize(TwoFaceCommands.ToMessage(command, status));

	[Test]
	public void The_commands_are_the_ones_the_obs_dock_sends()
	{
		var off = TwoFaceStatus.Unknown;
		var on = new TwoFaceStatus(true, true, true, false, "");

		Assert.Multiple(() =>
		{
			Assert.That(Message(TwoFaceCommand.TogglePause, off), Is.EqualTo("""{"type":"pause"}"""));
			Assert.That(Message(TwoFaceCommand.TogglePause, on), Is.EqualTo("""{"type":"resume"}"""));
			Assert.That(Message(TwoFaceCommand.ChatNow, off), Is.EqualTo("""{"type":"trigger"}"""));
			Assert.That(Message(TwoFaceCommand.ToggleEmoteOnly, off), Is.EqualTo("""{"type":"emote_only","value":true}"""));
			Assert.That(Message(TwoFaceCommand.ToggleEmoteOnly, on), Is.EqualTo("""{"type":"emote_only","value":false}"""));
			Assert.That(Message(TwoFaceCommand.ToggleGlazing, off), Is.EqualTo("""{"type":"glaze","value":true}"""));
			Assert.That(Message(TwoFaceCommand.Clear, on), Is.EqualTo("""{"type":"clear"}"""));
		});
	}
}

[TestFixture]
public sealed class SettingsTests
{
	[Test]
	public void The_default_is_TwoFace_on_this_pc()
	{
		Assert.That(TwoFaceSettings.Default.SocketUri.ToString(), Is.EqualTo("ws://127.0.0.1:8765/ws?role=dock"));
	}

	[Test]
	public void The_access_token_goes_in_the_query_escaped()
	{
		var uri = new TwoFaceSettings("192.168.1.20", 9000, " a+b/c= ").SocketUri;

		Assert.That(uri.ToString(), Is.EqualTo("ws://192.168.1.20:9000/ws?role=dock&token=a%2Bb%2Fc%3D"));
	}

	[TestCase("8765", true, 8765)]
	[TestCase("8765.0", true, 8765)]
	[TestCase("0", false, 0)]
	[TestCase("70000", false, 0)]
	[TestCase("87.5", false, 0)]
	[TestCase("abc", false, 0)]
	[TestCase(null, false, 0)]
	public void Ports_are_checked(string? text, bool valid, int expected)
	{
		Assert.That(TwoFaceSettings.TryParsePort(text, out var port), Is.EqualTo(valid));
		Assert.That(port, Is.EqualTo(expected));
	}

	[TestCase("127.0.0.1", true)]
	[TestCase("my-pc.local", true)]
	[TestCase("", false)]
	[TestCase("not a host", false)]
	public void Hosts_are_checked(string host, bool valid)
	{
		Assert.That(TwoFaceSettings.IsValidHost(host), Is.EqualTo(valid));
	}
}
